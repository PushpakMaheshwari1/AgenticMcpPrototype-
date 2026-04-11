"""
Microsoft Teams Mock MCP Server
================================
Uses mcp.server.Server + SseServerTransport (works with MCP SDK 1.x).

Endpoints:
  GET  /sse        – MCP SSE stream
  POST /messages/  – MCP message channel
  GET  /health     – Docker healthcheck

Tools:
  teams_list_channels  (READ)  - List Teams channels in the organization
  teams_get_messages   (READ)  - Get recent messages from a channel
  teams_post_message   (WRITE) - Post a message to a Teams channel
"""

import json
import logging

import uvicorn
from mcp.server import Server
from mcp.server.sse import SseServerTransport
from mcp.types import TextContent, Tool
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Mount, Route

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("teams-mock")

# ── Fake Teams data ───────────────────────────────────────────────────────────
CHANNELS: dict[str, dict] = {
    "ch_general": {
        "id": "ch_general",
        "name": "General",
        "team": "Engineering",
        "description": "General engineering discussions",
        "members": 24,
        "type": "public",
    },
    "ch_incidents": {
        "id": "ch_incidents",
        "name": "Incidents",
        "team": "Engineering",
        "description": "Production incident coordination",
        "members": 12,
        "type": "public",
    },
    "ch_deployments": {
        "id": "ch_deployments",
        "name": "Deployments",
        "team": "Engineering",
        "description": "Deploy notifications and status updates",
        "members": 18,
        "type": "public",
    },
    "ch_leadership": {
        "id": "ch_leadership",
        "name": "Leadership",
        "team": "Executive",
        "description": "Executive leadership sync",
        "members": 6,
        "type": "private",
    },
}

MESSAGES: dict[str, list[dict]] = {
    "ch_general": [
        {
            "id": "msg_001",
            "author": "alice@company.com",
            "text": "Good morning team! Reminder: Q1 planning session is at 3pm today.",
            "timestamp": "2024-01-17T08:01:00Z",
            "reactions": [{"emoji": "👍", "count": 5}],
        },
        {
            "id": "msg_002",
            "author": "bob@company.com",
            "text": "BUG-12 fix is merged. Deploying to staging now.",
            "timestamp": "2024-01-17T09:45:00Z",
            "reactions": [{"emoji": "🚀", "count": 8}],
        },
    ],
    "ch_incidents": [
        {
            "id": "msg_003",
            "author": "diana@company.com",
            "text": "P1 INCIDENT: DB connection pool exhausted. Investigating now.",
            "timestamp": "2024-01-15T09:02:00Z",
            "reactions": [],
        },
        {
            "id": "msg_004",
            "author": "charlie@company.com",
            "text": "Mitigation applied — pool size increased to 200. Monitoring.",
            "timestamp": "2024-01-15T09:44:00Z",
            "reactions": [{"emoji": "✅", "count": 3}],
        },
    ],
    "ch_deployments": [
        {
            "id": "msg_005",
            "author": "deploy-bot@company.com",
            "text": "✅ backend v2.4.1 deployed to production successfully.",
            "timestamp": "2024-01-16T14:00:00Z",
            "reactions": [{"emoji": "🎉", "count": 10}],
        },
    ],
    "ch_leadership": [],
}

# ── MCP Server ────────────────────────────────────────────────────────────────
server = Server("teams-mock")


