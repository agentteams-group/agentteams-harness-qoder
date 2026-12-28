import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import yaml

from agentteams_qoder.config import authentication, instructions, load
from agentteams_qoder.transport import allowed


def record():
    return {"apiVersion": "agentteams.io/v1beta1", "kind": "MemberRuntimeConfig",
            "member": {"runtime": "qoder", "runtimeName": "worker", "role": "worker", "matrixUserId": "@worker:test", "personalRoomId": "!dm:test"},
            "storage": {"memberPrefix": "agents/worker"},
            "matrix": {"transport": {"homeserver": "http://matrix", "encryption": False,
                "dm": {"policy": "allowlist", "allowFrom": ["@human:test"]}, "groupPolicy": "allowlist", "groupAllowFrom": ["@leader:test"]}},
            "desired": {"model": {"model": "test-model", "gatewayUrl": "http://gateway"}}}


class ConfigTests(unittest.TestCase):
    def test_standalone_reporting_time_uses_current_sender_without_team_files(self):
        runtime = record()
        runtime.pop("team", None)
        runtime["member"]["role"] = "standalone"
        with tempfile.TemporaryDirectory() as root:
            (Path(root) / "plugin.yaml").write_text("skills: {}")
            prompt = instructions(runtime, "worker", root, root)
        self.assertIn("verified timezone", prompt)
        self.assertIn("UTC", prompt)
        self.assertNotIn("agt time", prompt)
        self.assertIn("trusted Matrix", prompt)
        self.assertIn("do not invent a Team", prompt)

    def test_leader_private_room_uses_direct_policy(self):
        config = record()
        config["team"] = {"leaderDmRoomId": "!leader"}
        event = {"sender": "@human:test", "content": {"msgtype": "m.text", "body": "hello"}}
        self.assertFalse(allowed(config, "!leader", event))
        config["member"]["role"] = "team_leader"
        self.assertTrue(allowed(config, "!leader", event))
        self.assertFalse(allowed(config, "!leader", dict(event, sender="@leader:test")))
        config["desired"]["channelPolicy"] = {"dmDenyExtra": ["@human:test"]}
        self.assertFalse(allowed(config, "!leader", event, control=True))

    def test_subscription_never_uses_projected_gateway_credentials(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {
                "AGENTTEAMS_WORKER_NAME": "worker", "AGENTTEAMS_WORKER_GATEWAY_KEY": "fixture-gateway",
                "AGENTTEAMS_MCP_CONSUMER": "fixture-mcp", "AGENTTEAMS_WORKER_MATRIX_TOKEN": "fixture-matrix",
                "AGENTTEAMS_QODER_SUBSCRIPTION": "1"}):
            path = Path(directory) / "runtime.yaml"
            source = record()
            source["member"]["role"] = "team_leader"
            path.write_text(yaml.safe_dump(source))
            _, role, matrix, model = load(path)
            self.assertEqual(role, "leader")
            self.assertEqual(matrix["accessToken"], "fixture-matrix")
            self.assertEqual(model, {"model": "auto", "api_key": "fixture-mcp"})
            os.environ["AGENTTEAMS_QODER_SUBSCRIPTION"] = "0"
            with self.assertRaisesRegex(ValueError, "qoder-subscription"):
                load(path)

    def test_gateway_credentials_cannot_replace_worker_login(self):
        with patch.dict(os.environ, {"QODER_SERVICE_ACCOUNT_KEY": "fixture",
                                      "QODER_PERSONAL_ACCESS_TOKEN": "fixture"}, clear=True):
            with self.assertRaisesRegex(ValueError, "qoder-subscription"):
                authentication()

    def test_direct_sender_policy_and_self_echo(self):
        config = record()
        event = {"sender": "@human:test", "content": {"msgtype": "m.text", "body": "hello"}}
        self.assertTrue(allowed(config, "!dm:test", event))
        self.assertFalse(allowed(config, "!dm:test", {**event, "sender": "@attacker:test"}))
        self.assertFalse(allowed(config, "!dm:test", {**event, "sender": "@worker:test"}))

    def test_operator_control_does_not_bypass_explicit_channel_denial(self):
        config = record()
        config["team"] = {"teamRoomId": "!team:test", "admin": {"matrixUserId": "@human:test"}}
        event = {"sender": "@human:test", "content": {"msgtype": "m.text", "body": "批准"}}
        self.assertTrue(allowed(config, "!team:test", event, control=True))
        self.assertFalse(allowed(config, "!team:test", event))
        config["desired"]["channelPolicy"] = {"groupDenyExtra": ["@human:test"]}
        self.assertFalse(allowed(config, "!team:test", event, control=True))

    def test_task_room_ignores_progress_and_unaddressed_peer_messages(self):
        config=record()
        event={"sender":"@leader:test","content":{"msgtype":"m.text","body":"working"}}
        self.assertFalse(allowed(config,"!task:test",event))
        event["content"]["m.mentions"]={"user_ids":["@worker:test"]}
        self.assertTrue(allowed(config,"!task:test",event))
        event["content"]["org.agentteams.progress_only"]=True
        self.assertFalse(allowed(config,"!task:test",event))
        event["content"].pop("org.agentteams.progress_only")
        event["content"]["org.agentteams.run"]={"blocks":[]}
        self.assertFalse(allowed(config,"!task:test",event))

    def test_general_team_room_requires_structured_mention(self):
        config = record()
        config["team"] = {"teamRoomId": "!team:test"}
        event = {"sender": "@leader:test", "content": {"msgtype": "m.text", "body": "hello"}}
        self.assertFalse(allowed(config, "!team:test", event))
        event["content"]["m.mentions"] = {"user_ids": ["@worker:test"]}
        self.assertTrue(allowed(config, "!team:test", event))


if __name__ == "__main__":
    unittest.main()


class WorkspacePromptTests(unittest.TestCase):
    def test_authoritative_revision_replaces_legacy_assets_on_every_turn(self):
        from agentteams_qoder.config import instructions
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "plugin.yaml").write_text("skills: {}")
            for name in ("IDENTITY.md", "SOUL.md", "AGENTS.md"):
                (root / name).write_text("legacy-private")
            config = {"member": {"name": "test"}, "desired": {"promptSource": "workspace-v1",
                      "inlineConfig": {"agents": "legacy-inline"}}}
            with patch("agentteams_qoder.config.workspace_prompt_for_turn",
                       side_effect=["revision one", "revision two", OSError("unavailable")]):
                for version in ("revision one", "revision two"):
                    prompt = instructions(config, "worker", root, root)
                    self.assertEqual(prompt.count(version), 1)
                    self.assertNotIn("legacy-", prompt)
                with self.assertRaises(OSError):
                    instructions(config, "worker", root, root)
            del config["desired"]["promptSource"]
            self.assertIn("legacy-private", instructions(config, "worker", root, root))
