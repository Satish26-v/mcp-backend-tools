"""MCP server: JSON-RPC 2.0 over stdio, per the Model Context Protocol.

Implements the lifecycle an MCP client expects — ``initialize``,
``notifications/initialized``, ``tools/list``, ``tools/call``,
``ping`` — with no third-party dependencies, so the wire behaviour is
fully visible in this file. (The same tool definitions drop into the
official MCP SDK unchanged; the protocol surface is identical.)

Run it:

    python -m mcp_server.server

then speak JSON-RPC, one message per line, on stdin/stdout.
"""

from __future__ import annotations

import json
import sys
from typing import Any

from .fleet import Fleet

PROTOCOL_VERSION = "2024-11-05"
SERVER_INFO = {"name": "device-platform-tools", "version": "1.0.0"}

TOOLS = [
    {
        "name": "fleet_status",
        "description": "Fleet-wide status summary: device counts by status "
        "(online / degraded / offline) and by region.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "device_health",
        "description": "Current health of one device: status, model, region, "
        "firmware, and latest telemetry readings.",
        "inputSchema": {
            "type": "object",
            "properties": {"device_id": {"type": "string"}},
            "required": ["device_id"],
        },
    },
    {
        "name": "telemetry_trends",
        "description": "Recent telemetry series for one device and metric, "
        "with the trend slope per hour. Metrics: signal_dbm, "
        "error_rate_pct, cpu_pct, temp_c.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "device_id": {"type": "string"},
                "metric": {"type": "string"},
                "points": {"type": "integer", "default": 24},
            },
            "required": ["device_id", "metric"],
        },
    },
    {
        "name": "degradation_alerts",
        "description": "Devices whose telemetry is trending toward failure "
        "(falling signal, climbing error rate) — the proactive-remediation "
        "list. Worst trends first.",
        "inputSchema": {
            "type": "object",
            "properties": {"limit": {"type": "integer", "default": 20}},
        },
    },
    {
        "name": "service_health",
        "description": "Health of the platform's backend services. Omit the "
        "service argument to list all services.",
        "inputSchema": {
            "type": "object",
            "properties": {"service": {"type": "string"}},
        },
    },
]


class MCPServer:
    def __init__(self, fleet: Fleet) -> None:
        self.fleet = fleet

    # -- tool dispatch ---------------------------------------------------
    def call_tool(self, name: str, arguments: dict) -> Any:
        fleet = self.fleet
        if name == "fleet_status":
            return fleet.fleet_status()
        if name == "device_health":
            return fleet.device_health(str(arguments["device_id"]))
        if name == "telemetry_trends":
            return fleet.telemetry_trends(
                str(arguments["device_id"]),
                str(arguments["metric"]),
                int(arguments.get("points", 24)),
            )
        if name == "degradation_alerts":
            return {"alerts": fleet.degradation_alerts(int(arguments.get("limit", 20)))}
        if name == "service_health":
            return fleet.service_health(arguments.get("service"))
        raise KeyError(f"unknown tool {name!r}")

    # -- JSON-RPC --------------------------------------------------------
    def handle(self, message: dict) -> dict | None:
        """One JSON-RPC message in, one response out (None for notifications)."""
        method = message.get("method", "")
        msg_id = message.get("id")
        params = message.get("params") or {}

        if method == "initialize":
            return self._result(
                msg_id,
                {
                    "protocolVersion": PROTOCOL_VERSION,
                    "capabilities": {"tools": {}},
                    "serverInfo": SERVER_INFO,
                },
            )
        if method == "notifications/initialized":
            return None  # notification: no response
        if method == "ping":
            return self._result(msg_id, {})
        if method == "tools/list":
            return self._result(msg_id, {"tools": TOOLS})
        if method == "tools/call":
            return self._call(msg_id, params)
        if msg_id is None:
            return None  # unknown notification: ignore
        return self._error(msg_id, -32601, f"method not found: {method}")

    def _call(self, msg_id: Any, params: dict) -> dict:
        name = params.get("name", "")
        arguments = params.get("arguments") or {}
        try:
            result = self.call_tool(name, arguments)
        except (KeyError, ValueError) as exc:
            return self._result(
                msg_id,
                {
                    "content": [{"type": "text", "text": f"error: {exc}"}],
                    "isError": True,
                },
            )
        return self._result(
            msg_id,
            {
                "content": [
                    {"type": "text", "text": json.dumps(result, indent=2)}
                ],
                "isError": False,
            },
        )

    @staticmethod
    def _result(msg_id: Any, result: Any) -> dict:
        return {"jsonrpc": "2.0", "id": msg_id, "result": result}

    @staticmethod
    def _error(msg_id: Any, code: int, message: str) -> dict:
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "error": {"code": code, "message": message},
        }

    def serve(self, stdin=None, stdout=None) -> None:  # pragma: no cover - I/O loop
        stdin = stdin or sys.stdin
        stdout = stdout or sys.stdout
        for line in stdin:
            line = line.strip()
            if not line:
                continue
            try:
                message = json.loads(line)
            except json.JSONDecodeError:
                continue
            response = self.handle(message)
            if response is not None:
                stdout.write(json.dumps(response) + "\n")
                stdout.flush()


def main() -> None:  # pragma: no cover - entry point
    MCPServer(Fleet.sample()).serve()


if __name__ == "__main__":  # pragma: no cover
    main()