@server.list_tools()
async def list_tools() -> list[Tool]:
    return [
        Tool(
            name="teams_list_channels",
            description=(
                "List all Microsoft Teams channels in the organization. "
                "Returns channel IDs, names, teams, and member counts."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "team": {
                        "type": "string",
                        "description": "Optional: filter by team name (e.g. 'Engineering')",
                    }
                },
            },
        ),
        Tool(
            name="teams_get_messages",
            description=(
                "Get recent messages from a Microsoft Teams channel. "
                "Returns the last N messages with author, text, and timestamp."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "channel_id": {
                        "type": "string",
                        "description": "The channel ID to fetch messages from (e.g. ch_incidents)",
                    },
                    "limit": {
                        "type": "integer",
                        "description": "Maximum number of messages to return (default: 10)",
                    },
                },
                "required": ["channel_id"],
            },
        ),
        Tool(
            name="teams_post_message",
            description=(
                "Post a message to a Microsoft Teams channel. "
                "Returns confirmation with message ID."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "channel_id": {
                        "type": "string",
                        "description": "The channel ID to post to (e.g. ch_general)",
                    },
                    "message": {
                        "type": "string",
                        "description": "The message text to post",
                    },
                },
                "required": ["channel_id", "message"],
            },
        ),
    ]


@server.call_tool()
async def call_tool(name: str, arguments: dict) -> list[TextContent]:
    if name == "teams_list_channels":
        team_filter = arguments.get("team", "").strip()
        channels = list(CHANNELS.values())
        if team_filter:
            channels = [c for c in channels if c["team"].lower() == team_filter.lower()]
        log.info(f"[teams_list_channels] Returning {len(channels)} channels")
        return [TextContent(type="text", text=json.dumps(channels, indent=2))]

    if name == "teams_get_messages":
        channel_id = arguments.get("channel_id", "").strip()
        limit = int(arguments.get("limit", 10))
        log.info(f"[teams_get_messages] channel={channel_id} limit={limit}")
        if channel_id not in CHANNELS:
            return [TextContent(type="text", text=json.dumps({
                "error": f"Channel '{channel_id}' not found.",
                "available_channels": list(CHANNELS.keys()),
            }))]
        msgs = MESSAGES.get(channel_id, [])[-limit:]
        return [TextContent(type="text", text=json.dumps({
            "channel": CHANNELS[channel_id]["name"],
            "messages": msgs,
            "count": len(msgs),
        }, indent=2))]

    if name == "teams_post_message":
        import uuid as _uuid
        channel_id = arguments.get("channel_id", "").strip()
        message = arguments.get("message", "").strip()
        log.info(f"[teams_post_message] channel={channel_id}")
        if channel_id not in CHANNELS:
            return [TextContent(type="text", text=json.dumps({
                "error": f"Channel '{channel_id}' not found.",
                "available_channels": list(CHANNELS.keys()),
            }))]
        msg_id = f"msg_{_uuid.uuid4().hex[:6]}"
        new_msg = {
            "id": msg_id,
            "author": "orchestrator-bot@company.com",
            "text": message,
            "timestamp": "2024-01-18T00:00:00Z",
            "reactions": [],
        }
        MESSAGES.setdefault(channel_id, []).append(new_msg)
        return [TextContent(type="text", text=json.dumps({
            "ok": True,
            "message_id": msg_id,
            "channel": CHANNELS[channel_id]["name"],
            "message": message,
            "posted_at": "2024-01-18T00:00:00Z",
        }, indent=2))]

    return [TextContent(type="text", text=json.dumps({"error": f"Unknown tool: {name}"}))]


# ── SSE transport + Starlette app ─────────────────────────────────────────────
sse_transport = SseServerTransport("/messages/")


async def handle_sse(request: Request):
    async with sse_transport.connect_sse(
        request.scope, request.receive, request._send
    ) as (read_stream, write_stream):
        await server.run(
            read_stream, write_stream, server.create_initialization_options()
        )


async def health(request: Request) -> JSONResponse:
    return JSONResponse({
        "status": "ok",
        "service": "teams-mock",
        "channels": list(CHANNELS.keys()),
    })


app = Starlette(
    routes=[
        Route("/health", endpoint=health),
        Route("/sse", endpoint=handle_sse),
        Mount("/messages/", app=sse_transport.handle_post_message),
    ]
)

if __name__ == "__main__":
    log.info("Starting Teams Mock MCP server on port 8086")
    uvicorn.run(app, host="0.0.0.0", port=8086, log_level="info")
