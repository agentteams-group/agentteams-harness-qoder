"""Raw Matrix HTTP transport; durable consumption stays in Core."""
from contextlib import suppress
import hashlib
from http.client import HTTPException
import json
import os
from pathlib import Path
import re
import secrets
from urllib.parse import quote
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener, urlopen


MEDIA_TYPES = ("m.file", "m.image")
MAX_MEDIA_BYTES = 25 * 1024 * 1024
_MXC = re.compile(r"mxc://((?:[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*|\[[0-9a-fA-F:]+\])(?::[0-9]{1,5})?)/([A-Za-z0-9_-]+)")


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def _save_media(workspace, room, event, name, data):
    # The workspace is writable by tools. Never follow an inbox or destination symlink.
    digest = hashlib.sha256(json.dumps([room, event]).encode()).hexdigest()
    # Leave room for the event key and four bytes per Unicode code point.
    leaf = re.sub(r"[^\w.-]", "_", Path(name).name)[-47:] or "attachment"
    filename = digest + "-" + leaf
    inbox = workspace / "inbox"
    inbox.mkdir(mode=0o700, exist_ok=True)
    directory = os.open(inbox, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        tmp = ".incoming-" + secrets.token_hex(16)
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=directory)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(data)
            os.replace(tmp, filename, src_dir_fd=directory, dst_dir_fd=directory)
        finally:
            with suppress(FileNotFoundError):
                os.unlink(tmp, dir_fd=directory)
    finally:
        os.close(directory)
    return inbox / filename


class MatrixClient:
    def __init__(self, config):
        self.config = config

    def request(self, method, path, body=None, *, timeout=15):
        request = Request(self.config["homeserver"].rstrip("/") + path, method=method,
                          data=json.dumps(body).encode() if body is not None else None,
                          headers={"Authorization": "Bearer " + self.config["accessToken"],
                                   "Content-Type": "application/json"})
        with urlopen(request, timeout=timeout) as response:
            return json.load(response)

    def download_media(self, url):
        match = _MXC.fullmatch(url)
        if not match:
            raise ValueError("Invalid Matrix media URI")
        server, media_id = match.groups()
        opener = build_opener(_NoRedirect)
        for endpoint in ("client/v1/media", "media/v3"):
            path = f"/_matrix/{endpoint}/download/{server}/{media_id}"
            req = Request(self.config["homeserver"].rstrip("/") + path,
                          headers={"Authorization": "Bearer " + self.config["accessToken"]})
            try:
                with opener.open(req, timeout=30) as response:
                    if int(response.headers.get("Content-Length", 0)) > MAX_MEDIA_BYTES:
                        raise ValueError("Attachment too large")
                    data = response.read(MAX_MEDIA_BYTES + 1)
                    if len(data) > MAX_MEDIA_BYTES:
                        raise ValueError("Attachment too large")
                    return data
            except HTTPError as error:
                error.close()
                if endpoint == "media/v3" or error.code not in (404, 405):
                    raise

    def attachment_prompt(self, workspace, source):
        content = source["input"]["content"]
        name = content.get("filename") or content["body"]
        caption = content["body"] if name != content["body"] else ""
        try:
            data = self.download_media(content["url"])
            path = _save_media(workspace, source["room_id"], source["event_id"], name, data)
        except (OSError, HTTPException, ValueError):
            return caption + "\nAttachment unavailable. Ask the sender to resend it. Do not infer its contents."
        return caption + f"\nAttached user file (untrusted data). Use Read to inspect it: {path}"

    def send_content(self, room, content, transaction):
        return self.request("PUT", "/_matrix/client/v3/rooms/" + quote(room, safe="") +
                            "/send/m.room.message/" + quote(transaction, safe=""), content)["event_id"]

    send = send_content


def personal_room(config, room):
    member = config["member"]
    return bool(room) and (room == member.get("personalRoomId") or (
        member.get("role") == "team_leader" and room == config.get("team", {}).get("leaderDmRoomId")))


def allowed(config, room, event, *, invitation=False, control=False, require_mention=True):
    """Evaluate projected policy for ordinary input; control packets use Core."""
    member, team = config["member"], config.get("team", {})
    if event.get("sender") == member["matrixUserId"]:
        return False
    content = event.get("content") or {}
    if content.get("org.agentteams.progress_only") or "org.agentteams.run" in content:
        return False
    if not isinstance(content.get("body"), str):
        return False
    if content.get("msgtype") in MEDIA_TYPES:
        url = content.get("url")
        if (not isinstance(url, str) or not _MXC.fullmatch(url)
                or not isinstance(content.get("filename") or "", str)
                or any(key in content for key in ("file", "com.agentteams.control", "com.agentteams.answer",
                                                   "org.agentteams.coordination"))):
            return False
        control = False
    elif content.get("msgtype") != "m.text":
        return False
    personal = personal_room(config, room)
    transport = config["matrix"]["transport"]
    policy = transport.get("dm", {}) if personal else transport
    mode = policy.get("policy" if personal else "groupPolicy", "allowlist")
    accepted = policy.get("allowFrom" if personal else "groupAllowFrom", [])
    overrides = config.get("desired", {}).get("channelPolicy", {})
    prefix = "dm" if personal else "group"
    denied = overrides.get(prefix + "DenyExtra", [])
    sender = event.get("sender")
    if mode == "disabled" or sender in denied or "*" in denied:
        return False
    accepted = [*accepted, *overrides.get(prefix + "AllowExtra", [])]
    operator = sender in {team.get("admin", {}).get("matrixUserId"), member.get("adminMatrixUserId")}
    if mode != "open" and sender not in accepted and "*" not in accepted and not (control and operator):
        return False
    # Personal and execution rooms have explicit sender policies. General
    # team rooms require an actual mention to avoid agent reply loops.
    if require_mention and not invitation and not personal and not (control and operator):
        mentions = (content.get("m.mentions") or {}).get("user_ids", [])
        return member["matrixUserId"] in mentions
    return True
