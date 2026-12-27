import importlib.util
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from agentteams_qoder.native import NativeTurn

spec = importlib.util.spec_from_file_location("account", Path(__file__).resolve().parents[1] / "account.py")
account = importlib.util.module_from_spec(spec)
spec.loader.exec_module(account)


class SubscriptionTests(unittest.TestCase):
    def test_device_link(self):
        raw = b"https://qoder.com/device/selectAccounts?challenge=x&challenge_method=S256&nonce=n&machine_id=m&client_id=c"
        self.assertIsNone(account.login_url(raw))
        self.assertEqual(account.login_url(b"login: " + raw + b"\r\n"), raw.decode())
        self.assertIsNone(account.login_url(raw.replace(b"qoder.com", b"qoder.com.invalid") + b"\n"))
        for extra in [b"&nonce=y", b"#bad", b"&redirect_uri=bad"]:
            with self.assertRaises(ValueError):
                account.login_url(raw + extra + b"\n")

    def test_cancel_and_expiry_are_scoped_to_pending_attempt(self):
        session = account.Account()
        session.pending = Mock()
        session.ticket = "0" * 32
        with patch.object(session, "reset") as reset:
            session.handle("cancel", "1" * 32)
            reset.assert_not_called()
            self.assertEqual(session.handle("status", session.ticket), {"reason": "pending"})
            session.handle("cancel", session.ticket)
            reset.assert_called_once()
            session.tick()
            self.assertEqual(reset.call_count, 2)

    def test_account_tool_policy(self):
        with tempfile.TemporaryDirectory() as root, patch.dict(os.environ, {
            "AGENTTEAMS_QODER_SUBSCRIPTION": "1", "TEAMHARNESS_WORKSPACE": root,
        }):
            native = NativeTurn(root, {}, recovery=None, matrix=None, kind="message", identity="test")
            link = Path(root) / "link"
            link.symlink_to("/var/lib/qoder-subscription")
            for tool, args in [("Bash", {}), ("Read", {"file_path": str(link / "profile")}),
                               ("Write", {"file_path": root + "/../secret"})]:
                with self.assertRaises(ValueError):
                    native.before(tool, args, "test")


class AccountRoutingTests(unittest.IsolatedAsyncioTestCase):
    async def test_organization_default_and_gateway_are_independent(self):
        from unittest.mock import AsyncMock
        from agentteams_qoder.runtime import model_enabled
        from agentteams_qoder.config import gateway_options
        client = AsyncMock()
        client.get_available_models.return_value = [{"value": "mode-team", "isEnabled": True}]
        client.get_context_usage.return_value = {"model": "mode-team"}
        with patch.dict(os.environ, {"AGENTTEAMS_QODER_SUBSCRIPTION": "1"}):
            options = gateway_options({})
            self.assertIsNone(options["model"])
            self.assertEqual(options["settings"], {})
            self.assertTrue(await model_enabled(client, None))
        self.assertFalse(await model_enabled(client, "agentteams-gateway/example"))
        client.get_context_usage.return_value = {"model": "other"}
        self.assertFalse(await model_enabled(client, None))


class AccountLifecycleTests(unittest.TestCase):
    def test_logout_removes_only_the_current_worker_profile(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            profile = root / "profile"
            profile.mkdir()
            other = root / "other-worker"
            other.write_text("retained")
            (profile / "other").symlink_to(other)
            (profile / ".qoder").mkdir()
            (profile / ".qoder/session").write_text("test")
            mark = root / "authorized"
            mark.touch()
            session = account.Account()
            member = session.member = Mock()
            with patch.object(account, "HOME", profile), patch.object(account, "MARK", mark), \
                    patch.object(account.os, "chown"), patch.object(account, "stop_member") as stop:
                self.assertFalse(session.handle("logout", "a" * 32)["authenticated"])
                stop.assert_called_once_with(member)
                self.assertIsNone(session.member)
                self.assertFalse(mark.exists())
                self.assertFalse(list(profile.iterdir()))
                self.assertEqual(other.read_text(), "retained")
                self.assertFalse(session.handle("status", "a" * 32)["authenticated"])
