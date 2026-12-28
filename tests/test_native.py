import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock, patch

from agentteams_qoder.core import common
from agentteams_qoder.native import NativeTurn, TASK_TOOL
from agentteams_qoder.sessions import SessionStore


CORE = Path(os.environ["AT_SOURCE"]).resolve()
PLUGIN = CORE / "plugins/teamharness"


class NativeTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.recovery, self.matrix = Mock(), Mock()
        self.recovery.tools_current.return_value = {"execution": {"checkpoint": None}}
        self.recovery.begin_tools.return_value = "operation"
        self.turn = NativeTurn(PLUGIN, {"role": "worker", "sourceEvent": "$source"},
                               recovery=self.recovery, matrix=self.matrix, kind="task", identity={"task_id": "t"})

    async def test_actual_sdk_registration_preserves_public_schema(self):
        from mcp.types import ListToolsRequest

        server = self.turn.server()["instance"]
        result = await server.request_handlers[ListToolsRequest](ListToolsRequest(method="tools/list"))
        tools = result.root.tools
        self.assertEqual([tool.name for tool in tools], ["task"])
        self.assertEqual(tools[0].inputSchema, common(PLUGIN, "task_native").invoke({"operation": "schema", "role": "worker"})["inputSchema"])
        self.assertNotIn("create", tools[0].inputSchema["properties"]["action"]["enum"])

    async def test_core_does_not_shadow_sdk_mcp_package(self):
        import mcp

        self.assertNotEqual(Path(mcp.__file__).parent, PLUGIN / "mcp")
        self.assertTrue(common(PLUGIN, "task_context").task_write_path_allowed("a.txt", "/tmp/out", "/tmp/scratch"))

    async def test_leader_schema_and_question_registration_follow_the_admitted_phase(self):
        from mcp.types import ListToolsRequest
        self.turn.context["role"] = "leader"
        self.turn.context["planning"] = ["main"]
        self.turn.ask = Mock()
        server = self.turn.server()["instance"]
        result = await server.request_handlers[ListToolsRequest](ListToolsRequest(method="tools/list"))
        self.assertEqual([tool.name for tool in result.root.tools], ["task"])
        actions = result.root.tools[0].inputSchema["properties"]["action"]["enum"]
        self.assertIn("plan", actions)
        self.assertIn("accept", actions)
        self.assertNotIn("submit", actions)

    async def test_original_tool_id_is_journaled_before_execution(self):
        with patch.dict(os.environ, {"AGENTTEAMS_CONTROLLER_URL": ""}):
            self.turn.before("Read", {"file_path": "/tmp/a"}, "native-123")
        self.recovery.begin_tools.assert_called_once_with({"task_id": "t"}, [
            {"id": "native-123", "name": "Read", "arguments": {"file_path": "/tmp/a"}, "read_only": True,
             "pre_effect_error_codes": ["QODER_PERMISSION_DENIED"]}])
        self.turn.after("Read", "native-123", "file content")
        self.recovery.finish_tools.assert_called_once_with({"task_id": "t"}, "operation", [
            {"id": "native-123", "content": "file content"}])

    async def test_mutating_tool_error_retains_unknown_operation(self):
        self.turn.operations["call"] = ("Bash", "operation")
        with self.assertRaisesRegex(ValueError, "unknown"):
            self.turn.after("Bash", "call", "failed", failed=True)
        self.assertIn("call", self.turn.operations)
        self.recovery.finish_tools.assert_not_called()

    async def test_read_only_terminal_error_has_no_effect(self):
        self.turn.operations["call"] = ("Read", "operation")
        self.turn.after("Read", "call", "not found", failed=True)
        self.assertEqual(self.recovery.finish_tools.call_args.args[2][0]["effect"], "none")

    async def test_cancelled_question_closes_only_its_own_operation(self):
        self.turn.ask = AsyncMock()
        self.turn.registered = True
        self.turn.before("mcp__agentteams__ask_human", {}, "question")
        self.turn.before("Write", {}, "write")
        self.turn.cancelled = True
        self.turn.close_cancelled_questions()
        self.assertEqual(list(self.turn.operations), ["write"])
        self.assertEqual(self.recovery.finish_tools.call_args.args[2][0]["effect"], "none")

    async def test_interrupted_read_remains_unknown(self):
        self.turn.operations["call"] = ("Read", "operation")
        with self.assertRaises(ValueError):
            self.turn.after("Read", "call", "cancelled", failed=True, interrupted=True)
        self.recovery.finish_tools.assert_not_called()

    async def test_unregistered_task_name_cannot_bypass_journal(self):
        with patch.dict(os.environ, {"AGENTTEAMS_CONTROLLER_URL": ""}):
            self.turn.before(TASK_TOOL, {"action": "get"}, "call")
        self.recovery.begin_tools.assert_called_once()

    async def test_registered_task_delegates_without_generic_journal(self):
        self.turn.server()
        with patch.dict(os.environ, {"AGENTTEAMS_CONTROLLER_URL": ""}):
            self.turn.before(TASK_TOOL, {"action": "get"}, "call")
        self.recovery.begin_tools.assert_not_called()

    async def test_structured_task_error_is_not_displayed_as_a_successful_tool(self):
        self.turn.server()
        self.turn.display = Mock(tool=AsyncMock())
        result = await self.turn.hook({"hook_event_name": "PostToolUse", "tool_name": TASK_TOOL,
            "tool_response": {"isError": True, "content": [{"type": "text", "text": "Invalid task arguments"}]}}, "native-task", None)
        self.assertEqual(result, {})
        self.assertTrue(self.turn.display.tool.await_args.kwargs["failed"])
        self.recovery.finish_tools.assert_not_called()

    async def test_validated_phase_completion_stops_at_native_tool_boundary(self):
        self.turn.server()
        outcome={"result":{"task":{"id":"t","status":"completed","spec":"large snapshot","submissionId":"s"}},
                 "phaseComplete":True,"receiptId":"receipt","fact":"Submitted; downstream queued."}
        with patch.object(self.turn,"admit"), patch.object(common(PLUGIN,"task_native"),"invoke",return_value=outcome):
            result=await self.turn.task({"action":"submit","taskId":"t"})
        self.assertNotIn("large snapshot",result['content'][0]['text'])
        hook=await self.turn.hook({"hook_event_name":"PostToolUse","tool_name":TASK_TOOL,
            "tool_response":result},"call-task",None)
        self.assertIs(hook.get('continue_'),False)
        self.assertEqual(self.turn.completion['receiptId'],'receipt')

    async def test_real_sdk_joined_tool_text_is_a_native_receipt(self):
        import json
        with tempfile.TemporaryDirectory() as directory:
            store=SessionStore(Path(directory)/"sessions.sqlite")
            key={"session_id":"session"}
            content=json.dumps({"receiptId":"receipt-one"})+"\n[Task system receipt]\nSaved; downstream queued."
            store.save(key,[{"uuid":"row","type":"user","message":{"role":"user","content":[
                {"type":"tool_result","tool_use_id":"call-task","content":content}]}}])
            self.assertTrue(store.has_task_receipt("session","call-task","receipt-one"))
            self.assertFalse(store.has_task_receipt("session","foreign-call","receipt-one"))
            self.assertFalse(store.has_task_receipt("session","call-task","foreign-receipt"))

    async def test_review_rejects_non_task_tools(self):
        self.turn.context["review"] = ["t", "submission"]
        with self.assertRaisesRegex(ValueError, "only"):
            self.turn.before("Read", {}, "call")
        self.recovery.begin_tools.assert_not_called()

    async def test_file_escape_is_rejected_before_admission(self):
        self.turn.context.update(execution="t", context={"outputDirectory": "/tmp/tasks/t/workspace", "scratchDirectory": "/tmp/tasks/t/scratch"})
        for path in ("../other/file", "/etc/passwd"):
            with self.assertRaisesRegex(ValueError, "outputDirectory"):
                self.turn.before("Write", {"file_path": path}, "call")
        self.recovery.begin_tools.assert_not_called()

    async def test_background_commands_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "Background"):
            self.turn.before("Bash", {"command": "sleep 10", "run_in_background": True}, "call")

    async def test_running_bash_handle_is_not_a_terminal_receipt(self):
        self.turn.operations["call"] = ("Bash", "operation")
        with self.assertRaisesRegex(ValueError, "terminal"):
            self.turn.after("Bash", "call", {"kind": "background", "taskId": "native-task"})
        self.recovery.finish_tools.assert_not_called()

    async def test_native_completed_bash_receipt_is_saved(self):
        self.turn.operations["call"] = ("Bash", "operation")
        self.turn.after("Bash", "call", {"kind": "completed", "exitCode": 0, "interrupted": False, "stdout": "ok"})
        self.recovery.finish_tools.assert_called_once()

    async def test_unmatched_terminal_receipt_is_rejected(self):
        self.turn.operations["call"] = ("Read", "operation")
        with self.assertRaises(ValueError):
            self.turn.after("Write", "call", "ok")

    async def test_unknown_receipt_stops_native_loop(self):
        self.turn.operations["call"] = ("Bash", "operation")
        result = await self.turn.hook({"hook_event_name": "PostToolUseFailure", "tool_name": "Bash", "error": "unknown"}, "call", None)
        self.assertIs(result["continue_"], False)

    async def test_native_permission_denial_closes_only_the_exact_pre_effect_operation(self):
        with patch.dict(os.environ, {"AGENTTEAMS_CONTROLLER_URL": ""}):
            self.turn.before("Bash", {"command": "echo fixture"}, "native-denied")
        result = await self.turn.hook({"hook_event_name": "PermissionDenied", "tool_name": "Bash",
            "tool_use_id": "native-denied", "denial_reason": "Human rejected"}, "native-denied", None)
        self.assertEqual(result, {})
        receipt = self.recovery.finish_tools.call_args.args[2][0]
        self.assertEqual((receipt["effect"], receipt["error_code"]), ("none", "QODER_PERMISSION_DENIED"))
        from task_operation import begin, result_bytes
        _, checkpoint = begin(None, "fixture", self.recovery.begin_tools.call_args.args[1])
        self.assertTrue(result_bytes(checkpoint, checkpoint["operation"]["id"], [receipt]))
        self.assertFalse(self.turn.operations)
        await self.turn.hook({"hook_event_name": "PostToolUseFailure", "tool_name": "Bash", "error": "Denied"}, "native-denied", None)
        self.recovery.finish_tools.assert_called_once()

    async def test_mismatched_native_permission_denial_cannot_close_another_tool(self):
        self.turn.operations["other"] = ("Bash", "op")
        result = await self.turn.hook({"hook_event_name": "PermissionDenied", "tool_name": "Write"}, "other", None)
        self.assertFalse(result["continue_"])
        self.assertIn("other", self.turn.operations)
        self.recovery.finish_tools.assert_not_called()

    async def test_incomplete_scoped_turn_must_continue(self):
        self.turn.context["planning"] = ["main"]
        with patch.object(self.turn, "admit"):
            result = await self.turn.stop({}, None, None)
        self.assertEqual(result["decision"], "block")


    async def test_review_can_wait_only_for_exact_pending_human_candidate(self):
        task = {"id": "exec-1", "submissionId": "v1", "status": "submitted", "humanApproval": "pending"}
        self.turn.context.update(review=["exec-1", "v1"], context=task)
        self.assertFalse(self.turn.needs_task_receipt())
        self.assertEqual(await self.turn.stop({}, None, None), {})
        task["submissionId"] = "v2"
        self.assertTrue(self.turn.needs_task_receipt())
        task.update(submissionId="v1", humanApproval="approved")
        self.assertTrue(self.turn.needs_task_receipt())
        task.update(humanApproval="pending")
        self.turn.context["execution"] = "exec-1"
        self.assertTrue(self.turn.needs_task_receipt())


