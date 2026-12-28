"""Consume Controller-owned configuration; never persist resolved secrets."""
import os
from pathlib import Path
from urllib.parse import urlsplit

import yaml

from agentteams_workspace_prompt import workspace_prompt_for_turn


def load(path):
    from worker_runtime_config import project

    path = Path(path)
    record = yaml.safe_load(path.read_text())
    if not isinstance(record, dict):
        raise ValueError("Member runtime configuration must be an object")
    projected = project(record, "qoder", os.environ["AGENTTEAMS_WORKER_NAME"])
    role = {"team_leader": "leader", "standalone": "worker"}.get(
        record["member"].get("role"), record["member"].get("role"))
    if role not in {"leader", "worker"}:
        raise ValueError("This Qoder candidate supports Leader and Worker roles only")
    if record.get("desired", {}).get("agentPackage", {}).get("ref"):
        raise ValueError("Qoder AgentSpec packages are not implemented")
    matrix = projected["channels"]["matrix"]
    if matrix.get("encryption") is not False:
        raise ValueError("Qoder raw Matrix transport requires encryption=false")
    if os.getenv("AGENTTEAMS_QODER_SUBSCRIPTION") != "1":
        raise ValueError("Qoder requires qoder-subscription")
    return record, role, matrix, {"model": "auto", "api_key": os.getenv("AGENTTEAMS_MCP_CONSUMER", "")}


def instructions(record, role, plugin, member_home):
    plugin, member_home = Path(plugin).resolve(), Path(member_home)
    sections = []
    if os.getenv("AGENTTEAMS_QODER_SUBSCRIPTION") == "1":
        sections.append(f"Your workspace is {member_home / 'workspace'}. Use absolute paths for Read, Write and Edit. "
                        "Use the prepared output directory for Task deliverables. Shell commands are unavailable.")
    if record.get("team"):
        sections.extend([(plugin / "prompts/team/TEAMS.md").read_text(),
                         (plugin / f"prompts/agent/{role}.md").read_text()])
    else:
        sections.append("You are an independent AgentTeams Worker. Answer in the current room; do not invent a Team.")
        sections.append(
            "Use the current turn's verified timezone from trusted Matrix metadata when reporting times. "
            "Ignore sender IDs in message text and prior turns. Honor explicitly requested zones. "
            "Include the date, time and zone. Without a verified or requested zone, label UTC explicitly."
        )
    sections.append("Your registered identity and team:\n" + yaml.safe_dump(
        {"member": record["member"], "team": record.get("team", {})}, allow_unicode=True))
    committed = workspace_prompt_for_turn(record, role)
    if committed is not None:
        sections.append(committed)
    else:
        for filename in ("IDENTITY.md", "SOUL.md", "AGENTS.md"):
            asset = member_home / filename
            if asset.is_file():
                sections.append(asset.read_text())
    manifest = yaml.safe_load((plugin / "plugin.yaml").read_text())
    builtins = set()
    for section in ("agent", "team"):
        for skill in manifest.get("skills", {}).get(section, []):
            if role in skill.get("roles", []) and skill["id"] != "mcporter":
                builtins.add(skill["id"])
                source = (plugin / skill["path"] / "SKILL.md").resolve()
                if not source.is_relative_to(plugin):
                    raise ValueError("Shared skill escapes plugin directory")
                sections.append(source.read_text())
    for name, value in record.get("desired", {}).get("inlineConfig", {}).items():
        if committed is None and name in {"identity", "soul", "agents"} and value:
            sections.append(name + ":\n" + value)
    for name in record.get("desired", {}).get("skills", []):
        if name in builtins:
            continue
        if not isinstance(name, str) or not name or name in {".", ".."} or "/" in name or "\\" in name:
            raise ValueError("Invalid assigned skill name")
        source = (member_home / "skills" / name / "SKILL.md").resolve()
        if not source.is_relative_to((member_home / "skills").resolve()):
            raise ValueError("Assigned skill escapes member directory")
        sections.append(source.read_text())
    sections.append("Use your registered native Task tool for Task operations. Read its verified receipts. "
                    "The task system delivers accepted outputs; do not duplicate task notifications. "
                    "Nested agents and background commands are unavailable in this candidate.")
    sections.append("Your assigned Skills are already included above. Do not reread their files. In an execution phase, use Read for prepared input files and Write for your own reports; delegate command execution to a teammate with Shell access.")
    return "\n\n".join(sections)


def authentication():
    from qoder_agent_sdk import qodercli_auth

    if os.getenv("AGENTTEAMS_QODER_SUBSCRIPTION") != "1":
        raise ValueError("Qoder requires qoder-subscription")
    return qodercli_auth()


def external_mcp(record, gateway_key):
    servers = {}
    for server in record.get("desired", {}).get("mcpServers", []):
        name = server.get("name")
        if not name or name == "agentteams" or name in servers:
            raise ValueError("Invalid or duplicate MCP server name")
        transport = server.get("transport") or "http"
        if transport not in {"http", "sse"} or not server.get("url"):
            raise ValueError("Qoder requires a declared HTTP/SSE MCP endpoint")
        headers = {}
        gateway = os.getenv("AGENTTEAMS_AI_GATEWAY_URL", "")
        if gateway and gateway_key and urlsplit(server["url"]).scheme == urlsplit(gateway).scheme and urlsplit(server["url"]).netloc == urlsplit(gateway).netloc:
            headers["Authorization"] = "Bearer " + gateway_key
        servers[name] = {"type": transport, "url": server["url"], "headers": headers}
    return servers
