"""Run the official CLI in a disposable container without authorizing an account."""
import argparse
import json
import secrets
import subprocess
import time
from urllib.parse import urlsplit


def run(image, expiry):
    container = subprocess.check_output([
        "docker", "run", "-d", "--tmpfs", "/var/lib/qoder-subscription",
        "-e", "AGENTTEAMS_QODER_SUBSCRIPTION=1", "-e", "AGENTTEAMS_WORKER_NAME=probe",
        image], text=True).strip()

    def call(action, ticket):
        # Never print the URL or send it to a browser.
        proc = subprocess.run(["docker", "exec", container, "/opt/venv/bin/python", "-I",
                               "/opt/at/account.py", action, ticket], capture_output=True, timeout=45)
        if proc.returncode:
            raise RuntimeError("device probe failed during " + action)
        return json.loads(proc.stdout)

    def start(ticket):
        result = call("start", ticket)
        link = urlsplit(result["url"])
        if (link.scheme, link.netloc, link.path) != ("https", "qoder.com", "/device/selectAccounts"):
            raise RuntimeError("unexpected login origin")
        return result["url"]

    try:
        for _ in range(30):
            if not subprocess.call(["docker", "exec", container, "test", "-S", "/run/qoder-account.sock"]):
                break
            time.sleep(0.2)
        old, new = secrets.token_hex(16), secrets.token_hex(16)
        off, pending = {"authenticated": False}, {"reason": "pending"}
        assert call("status", old) == off
        first = start(old)
        assert call("status", old) == pending
        second = start(new)
        assert first != second and call("status", old) == off
        call("cancel", old)
        assert call("status", new) == pending
        call("cancel", new)
        assert call("status", new) == off
        print("PASS device link, replacement, stale cancellation and cancellation", flush=True)
        if expiry:
            ticket = secrets.token_hex(16)
            before = time.monotonic()
            start(ticket)
            assert call("status", ticket) == pending
            while call("status", ticket) == pending:
                if time.monotonic() - before > 315:
                    raise TimeoutError("login did not expire")
                time.sleep(5)
            assert call("status", ticket) == off
            print("PASS unauthorised login ended after", round(time.monotonic() - before), "seconds")
        assert call("logout", new) == off
        assert call("status", new) == off
    finally:
        subprocess.run(["docker", "stop", "-t", "3", container], check=True, stdout=subprocess.DEVNULL)
        subprocess.run(["docker", "rm", container], check=True, stdout=subprocess.DEVNULL)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image")
    parser.add_argument("--expiry", action="store_true")
    args = parser.parse_args()
    run(args.image, args.expiry)
