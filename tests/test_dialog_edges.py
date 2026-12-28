"""Exercise control envelopes against the real waiters without network calls."""
import asyncio
from types import SimpleNamespace
import unittest
from test_interaction import runtime, source


class DialogEdges(unittest.IsolatedAsyncioTestCase):
    async def test_wrong_actor_room_stale_context_duplicate_and_rejection(self):
        from qoder_agent_sdk import PermissionResultDeny
        agent = runtime()
        agent.active["native"].context = {}
        call = asyncio.create_task(agent.permission("Write", {}, SimpleNamespace(tool_use_id="file", signal=None)))
        async with asyncio.timeout(2):
            while not agent.client.send_content.called:
                if call.done():
                    await call
                await asyncio.sleep(0)
        card = agent.client.send_content.call_args.args[1]["org.agentteams.approval"]
        reply = dict(kind="tool_approval", confirmation_id=card["request_id"],
                     context_id=card["context_id"], actor="@human:test", answer="approved")
        def item(**fields):
            return source("answer", **{"com.agentteams.answer": {**reply, **fields}})
        for event in [item(actor="@unrelated:test"), item(context_id="previous"),
                      item(confirmation_id="expired"), item(answer=[]), dict(item(), room_id="!other")]:
            self.assertTrue(await agent.control(event))
            self.assertFalse(agent.pending_requests[card["request_id"]]["future"].done())
        await agent.control(item(answer="rejected"))
        self.assertIsInstance(await asyncio.wait_for(call, 2), PermissionResultDeny)
        self.assertTrue(await agent.control(item()))
        agent.active["native"].permission_denied.assert_called_once()
        self.assertEqual(agent.client.send_content.call_args.args[1]["org.agentteams.approval"]["status"], "rejected")

    async def test_allow_does_not_answer_business_question(self):
        agent = runtime()
        agent.active["native"].context = {}
        agent.config["desired"] = {"approvalMode": "allow"}
        task = asyncio.create_task(agent.ask({"questions": [{"id": "color", "question": "Color?",
                                   "options": [{"id": "b", "label": "Blue"}]}]}))
        async with asyncio.timeout(2):
            while not agent.client.send_content.called:
                if task.done():
                    await task
                await asyncio.sleep(0)
        block = agent.client.send_content.call_args.args[1]["org.agentteams.run"]["blocks"][0]
        self.assertFalse(task.done())
        reply = {"kind": "ask_user", "actor": "@human:test", "confirmation_id": block["confirmation_id"],
                 "responses": [{"id": "color", "selected": ["b", "b"]}]}
        await agent.control(source("bad", **{"com.agentteams.answer": reply}))
        self.assertTrue((await asyncio.wait_for(task, 2))["isError"])
        self.assertFalse(agent.pending_requests)