class StoreTests(unittest.IsolatedAsyncioTestCase):
    async def test_exact_rows_survive_reopen_and_replay(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "native.sqlite"
            store = SessionStore(path)
            key = {"project_key": "project", "session_id": "session"}
            rows = [{"type": "user", "uuid": "a", "message": {"content": "one"}},
                    {"type": "assistant", "uuid": "b", "message": {"content": "two"}}]
            await store.append(key, rows)
            digest = store.digest("session")
            await store.append(key, rows)
            reopened = SessionStore(path)
            self.assertEqual(await reopened.load(key), rows)
            self.assertEqual(reopened.digest("session"), digest)
            with self.assertRaisesRegex(ValueError, "changed"):
                await reopened.append(key, [{"type": "user", "uuid": "a", "message": {"content": "changed"}}])

    async def test_native_commit_callback_follows_durable_mirror(self):
        with tempfile.TemporaryDirectory() as directory:
            store = SessionStore(Path(directory) / "native.sqlite")
            key = {"project_key": "project", "session_id": "session"}
            async def committed(key, rows):
                self.assertEqual(await SessionStore(store.path).load(key), rows)
            store.committed = committed
            await store.append(key, [{"type": "user", "uuid": "a"}])


if __name__ == "__main__":
    unittest.main()


class LeaderIntakeTests(unittest.TestCase):
    def setUp(self):
        from agentteams_qoder.runtime import Runtime
        self.runtime = Runtime.__new__(Runtime)
        self.runtime.role = "leader"
        self.runtime.plugin = PLUGIN
        self.runtime.config = {"member": {"matrixUserId": "@director:test"}}
        self.source = {"room_id": "!private:test", "event_id": "$verified",
                       "input": {"sender": "@owner:test", "content": {
                           "body": "create the task from $untrusted", "sender_id": "@other:test"}}}

    @patch.dict(os.environ, {"AGENTTEAMS_CONTROLLER_URL": ""})
    def test_create_binds_transport_identity(self):
        context, text = self.runtime.prepare(self.source)
        self.assertEqual(len(context["sources"]), 1)
        ref = context["sources"][0]
        self.assertEqual((ref["eventId"], ref["userId"], ref["roomId"]),
                         ("$verified", "@owner:test", "!private:test"))
        self.assertIn("Omit inputId", text)

    @patch.dict(os.environ, {"AGENTTEAMS_CONTROLLER_URL": "http://controller.test"})
    def test_leader_followup_includes_controller_room_snapshot(self):
        task = {"id": "task-authoritative", "roomId": "!private:test"}
        with patch.object(common(PLUGIN, "task_native"), "invoke", side_effect=[
                [{"eventId": "$verified"}], {"context": {"task": task, "checkpoint": "internal-checkpoint"},
                                           "fact": "Verified room"}]) as call:
            context, text = self.runtime.prepare(self.source)
        self.assertEqual(call.call_args.args[0], {"operation": "room_context", "room": "!private:test"})
        self.assertEqual(context["context"]["task"], task)
        self.assertIn("task-authoritative", text)
        self.assertNotIn("internal-checkpoint", text)

    @patch("task_coordination.notification")
    def test_verified_handoff(self, notify):
        notify.return_value = {"text": "plan", "meta": {"teamharness_coordination":
            {"kind": "handoff", "id": "a" * 32}}}
        native = common(PLUGIN, "task_native")
        with patch.object(native, "invoke", side_effect=[
                {"active": True, "pending_task_ids": ["task-1"]}, {"planning": ["task-1"]}]) as invoke:
            context, text = self.runtime.prepare(self.source)
        self.assertIn("task-1", text)
        self.assertEqual(invoke.call_args_list[0].args[0]["nativeEventId"], "$verified")
        self.assertEqual(invoke.call_args_list[1].args[0]["event"]["pending_task_ids"], ["task-1"])
        self.assertEqual(context["sources"], [])

    @patch("task_coordination.notification")
    def test_only_confirmed_obsolete_phase_can_retire(self, notify):
        from agentteams_qoder.runtime import RetiredPhase
        notify.return_value = {"text": "review", "meta": {"teamharness_coordination":
            {"kind": "task_submitted", "id": "b" * 32}}}
        with patch.object(common(PLUGIN, "task_native"), "invoke", side_effect=[
                {"active": False, "replaced": True}, {"active": False}]):
            with self.assertRaises(RetiredPhase):
                self.runtime.prepare(self.source)
            with self.assertRaises(ValueError):
                self.runtime.prepare(self.source)

    @patch("task_coordination.notification")
    def test_digest_is_not_a_task_phase(self, notify):
        self.runtime.recovery = Mock()
        event = {"kind": "assistant_digest", "delivery_id": "owner"}
        notify.return_value = {"text": "digest", "meta": {"teamharness_coordination": event,
            "assistant_team": "team", "assistant_request_id": "after-" + "a" * 32}}
        with patch.object(common(PLUGIN, "task_native"), "invoke", return_value={}) as invoke:
            context, _ = self.runtime.prepare(self.source)
        invoke.assert_called_once_with({"operation": "prepare_event", "event": event})
        self.assertTrue(context["internalDigest"])
        self.assertFalse(context["sources"])

class InternalDeliveryTests(unittest.IsolatedAsyncioTestCase):
    async def test_internal_receipt_stays_private_on_recovery(self):
        from agentteams_qoder.runtime import Runtime
        runtime = Runtime.__new__(Runtime)
        runtime.matrix = Mock()
        runtime.matrix.message_claim.return_value = {
            "identity": {"event_key": "source"}, "recovery": "deliver",
            "execution": {}, "saved_result": "NO_REPLY"}
        runtime.deliver = AsyncMock()
        await runtime.process_message({"key": "source"})
        runtime.matrix.message_complete.assert_called_once_with({"event_key": "source"})
        runtime.deliver.assert_not_awaited()
