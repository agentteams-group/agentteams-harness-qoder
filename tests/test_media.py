import asyncio
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from agentteams_qoder.runtime import Runtime
from agentteams_qoder.transport import MatrixClient
from test_config import record


class MediaTests(unittest.TestCase):
    def setUp(self):
        self.runtime = Runtime.__new__(Runtime)
        self.runtime.config = record()
        self.runtime.role = "worker"
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.runtime.home = Path(tmp.name)
        (self.runtime.home / "workspace").mkdir()
        self.requests = []
        requests = self.requests

        class Server(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                requests.append((self.path, self.headers.get("Authorization")))
                if self.path.endswith("/redirect"):
                    self.send_response(302)
                    self.send_header("Location", "/not-media")
                elif self.path.endswith("/legacy") and "/client/" in self.path:
                    self.send_response(404)
                else:
                    self.send_response(200)
                self.end_headers()
                self.wfile.write(b"unique test bytes")

        server = ThreadingHTTPServer(("127.0.0.1", 0), Server)
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": .02}, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.runtime.client = MatrixClient({"homeserver": f"http://127.0.0.1:{server.server_port}", "accessToken": "fixture"})

    def event(self, **changes):
        return {"event_id": "$file", "type": "m.room.message", "sender": "@human:test",
                "content": {"msgtype": "m.file", "body": "read the label", "filename": "../../proof.txt",
                            "url": "mxc://test:8448/blob", **changes}}

    def source(self, **changes):
        return {"room_id": "!dm:test", "event_id": "$file", "input": self.event(**changes)}

    def test_admission_preserves_policy_and_never_treats_a_caption_as_a_command(self):
        r = self.runtime
        for kind in ("m.file", "m.image"):
            event = self.event(msgtype=kind, body="/approve a")
            self.assertEqual(r.classify("!dm:test", event), ("message", None))
            self.assertFalse(asyncio.run(r.control(self.source(msgtype=kind, body="/approve a"))))
            self.assertIsNone(r.classify("!group:test", event))
            self.assertIsNone(r.classify("!dm:test", {**event, "sender": "@other:test"}))
        for key in ("com.agentteams.control", "com.agentteams.answer", "org.agentteams.progress_only"):
            self.assertIsNone(r.classify("!dm:test", self.event(**{key: True})))
        for uri in ("https://remote.example/download", "mxc://test/..", "mxc://test/x?extra", "mxc://test/x/y", None):
            self.assertIsNone(r.classify("!dm:test", self.event(url=uri)))
        event = self.event()
        event["sender"] = "@leader:test"
        self.assertIsNone(r.classify("!group:test", event))
        event["content"]["m.mentions"] = {"user_ids": ["@worker:test"]}
        self.assertEqual(r.classify("!group:test", event), ("message", None))
        self.assertFalse(self.requests)

    def test_same_filename_in_different_events_and_replay(self):
        r = self.runtime
        for eid in ("$first", "$second", "$first"):
            source = dict(self.source(), event_id=eid)
            _, text = r.prepare(source)
            self.assertIn("read the label", text)
            self.assertNotIn("../", text)
            files = list((r.home / "workspace").rglob("*.txt"))
            self.assertTrue(any(str(p) in text for p in files))
            self.assertTrue(all(p.read_bytes() == b"unique test bytes" for p in files))
        self.assertEqual(len(files), 2)
        self.assertEqual(self.requests[0], ("/_matrix/client/v1/media/download/test:8448/blob", "Bearer fixture"))

    def test_filename_only_and_legacy_download(self):
        _, text = self.runtime.prepare(self.source(url="mxc://test/legacy", msgtype="m.image",
                                                   body="picture.png", filename=None))
        self.assertNotIn("picture.png\n", text)
        self.assertIn(".png", text)
        self.assertEqual(len(self.requests), 2)
        self.assertIn("/media/v3/download/", self.requests[1][0])

    def test_failure_does_not_follow_redirect_or_reveal_secrets(self):
        _, text = self.runtime.prepare(self.source(url="mxc://test/redirect"))
        self.assertEqual(len(self.requests), 1)
        self.assertIn("unavailable", text)
        self.assertNotIn("fixture", text)
        with patch("agentteams_qoder.transport.MAX_MEDIA_BYTES", 8):
            _, text = self.runtime.prepare(self.source())
        self.assertIn("unavailable", text)
        self.assertFalse(list((self.runtime.home / "workspace").rglob("*.txt")))

    def test_symlink_cannot_redirect_a_workspace_write(self):
        r = self.runtime
        (r.home / "workspace/inbox").symlink_to(r.home)
        self.assertIn("unavailable", r.prepare(self.source())[1])
        self.assertFalse(list(r.home.glob("*.txt")))
