"""Worker-local control plane for the bundled Qoder CLI. Never relay CLI output."""
import json
import os
from pathlib import Path
import re
import select
import shutil
import signal
import socket
import subprocess
import sys
import time
from urllib.parse import parse_qs, urlsplit

ROOT = Path("/var/lib/qoder-subscription")
HOME = ROOT / "profile"
MARK = ROOT / "authorized"
SOCKET = "/run/qoder-account.sock"
CLI = "/opt/at/qodercli"
UID = 10301
FIELDS = {"challenge", "challenge_method", "nonce", "machine_id", "client_id"}
FALSE = {"authenticated": False}


def login_url(data):
    match = re.search(rb'https://qoder\.com/device/selectAccounts\?[^\s\x1b]+(?=[\s\x1b])', data)
    if match:
        raw = match.group().decode("ascii")
        parts = urlsplit(raw)
        query = parse_qs(parts.query, keep_blank_values=True, strict_parsing=True)
        if (len(raw) <= 4096 and not parts.fragment and query.keys() == FIELDS and query["challenge_method"] == ["S256"]
                and all(len(v) == 1 and v[0] for v in query.values())):
            return raw
        raise ValueError("Invalid device link")


def launch(args, *, worker=False):
    env = dict(os.environ) if worker else {"PATH": "/usr/local/bin:/usr/bin:/bin", "LANG": "C.UTF-8"}
    for key in ("QODER_MODEL_ROUTE", "QODER_ACCOUNT_MODEL", "QODER_SDK_CUSTOM_BASE_URL_BYOK",
                "QODER_PERSONAL_ACCESS_TOKEN", "QODER_SERVICE_ACCOUNT_KEY", "AGENTTEAMS_WORKER_GATEWAY_KEY"):
        env.pop(key, None)
    env.update(HOME=str(HOME), QODER_CONFIG_DIR=str(HOME / ".qoder"), CI="1", QODER_AUTH_MODE="local")
    return subprocess.Popen(args, cwd=HOME, env=env, user=UID, group=UID, extra_groups=[],
                            stdin=subprocess.DEVNULL, start_new_session=True,
                            stdout=None if worker else subprocess.PIPE,
                            stderr=None if worker else subprocess.STDOUT)


def stop(proc):
    if proc is None:
        return
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    proc.wait()
    if proc.stdout:
        proc.stdout.close()


def stop_member(proc):
    if not proc:
        return
    # runtime_supervisor creates a fresh session for the bridge. Forward
    # shutdown before cleaning up any remaining dedicated-UID processes.
    proc.terminate()
    try:
        proc.wait(timeout=6)
    except subprocess.TimeoutExpired:
        stop(proc)
    for entry in Path("/proc").glob("[0-9]*"):
        try:
            if entry.stat().st_uid == UID:
                os.kill(int(entry.name), signal.SIGKILL)
        except ProcessLookupError:
            pass
        except FileNotFoundError:
            pass


def logged_in():
    proc = launch([CLI, "status", "-o", "json"])
    try:
        data, _ = proc.communicate(timeout=15)
        return json.loads(data)["logged_in"] is True
    finally:
        stop(proc)


class Account:
    pending = member = ticket = None
    deadline = 0

    def reset(self):
        stop(self.pending)
        self.pending = self.ticket = None
        MARK.unlink(missing_ok=True)
        if HOME.exists():
            shutil.rmtree(HOME)
        HOME.mkdir(mode=0o700)
        os.chown(HOME, UID, UID)

    def start(self, ticket):
        if MARK.exists():
            if logged_in():
                raise ValueError("Already connected")
            stop_member(self.member)
            self.member = None
        self.reset()
        self.pending = launch([CLI, "login"])
        self.ticket = ticket
        self.deadline = time.monotonic() + 300
        data = b""
        try:
            while len(data) < 65536 and time.monotonic() < self.deadline - 270:
                if select.select([self.pending.stdout], [], [], 1)[0]:
                    chunk = os.read(self.pending.stdout.fileno(), 8192)
                    if not chunk:
                        break
                    data += chunk
                    url = login_url(data)
                    if url:
                        return {"url": url}
            raise TimeoutError("No device link")
        except Exception:
            self.reset()
            raise

    def run(self):
        self.member = launch(["bash", "/opt/agentteams/entrypoint.sh"], worker=True)

    def tick(self):
        if self.pending:
            if time.monotonic() >= self.deadline:
                self.reset()
            elif self.pending.poll() is not None:
                try:
                    if self.pending.returncode == 0 and logged_in():
                        self.pending.stdout.close()
                        self.pending = None
                        MARK.write_text(self.ticket)
                        self.run()
                finally:
                    if self.pending:
                        self.reset()
            elif select.select([self.pending.stdout], [], [], 0)[0]:
                os.read(self.pending.stdout.fileno(), 8192)
        if self.member and self.member.poll() is not None:
            raise SystemExit(1)

    def handle(self, op, ticket):
        if not re.fullmatch("[a-f0-9]{32}", ticket):
            raise ValueError("Invalid ticket")
        if op == "start":
            return self.start(ticket)
        if op == "cancel":
            if self.pending and ticket == self.ticket:
                self.reset()
            return FALSE
        if op == "status":
            if self.pending:
                return {"reason": "pending"} if ticket == self.ticket else FALSE
            return {"authenticated": MARK.exists() and logged_in()}
        if op == "models" and MARK.exists():
            return {"models": [{"id": "auto", "name": "Auto", "efforts": []}]}
        if op == "logout":
            stop_member(self.member)
            self.member = None
            self.reset()
            return FALSE
        raise ValueError("Unsupported operation")


def serve(sock):
    if not os.path.ismount(ROOT):
        raise RuntimeError("Private volume required")
    ROOT.chmod(0o711)
    Path(SOCKET).unlink(missing_ok=True)
    sock.bind(SOCKET)
    os.chmod(SOCKET, 0o600)
    sock.listen(4)
    sock.settimeout(0.5)
    account = Account()
    if MARK.exists() and logged_in():
        account.run()
    else:
        account.reset()
    while True:
        account.tick()
        try:
            conn, _ = sock.accept()
        except TimeoutError:
            continue
        with conn:
            conn.settimeout(5)
            try:
                result = account.handle(*json.loads(conn.recv(512)))
            except Exception:
                result = {"error": True}
            try:
                conn.sendall(json.dumps(result).encode())
            except OSError:
                pass


if __name__ == "__main__":
    os.umask(0o077)
    with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as sock:
        if sys.argv[1:] == ["serve"]:
            serve(sock)
        else:
            sock.connect(SOCKET)
            sock.sendall(json.dumps(sys.argv[1:]).encode())
            result = json.loads(sock.recv(8192))
            if "error" in result:
                sys.exit(1)
            print(json.dumps(result))
