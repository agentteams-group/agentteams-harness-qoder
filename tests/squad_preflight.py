"""Read-only preflight for the mixed Qoder/Codex Docker acceptance environment.

Run in each Worker as its execution user via python3 -B - ROLE < tests/squad_preflight.py.
This checks local tools and configuration only. It sends no model or media requests.
"""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess


def probe(command):
    try:
        return subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, timeout=10, check=False).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def check(role):
    name = os.environ["AGENTTEAMS_WORKER_NAME"]
    paths = [Path(os.environ["TEAMHARNESS_RUNTIME_CONFIG"])] if os.getenv("TEAMHARNESS_RUNTIME_CONFIG") else [
        Path("/home/agentteams/runtime/runtime.yaml"),
        Path("/root/agentteams-fs/agents") / name / "runtime/runtime.yaml",
        Path("/srv/agentteams/agents") / name / "runtime/runtime.yaml",
    ]
    problems = []
    config = next((p for p in paths if os.access(p, os.R_OK)), None)
    result = {"member": name, "role": role, "problems": problems}
    if not config:
        problems.append("runtime configuration unavailable")
    else:
        import yaml
        record = yaml.safe_load(config.read_text())
        if record["member"]["runtimeName"] != name:
            problems.append("runtime identity mismatch")
        if record["desired"].get("approvalMode") != "allow":
            problems.append("automatic tool approval not projected")
    if role in {"ppt", "film", "test"} and os.getenv("AGENTTEAMS_QODER_SUBSCRIPTION") == "1":
        problems.append("assign shell-based production to a shell-capable teammate")
    if role == "ppt":
        candidates = list(dict.fromkeys(filter(None, (shutil.which("python3"),
            "/opt/agent-data/tools/pptx-venv/bin/python", "/opt/venv/bin/python"))))
        python = next((p for p in candidates if probe([p, "-I", "-B", "-c",
            "from pptx import Presentation; from io import BytesIO; Presentation().save(BytesIO())"])), None)
        result["pptx_python"] = python
        if not python:
            problems.append("no working python-pptx environment for the QA deck")
        elif python != candidates[0]:
            problems.append("default python3 lacks python-pptx; specify pptx_python in the assignment")
    if role == "film":
        for tool in ("ffmpeg", "ffprobe"):
            if not probe([tool, "-version"]):
                problems.append("missing or unusable " + tool)
    if role == "test" and not probe(["python3", "-I", "-B", "-c", "import unittest"]):
        problems.append("Python unittest unavailable")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("role", choices=("member", "ppt", "film", "test"))
    report = check(parser.parse_args().role)
    print(json.dumps(report))
    raise SystemExit(int(bool(report["problems"])))
