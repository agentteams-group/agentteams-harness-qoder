import unittest
from unittest.mock import Mock

from qoder_agent_sdk import AssistantMessage, ThinkingBlock, StreamEvent, TextBlock

from agentteams_qoder.display import TurnDisplay


class DisplayTests(unittest.IsolatedAsyncioTestCase):
    async def test_shell_receipt(self):
        from pathlib import Path
        import tempfile
        client = Mock()
        client.send_content.return_value = "$start"
        display = TurnDisplay(client, {"room_id": "!room", "event_id": "$source"})
        with tempfile.TemporaryDirectory() as root:
            display.task_output = root
            await display.tool("Bash", "one", {"command": "touch other"})
            Path(root, "actual").touch()
            await display.tool("Bash", "one", finished=True)
        block = client.send_content.call_args.args[1]["m.new_content"]["org.agentteams.run"]["blocks"][0]
        self.assertEqual(block["file_activity"]["path"], "actual")

    async def test_file_activity_is_stable_across_receipts(self):
        client = Mock()
        client.send_content.return_value = "$start"
        display = TurnDisplay(client, {"room_id": "!room", "event_id": "$source"})
        await display.tool("Edit", "one", {"file_path": "src/a", "new_string": "private"})
        await display.tool("Edit", "one", finished=True)
        block = client.send_content.call_args.args[1]["m.new_content"]["org.agentteams.run"]["blocks"][0]
        self.assertEqual(block["file_activity"], {"path": "src/a"})
        self.assertNotIn("new_string", block["arguments"])


    async def test_native_task_output_preserves_subdirectory_without_git(self):
        import tempfile
        from pathlib import Path
        client = Mock()
        client.send_content.return_value = "$start"
        display = TurnDisplay(client, {"room_id": "!room", "event_id": "$source"})
        with tempfile.TemporaryDirectory() as root:
            display.task_output = root
            await display.tool("Write", "one", {"file_path": str(Path(root, "docs", "actual.md")), "content": "preview"})
            await display.tool("Write", "one", finished=True)
        initial = client.send_content.call_args_list[0].args[1]["org.agentteams.run"]["blocks"][0]
        terminal = client.send_content.call_args.args[1]["m.new_content"]["org.agentteams.run"]["blocks"][0]
        self.assertEqual(initial["file_activity"]["path"], "docs/actual.md")
        self.assertEqual(initial["file_activity"], terminal["file_activity"])
        self.assertEqual(initial["arguments"]["content"], "preview")
        self.assertNotIn("content", terminal["arguments"])

    async def test_failed_command_and_private_output_are_not_announced(self):
        import tempfile
        from pathlib import Path
        client = Mock()
        client.send_content.return_value = "$start"
        display = TurnDisplay(client, {"room_id": "!room", "event_id": "$source"})
        with tempfile.TemporaryDirectory() as root:
            display.task_output = root
            for name, failed in [("failed.md", True), (".env", False), ("credentials.json", False)]:
                await display.tool("Bash", name, {"command": "example"})
                Path(root, name).touch()
                await display.tool("Bash", name, finished=True, failed=failed)
                block = client.send_content.call_args.args[1]["m.new_content"]["org.agentteams.run"]["blocks"][0]
                self.assertNotIn("file_activity", block)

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

    async def test_progress_excludes_private_inputs_and_results_on_both_revisions(self):
        client = Mock()
        client.send_content.return_value = "$first"
        display = TurnDisplay(client, {"room_id": "!room", "event_id": "$source"})
        for name, args in [
            ("Write", {"file_path": "/repo/.env.local", "content": "do-not-emit"}),
            ("Edit", {"file_path": "config.py", "new_string": 'token = "do-not-emit"'}),
            ("Read", {"file_path": "credentials.json"}),
            ("mcp__agentteams__task", {"message": "do-not-emit"}),
        ]:
            await display.tool(name, name, args)
            await display.tool(name, name, result="do-not-emit")
        self.assertNotIn("do-not-emit", str(client.send_content.call_args_list))
        self.assertNotIn(".env.local", str(client.send_content.call_args_list))
        self.assertNotIn("credentials.json", str(client.send_content.call_args_list))
        self.assertEqual(client.send_content.call_count, 8)

    async def test_large_file_preview_keeps_checkout_and_failed_status(self):
        import json
        import subprocess
        import tempfile
        from pathlib import Path
        client = Mock()
        client.send_content.return_value = "$first"
        display = TurnDisplay(client, {"room_id": "!room", "event_id": "$source"})
        with tempfile.TemporaryDirectory() as root:
            subprocess.run(["git", "init", "-q", "-b", "feature", root], check=True)
            args = {"file_path": str(Path(root) / "mod.py"), "content": "字" * 6000}
            await display.tool("Write", "edit", args)
            await display.tool("Write", "edit", failed=True)
            block = client.send_content.call_args.args[1]["m.new_content"]["org.agentteams.run"]["blocks"][0]
            self.assertEqual(block["file_activity"]["branch"], "feature")
            self.assertEqual(block["file_activity"]["path"], "mod.py")
            self.assertTrue(block["arguments"]["truncated"])
            self.assertLess(len(json.dumps(block, ensure_ascii=False).encode()), 8192)
            self.assertEqual(block["status"], "failed")
