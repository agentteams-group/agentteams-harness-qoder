import unittest
from unittest.mock import Mock, patch

from qoder_agent_sdk import AssistantMessage, ThinkingBlock, StreamEvent, TextBlock

from agentteams_qoder.display import TurnDisplay


class DisplayTests(unittest.IsolatedAsyncioTestCase):
    async def test_partial_thinking_closes_its_existing_card_when_final_text_arrives(self):
        client = Mock()
        client.send_content.return_value = "$thinking"
        display = TurnDisplay(client, {"room_id": "!room", "event_id": "$source"})
        await display.message(StreamEvent("start", "session", {"type": "message_start", "message": {"id": "native"}}))
        await display.message(StreamEvent("delta", "session", {"type": "content_block_delta", "delta": {"type": "thinking_delta", "thinking": "Synthetic reasoning"}}))
        await display.message(AssistantMessage([TextBlock("Final response")], "fixture", message_id="final"))
        content = client.send_content.call_args.args[1]
        self.assertEqual(content["m.relates_to"]["event_id"], "$thinking")
        self.assertFalse(content["m.new_content"]["org.agentteams.run"]["blocks"][0]["isStreaming"])

    async def test_tool_terminal_edits_preserve_native_id_arguments_and_progress_flag(self):
        client = Mock()
        client.send_content.return_value = "$root"
        display = TurnDisplay(client, {"room_id": "!room", "event_id": "$source"})
        await display.tool("Read", "native-call", {"file_path": "fixture.txt"})
        await display.tool("Read", "native-call", result="file contents")
        initial = client.send_content.call_args_list[0].args[1]
        terminal = client.send_content.call_args_list[1].args[1]
        self.assertEqual(initial["org.agentteams.run"]["blocks"][0]["status"], "running")
        self.assertEqual(terminal["m.relates_to"], {"rel_type": "m.replace", "event_id": "$root"})
        block = terminal["m.new_content"]["org.agentteams.run"]["blocks"][0]
        self.assertEqual((block["tool_call_id"], block["status"]), ("native-call", "succeeded"))
        self.assertEqual(block["arguments"], {"file_path": "fixture.txt"})
        self.assertTrue(terminal["m.new_content"]["org.agentteams.progress_only"])

    async def test_thinking_uses_shared_blocks_and_can_be_suppressed(self):
        client = Mock()
        source = {"room_id": "!room", "event_id": "$source"}
        message = AssistantMessage([ThinkingBlock("Synthetic reasoning", "")], "fixture", message_id="message")
        await TurnDisplay(client, source, thinking=False).message(message)
        client.send_content.assert_not_called()
        await TurnDisplay(client, source).message(message)
        block = client.send_content.call_args.args[1]["org.agentteams.run"]["blocks"][0]
        self.assertEqual(block, {"type": "thinking", "content": "Synthetic reasoning", "isStreaming": False})

    async def test_confirmed_supplement_uses_context_and_preserves_old_tool_segment(self):
        client = Mock()
        client.send_content.return_value = "$run-block"
        display = TurnDisplay(client, {"room_id": "!room", "event_id": "$source"})
        await display.tool("Read", "first")
        model = ("https://gateway.test", "test-key", "test-model", "chat")
        with patch("runtime_feedback.supplement_feedback", return_value="I’ll check the current path.") as generate:
            display.continue_after("$supplement", "Count files", "Just give me the path", model)
            display.continue_after("$supplement", "Count files", "Just give me the path", model)
            await display.tool("Read", "first", result="old result")
            await display.tool("Path", "next")
            await display.close()
        generate.assert_called_once()
        self.assertEqual(generate.call_args.args[1]["latest_user_message"], "Just give me the path")
        rows = [call.args[1] for call in client.send_content.call_args_list]
        prior = next(row["m.new_content"] for row in rows if "m.new_content" in row)
        self.assertNotIn("supplement_event_id", prior["org.agentteams.run"])
        next_tool = next(row for row in rows if row["org.agentteams.run"]["blocks"][0].get("tool_call_id") == "next")
        self.assertEqual(next_tool["org.agentteams.run"]["supplement_event_id"], "$supplement")
        feedback, = [row for row in rows if row["org.agentteams.run"].get("supplement_ack")]
        self.assertEqual(feedback["m.relates_to"]["m.in_reply_to"]["event_id"], "$supplement")
