"""mcp_server — an MCP server exposing device-platform backend services
to LLM agents: fleet status, per-device health, telemetry trends,
degradation alerts, and service health.

The data layer here is deterministic mock data at sample scale; the
tool surface and protocol are the production design.
"""

__all__ = ["fleet", "server"]
__version__ = "1.0.0"
