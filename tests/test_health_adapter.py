"""Only the Worker-local CLI and loopback bridge may answer Qoder probes."""
import importlib.util
import os
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

adapter_path = Path(__file__).resolve().parents[1] / "health_adapter.py"
if not adapter_path.is_file():
    adapter_path = Path("/opt/agentteams/health_adapter.py")
spec = importlib.util.spec_from_file_location("health_adapter", adapter_path)
adapter = importlib.util.module_from_spec(spec)
spec.loader.exec_module(adapter)


class AccountHealthTests(unittest.TestCase):
    def test_no_gateway_fallback(self):
        with patch.dict(os.environ, {"QODER_MODEL_ROUTE": "gateway",
                                     "AGENTTEAMS_WORKER_GATEWAY_KEY": "fixture"}, clear=True):
            with self.assertRaises(NotImplementedError):
                adapter.configuration()
            self.assertEqual(adapter.readiness()["status"], "starting")

    def test_signed_out_does_not_infer(self):
        with patch.object(adapter.subprocess, "run", return_value=Mock(stdout=b'{"logged_in":false}')), \
                patch.object(adapter.urllib.request, "build_opener") as opener:
            self.assertEqual(adapter.account_check()["reason"], "authentication")
            opener.assert_not_called()

    def test_only_local_worker_is_probed(self):
        with patch.dict(os.environ, {"AGENTTEAMS_QODER_SUBSCRIPTION": "1"}), \
                patch.object(adapter.subprocess, "run", return_value=Mock(stdout=b'{"logged_in":true}')), \
                patch.object(adapter.urllib.request, "build_opener") as opener:
            self.assertEqual(adapter.configuration(), ("qoder-subscription", "", "auto", "account"))
            response = opener.return_value.open.return_value.__enter__.return_value
            response.read.return_value = b'{"ok":true,"runtime":"qoder","model_ready":true}'
            self.assertEqual(adapter.account_check()["status"], "ok")
            self.assertEqual(adapter.readiness()["status"], "ready")
            response.read.return_value = b'{"ok":false,"model_ready":false}'
            self.assertEqual(adapter.account_check()["status"], "failed")
            self.assertEqual(adapter.readiness()["status"], "starting")
            for call in opener.return_value.open.call_args_list:
                self.assertEqual(call.args[0], "http://127.0.0.1:8088/healthz")
