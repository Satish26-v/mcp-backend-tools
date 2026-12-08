import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from mcp_server.fleet import Fleet
from mcp_server.server import MCPServer


class TestHandle(unittest.TestCase):
    """In-process protocol tests (fast)."""

    def setUp(self):
        self.server = MCPServer(Fleet.sample(25, seed=3))

    def test_initialize(self):
        resp = self.server.handle(
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}
        )
        self.assertEqual(resp["result"]["serverInfo"]["name"], "device-platform-tools")
        self.assertIn("tools", resp["result"]["capabilities"])

    def test_notification_gets_no_response(self):
        self.assertIsNone(
            self.server.handle({"jsonrpc": "2.0", "method": "notifications/initialized"})
        )

    def test_tools_list(self):
        resp = self.server.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        names = {t["name"] for t in resp["result"]["tools"]}
        self.assertEqual(
            names,
            {"fleet_status", "device_health", "telemetry_trends", "degradation_alerts", "service_health"},
        )

    def test_tool_call_round_trip(self):
        resp = self.server.handle(
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": "device_health", "arguments": {"device_id": "DEV-00001"}},
            }
        )
        self.assertFalse(resp["result"]["isError"])
        payload = json.loads(resp["result"]["content"][0]["text"])
        self.assertEqual(payload["device_id"], "DEV-00001")

    def test_unknown_device_is_a_tool_error_not_a_crash(self):
        resp = self.server.handle(
            {
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {"name": "device_health", "arguments": {"device_id": "NOPE"}},
            }
        )
        self.assertTrue(resp["result"]["isError"])

    def test_unknown_method(self):
        resp = self.server.handle({"jsonrpc": "2.0", "id": 5, "method": "bogus/method"})
        self.assertEqual(resp["error"]["code"], -32601)


class TestStdioEndToEnd(unittest.TestCase):
    """Spawn the real server process and speak JSON-RPC over stdio."""

    def test_handshake_and_call_over_stdio(self):
        proc = subprocess.Popen(
            [sys.executable, "-m", "mcp_server.server"],
            cwd=ROOT,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        )
        try:
            def send(msg):
                proc.stdin.write(json.dumps(msg) + "\n")
                proc.stdin.flush()

            send({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
            resp = json.loads(proc.stdout.readline())
            self.assertEqual(resp["id"], 1)
            self.assertEqual(resp["result"]["serverInfo"]["name"], "device-platform-tools")

            send({"jsonrpc": "2.0", "method": "notifications/initialized"})
            send(
                {
                    "jsonrpc": "2.0",
                    "id": 2,
                    "method": "tools/call",
                    "params": {"name": "fleet_status", "arguments": {}},
                }
            )
            resp = json.loads(proc.stdout.readline())
            payload = json.loads(resp["result"]["content"][0]["text"])
            self.assertEqual(payload["total_devices"], 500)
        finally:
            proc.stdin.close()
            proc.wait(timeout=10)


if __name__ == "__main__":
    unittest.main()
