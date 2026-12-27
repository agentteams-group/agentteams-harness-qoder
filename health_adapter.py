"""Harness-owned model probe. No Agent turn, Task, tool or session is created."""
import argparse
import hashlib
import json
import os
import subprocess
import urllib.request


def configuration():
    if os.getenv("AGENTTEAMS_QODER_SUBSCRIPTION") != "1":
        raise NotImplementedError("Qoder requires qoder-subscription")
    return "qoder-subscription", "", "auto", "account"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def account_check():
    """Probe the private CLI session without triggering a billable turn."""
    try:
        probe = subprocess.run(["/opt/at/qodercli", "status", "-o", "json"],
                               stdin=subprocess.DEVNULL, capture_output=True, timeout=15)
        if json.loads(probe.stdout).get("logged_in") is not True:
            return {"status": "failed", "reason": "authentication"}
        # The bridge checks the selected model via the SDK during startup.
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
        with opener.open("http://127.0.0.1:8088/healthz", timeout=3) as response:
            if json.load(response).get("model_ready") is True:
                return {"status": "ok", "reason": "ok"}
    except subprocess.TimeoutExpired:
        return {"status": "failed", "reason": "timeout"}
    except (OSError, ValueError, AttributeError):
        return {"status": "failed", "reason": "upstream_unavailable"}
    return {"status": "failed", "reason": "model_or_endpoint"}


def readiness():
    if os.getenv("AGENTTEAMS_QODER_SUBSCRIPTION") == "1":
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
        with opener.open("http://127.0.0.1:8088/healthz", timeout=2) as response:
            status = json.load(response)
        ready = status.get("ok") is True and status.get("runtime") == "qoder"
        return {"version": 1, "status": "ready" if ready else "starting",
                "matrix_verified": ready, "evidence": "matrix_sync"}
    return {"version": 1, "status": "starting", "evidence": "native_probe_pending"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--configuration", action="store_true")
    parser.add_argument("--readiness", action="store_true")
    args = parser.parse_args()
    if args.readiness:
        try:
            result=readiness()
        except (OSError,ValueError,TypeError,AttributeError,subprocess.SubprocessError):
            result={"version":1,"status":"starting","evidence":"native_probe_pending"}
        print(json.dumps(result))
        return
    try:
        config = configuration()
        digest = hashlib.sha256(json.dumps(config).encode()).hexdigest()
        if args.configuration:
            print(digest)
            return
        result = dict(account_check(), configuration=digest)
    except NotImplementedError:
        result = {"status": "unknown", "reason": "unsupported"}
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        result = {"status": "unknown", "reason": "configuration"}
    print(json.dumps(result))


if __name__ == "__main__":
    main()
