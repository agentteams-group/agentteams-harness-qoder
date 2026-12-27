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


class RegistrationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from unittest.mock import AsyncMock, Mock, patch
        self.runtime = Probe()
        self.runtime.matrix = Mock()
        self.runtime.inbox = Mock()
        self.events = self.enterContext(patch("runtime_observability.event"))
        self.delay = self.enterContext(patch("agentteams_qoder.runtime.asyncio.sleep", new_callable=AsyncMock))

    async def test_registration_and_poll_outages_do_not_restart_the_receiver(self):
        from task_recovery import RecoveryUnavailable
        self.runtime.matrix.start.side_effect = [RecoveryUnavailable("offline")] * 4 + [None]
        self.runtime.inbox.poll.side_effect = [RecoveryUnavailable("offline")] * 4 + [asyncio.CancelledError()]
        with self.assertRaises(asyncio.CancelledError):
            await self.runtime.run()
        self.assertEqual(self.runtime.matrix.start.call_count, 5)
        self.assertEqual(self.runtime.inbox.poll.call_count, 5)
        self.assertEqual(self.delay.await_count, 8)
        self.assertEqual(self.events.call_count, 8)

    async def test_stop_during_registration_backoff_does_not_start_polling(self):
        from task_recovery import RecoveryUnavailable
        self.runtime.matrix.start.side_effect = RecoveryUnavailable("offline")
        self.delay.side_effect = asyncio.CancelledError()
        with self.assertRaises(asyncio.CancelledError):
            await self.runtime.run()
        self.runtime.matrix.start.assert_called_once()
        self.runtime.inbox.poll.assert_not_called()

    async def test_registration_denial_and_missing_dependencies_are_terminal(self):
        from task_recovery import RecoveryConflict, RecoveryUnavailable
        from urllib.error import HTTPError
        denied = RecoveryUnavailable("unauthorized")
        denied.__cause__ = HTTPError("https://example.invalid", 401, "", {}, None)
        for failure in (denied, RecoveryConflict("wrong instance"), FileNotFoundError("dependency")):
            self.runtime.matrix.start.side_effect = [failure, AssertionError("unexpected retry")]
            with self.assertRaises(type(failure)):
                await self.runtime.run()
        self.runtime.inbox.poll.assert_not_called()
        self.delay.assert_not_awaited()
