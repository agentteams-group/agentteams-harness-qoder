import unittest
from unittest.mock import Mock, AsyncMock, patch

from agentteams_qoder.runtime import Runtime
from test_config import record


class LeaderIntakeTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.runtime = Runtime.__new__(Runtime)
        self.runtime.config = record()
        self.runtime.role = "leader"
        self.runtime.config["member"]["role"] = "team_leader"
        self.runtime.client = Mock()
        self.runtime.matrix = Mock()
        self.event = {"sender": "@human:test", "type": "m.room.message", "event_id": "$input",
                      "content": {"msgtype": "m.text", "body": "继续处理"}}
        self.runtime.config["matrix"]["transport"]["groupAllowFrom"] = ["@human:test"]

    def test_only_eligible_leader_handles_unaddressed_group_input(self):
        with patch("leader_room_input.controller_json", return_value={"eligible": True}) as fetch:
            self.assertEqual(self.runtime.classify("!team", self.event), ("message", None, True))
            fetch.assert_called_once()
            fetch.return_value = {"eligible": False}
            self.assertIsNone(self.runtime.classify("!team", self.event))
            fetch.reset_mock()
            self.event["content"]["m.mentions"] = {"user_ids": ["@other:test"]}
            self.assertIsNone(self.runtime.classify("!team", self.event))
            self.event["content"].pop("m.mentions")
            self.runtime.role = "worker"
            self.assertIsNone(self.runtime.classify("!team", self.event))
            self.runtime.role = "leader"
            self.runtime.config["desired"]["channelPolicy"] = {"groupDenyExtra": ["@human:test"]}
            self.assertIsNone(self.runtime.classify("!team", self.event))
            fetch.assert_not_called()

    async def test_private_markers_never_reach_saved_reply(self):
        runtime = self.runtime
        runtime.classify = Mock(return_value=("message", None, True))
        source = dict(key="key", room_id="!team", event_id="$input", input=self.event,
                      work={"kind": "message", "leader_intake": True})
        runtime.matrix.message_claim.return_value = dict(recovery="resume", identity={})
        runtime.matrix.message_save_reply.return_value = {"execution": {}}
        runtime.deliver = AsyncMock(return_value="$reply")
        for answer, expected in [("PUBLIC_REPLY\n好的", "好的"), ("NO_REPLY", "NO_REPLY"), ("private reasoning", "NO_REPLY")]:
            runtime.execute = AsyncMock(return_value=answer)
            await runtime.process_message(source)
            runtime.matrix.message_save_reply.assert_called_with({}, expected)
        runtime.deliver.assert_awaited_once()
        self.assertEqual(runtime.matrix.message_complete.call_count, 2)
        runtime.classify.assert_not_called()
        runtime.config["desired"]["channelPolicy"] = {"groupDenyExtra": ["@human:test"]}
        runtime.execute.reset_mock()
        await runtime.process_message(source)
        runtime.execute.assert_not_awaited()
        runtime.matrix.message_cancel.assert_called_once()
