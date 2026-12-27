# MCP Backend Tools — Device Platform

[![tests](https://github.com/Satish26-v/mcp-backend-tools/actions/workflows/tests.yml/badge.svg)](https://github.com/Satish26-v/mcp-backend-tools/actions/workflows/tests.yml)

An [MCP](https://modelcontextprotocol.io) server that exposes backend
services of a device platform to LLM agents: instead of an agent
guessing about the fleet, it calls tools and gets live answers.

Built for a platform managing **50,000+ devices**, where the operational
questions are always the same — *how is the fleet doing, which devices
are about to fail, are the services healthy* — and where the value is
in flagging failures **before** they happen: device health and
telemetry trends feed degradation alerts and proactive remediation, the
work behind a 40% cut in mean time to detection and 99.9% uptime on the
platform.

## Tools

| Tool | What it returns |
|---|---|
| `fleet_status` | Device counts by status (online / degraded / offline) and region |
| `device_health` | One device: status, model, region, firmware, latest telemetry |
| `telemetry_trends` | A device's recent series for a metric, with trend slope per hour |
| `degradation_alerts` | Devices trending toward failure (falling signal, climbing error rate), soonest projected threshold crossing first, each with hours-to-threshold |
| `service_health` | Health of the platform's backend services |

Two design points worth noting:

- **Status is derived, not stored.** A device's status is computed from
  its latest telemetry every time it is read — there is no stale label
  to disagree with reality.
- **Alerts are trends, not thresholds.** A device alerts when the
  *slope* of its signal or error rate says it will cross into failure
  soon, and each alert carries the projected hours until that crossing
  — so the list is ordered by time left to act, comparable across
  metrics, not by raw slope in mixed units. That is the difference between an alert you can act on early
  and an alarm that fires after the outage.

## Protocol

The server speaks MCP's JSON-RPC 2.0 over stdio — `initialize`,
`notifications/initialized`, `tools/list`, `tools/call`, `ping` —
implemented directly on the stdlib so the wire behaviour is fully
visible in `mcp_server/server.py`. The tool definitions are the same
ones the official MCP SDK serves; connecting this server to an MCP
client (Claude Code, Cursor, or any other) is a config entry, e.g.:

```json
{
  "mcpServers": {
    "device-platform-tools": {
      "command": "python",
      "args": ["-m", "mcp_server.server"],
      "cwd": "/path/to/mcp-backend-tools"
    }
  }
}
```

## Run it

No dependencies (Python 3.10+):

```bash
# Demo client: spawns the server, handshakes, calls every tool
python -m mcp_server.client_demo

# Server on stdio (for an MCP client config)
python -m mcp_server.server

# Tests — fleet logic plus in-process and over-stdio protocol tests
python -m pytest tests        # or: python -m unittest discover -s tests
```

## Data

This repo ships deterministic mock data — a seeded sample fleet of 500
devices with 24 hours of telemetry per device, ~4% of them seeded with
a degrading trend for the alert tool to find. In production the same
tool implementations read from the platform's backend services and live
telemetry store; only the data layer changes.

## Layout

```
mcp_server/
  fleet.py        data layer: fleet model, derived status, trend/alert logic
  server.py       MCP protocol (JSON-RPC over stdio) + tool dispatch
  client_demo.py  demo client: handshake + one call per tool
tests/            fleet logic and protocol tests (incl. live stdio)
```
