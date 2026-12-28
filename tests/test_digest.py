import json
from unittest import TestCase
from urllib.error import HTTPError
from task_recovery import RecoveryConflict
from agentteams_qoder.digest import Digest


class DigestTests(TestCase):
    def setUp(self):
        self.key = "after-e3b0c44298fc1c149afbf4c8996fb924"
        self.doc = {"owner": "owner", "roomId": "!private", "revision": "r", "context": {"enabled": True}}
        self.doc.update(windowStart="2026-12-25T00:00:00Z", windowEnd="2026-12-26T00:00:00Z")
        row = dict(task_id="a", title="first", task_kind="main", status="done", created_at=self.doc["windowEnd"])
        self.pages = {0: dict(tasks=[row, dict(row, title="hidden", archived=True)], complete=True,
                              total=1, has_more=False, **{"from": 0})}
        self.posts = []
        self.receipt = None
        self.digest = Digest(self.request, {"teamharness_coordination": {"delivery_id": "owner"},
            "assistant_team": "one", "assistant_request_id": self.key}, "!private")

    def request(self, method, path, body=None):
        self.assertIn("?team=one", path)
        if method == "POST":
            self.assertEqual(path, "assistant/messages?team=one")
            self.posts.append(body)
            return dict(body, roomId="!private", status="skipped" if body.get("skip") else "sent",
                        messageId="" if body.get("skip") else "$event")
        if path.startswith("tasks"):
            return self.pages[int(path.split("&from=")[1])]
        if path.startswith("assistant/messages/"):
            if not self.receipt:
                raise RecoveryConflict() from HTTPError(path, 404, "missing", {}, None)
            return self.receipt
        return self.doc

    def test_window_and_pagination(self):
        page = self.pages[0]
        row = page["tasks"][0]
        page.update(total=3, has_more=True, next_from=1)
        self.pages[1] = dict(page, has_more=False, tasks=[
            dict(row, task_id="b", title="old", created_at=self.doc["windowStart"]),
            dict(row, task_id="c", title="second"), dict(row, task_kind="execution")], **{"from": 1})
        result = json.loads(self.digest.prepare())
        self.assertEqual(result["newUnarchivedMainTasksByCurrentStatus"], {"done": 2})
        self.assertEqual([t["title"] for t in result["tasks"]], ["first", "second"])
        self.pages[1]["tasks"].append(row)
        self.assertTrue(json.loads(self.digest.prepare())["partialTaskList"])
        page.update(next_from=0)
        self.assertTrue(json.loads(self.digest.prepare())["partialTaskList"])

    def test_model_cannot_change_scope_or_send_on_skip(self):
        prompt = self.digest.prepare()
        self.assertIn("first", prompt)
        self.assertNotIn("hidden", prompt)
        self.digest.finish(json.dumps(dict(skip=True, text="must not send", reason="quiet", summary="private",
                                           owner="other", requestId="forged", team="other", roomId="!other")))
        self.assertEqual(self.posts, [dict(skip=True, reason="quiet", summary="private", contextRevision="r",
                                           owner="owner", requestId=self.key)])

    def test_pending_reuses_exact_content_and_delivered_does_not_repeat(self):
        self.receipt = dict(requestId=self.key, roomId="!private", text="one", summary="prior", contextRevision="old")
        self.assertIsNone(self.digest.prepare())
        self.assertEqual(self.posts[0]["contextRevision"], "old")
        self.receipt["messageId"] = "$sent"
        self.assertIsNone(self.digest.prepare())
        self.assertEqual(len(self.posts), 1)

    def test_stale_schedule_or_owner(self):
        self.doc["context"]["lastRun"] = "changed"
        self.assertIsNone(self.digest.prepare())
        self.doc["owner"] = "other"
        with self.assertRaises(ValueError):
            self.digest.prepare()
        self.assertFalse(self.posts)

    def test_new_revision_blocks_stale_send(self):
        self.digest.prepare()
        self.doc["revision"] = "another"
        with self.assertRaises(ValueError):
            self.digest.finish('{"text":"update","summary":"private","skip":false}')
        self.assertFalse(self.posts)

    def test_valid_send_and_invalid_output(self):
        self.digest.prepare()
        for malformed in ("NO_REPLY", "{}", '{"skip":1}', '{"skip":false,"summary":"private"}'):
            with self.assertRaises(ValueError):
                self.digest.finish(malformed)
        self.assertFalse(self.posts)
        self.digest.finish('{"text":"update","summary":"private","skip":false}')
        self.assertEqual(self.posts[0]["text"], "update")
