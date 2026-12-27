import asyncio
from types import SimpleNamespace
import unittest

from agentteams_qoder.runtime import Runtime


class Probe(Runtime):
    def __init__(self):
        self.running = {}
        self.pending_requests = {}
        self.active = None
        self.store = SimpleNamespace(lock=asyncio.Lock(), committed=None)
        self.client = SimpleNamespace(config={})

    async def hold(self, label, wait):
        self.active = {"run": label}
        self.store.committed = label
        self.pending_requests[label] = True
        await wait.wait()
        return label


class SchedulerTests(unittest.IsolatedAsyncioTestCase):
    def test_invalid_packet_cannot_select_digest(self):
        for packet in ("bad", {"channel_meta": 7}, {"channel_meta": {"teamharness_coordination": ["bad"]}}):
            item = {"room_id": "!a", "input": {"content": {"org.agentteams.coordination": packet}}}
            self.assertEqual(Runtime.session_key(item), ("!a", "chat"))

    async def test_independent_rooms_digest_and_same_session_order(self):
        root = Probe()
        waiting, ready = asyncio.Event(), asyncio.Event()
        ready.set()
        a, b, reminder = ("!a", "chat"), ("!b", "chat"), ("!a", "digest")
        self.assertTrue(root.schedule(a, "hold", "a", waiting))
        self.assertFalse(root.schedule(a, "hold", "later", ready))
        self.assertTrue(root.schedule(b, "hold", "b", ready))
        self.assertTrue(root.schedule(reminder, "hold", "digest", ready))
        first, hold = root.running[a]
        second, quick = root.running[b]
        digest, other = root.running[reminder]
        self.assertEqual(await asyncio.gather(quick, other), ["b", "digest"])
        self.assertFalse(hold.done())
        self.assertIs(first.store.lock, second.store.lock)
        self.assertEqual(first.store.committed, "a")
        self.assertIsNone(root.store.committed)
        self.assertIsNot(first.client, second.client)
        self.assertNotIn("digest", first.pending_requests)
        def target(room, content):
            return root.control_target({"room_id":room, "input":{"content":content}})
        self.assertIs(target("!a", {"com.agentteams.answer":{"confirmation_id":"digest"}}), digest)
        self.assertIs(target("!a", {"com.agentteams.control":{"run_id":"digest"}}), digest)
        self.assertIs(target("!a", {"com.agentteams.control":{"run_id":"b"}}), first)
        self.assertIs(target("!other", {}), root)
        waiting.set()
        self.assertEqual(await hold, "a")

    def test_digest_key_is_separate_from_ordinary_room(self):
        item = {"room_id":"!a", "input":{"content":{"body":"digest"}}}
        self.assertEqual(Runtime.session_key(item), ("!a", "chat"))
        item["input"]["content"]["org.agentteams.coordination"] = {
            "channel_meta":{"teamharness_coordination":{"kind":"assistant_digest"}}}
        self.assertEqual(Runtime.session_key(item), ("!a", "digest"))
