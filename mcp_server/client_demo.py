#!/usr/bin/env python3
"""Demo MCP client: spawns the server and exercises every tool.

    python -m mcp_server.client_demo

Shows the real handshake (initialize -> notifications/initialized ->
tools/list) and one call per tool, printing what an LLM agent would
receive.
"""

from __future__ import annotations

import json
import subprocess
import sys


class StdioClient:
    def __init__(self) -> None:
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "mcp_server.server"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        )
        self._next_id = 0

    def request(self, method: str, params: dict | None = None) -> dict:
        self._next_id += 1
        self._send(
            {"jsonrpc": "2.0", "id": self._next_id, "method": method, "params": params or {}}
        )
        return json.loads(self.proc.stdout.readline())

    def notify(self, method: str) -> None:
        self._send({"jsonrpc": "2.0", "method": method})

    def _send(self, message: dict) -> None:
        self.proc.stdin.write(json.dumps(message) + "\n")
        self.proc.stdin.flush()

    def call_tool(self, name: str, arguments: dict) -> str:
        resp = self.request("tools/call", {"name": name, "arguments": arguments})
        return resp["result"]["content"][0]["text"]

    def close(self) -> None:
        self.proc.stdin.close()
        self.proc.wait(timeout=10)


def main() -> None:
    client = StdioClient()
    try:
        init = client.request(
            "initialize",
            {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "demo-client", "version": "1.0.0"},
            },
        )
        print("server:", init["result"]["serverInfo"])
        client.notify("notifications/initialized")

        tools = client.request("tools/list")["result"]["tools"]
        print("tools:", ", ".join(t["name"] for t in tools))

        print("\n--- fleet_status ---")
        print(client.call_tool("fleet_status", {}))

        print("\n--- device_health DEV-00001 ---")
        print(client.call_tool("device_health", {"device_id": "DEV-00001"}))

        print("\n--- telemetry_trends DEV-00001 signal_dbm ---")
        print(
            client.call_tool(
                "telemetry_trends", {"device_id": "DEV-00001", "metric": "signal_dbm"}
            )
        )

        print("\n--- degradation_alerts (limit 3) ---")
        print(client.call_tool("degradation_alerts", {"limit": 3}))

        print("\n--- service_health ---")
        print(client.call_tool("service_health", {}))
    finally:
        client.close()


if __name__ == "__main__":
    main()
