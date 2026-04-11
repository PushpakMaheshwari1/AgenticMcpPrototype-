"""
Discord Mock MCP Server
========================
Uses mcp.server.Server + SseServerTransport (works with MCP SDK 1.x).

Endpoints:
  GET  /sse        – MCP SSE stream
  POST /messages/  – MCP message channel
  GET  /health     – Docker healthcheck

Tools:
  discord_list_channels  (READ)  - List Discord guild channels
  discord_get_messages   (READ)  - Get recent messages from a channel
  discord_send_message   (WRITE) - Send a message to a Discord channel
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
log = logging.getLogger("discord-mock")

# ── Fake Discord data ─────────────────────────────────────────────────────────
GUILD = {
    "id": "guild_acme",
    "name": "ACME Engineering",
    "member_count": 87,
}

CHANNELS: dict[str, dict] = {
    "dc_general": {
        "id": "dc_general",
        "name": "general",
        "category": "TEXT CHANNELS",
        "topic": "General team chatter",
        "type": "text",
    },
    "dc_bugs": {
        "id": "dc_bugs",
        "name": "bugs",
        "category": "TEXT CHANNELS",
        "topic": "Bug reports and triage",
        "type": "text",
    },
    "dc_deployments": {
        "id": "dc_deployments",
        "name": "deployments",
        "category": "TEXT CHANNELS",
        "topic": "Automated deploy notifications",
        "type": "text",
    },
    "dc_alerts": {
        "id": "dc_alerts",
        "name": "alerts",
        "category": "TEXT CHANNELS",
        "topic": "Production alerts from monitoring",
        "type": "text",
    },
}

MESSAGES: dict[str, list[dict]] = {
    "dc_general": [
        {
            "id": "dcmsg_001",
            "author": "alice#1234",
            "content": "GM everyone! Deploying the DB fix today 🚀",
            "timestamp": "2024-01-17T08:00:00Z",
            "reactions": [{"emoji": "💪", "count": 7}],
        },
        {
            "id": "dcmsg_002",
            "author": "bob#5678",
            "content": "Nice! I'll keep an eye on the metrics after deploy.",
            "timestamp": "2024-01-17T08:03:00Z",
            "reactions": [],
        },
    ],
    "dc_bugs": [
        {
            "id": "dcmsg_003",
            "author": "bot-jira#0000",
            "content": "🐛 **BUG-12** [HIGH] Database timeout issue — Status: Open",
            "timestamp": "2024-01-15T09:00:00Z",
            "reactions": [{"emoji": "🔥", "count": 4}],
        },
        {
            "id": "dcmsg_004",
            "author": "bot-jira#0000",
            "content": "🐛 **BUG-13** [MEDIUM] Login redirect loop on mobile — Status: In Progress",
            "timestamp": "2024-01-16T14:10:00Z",
            "reactions": [],
        },
    ],
    "dc_deployments": [
        {
            "id": "dcmsg_005",
            "author": "deploy-bot#9999",
            "content": "✅ **backend v2.4.1** → production | 0 errors | duration: 3m 12s",
            "timestamp": "2024-01-16T14:00:00Z",
            "reactions": [{"emoji": "✅", "count": 11}],
        },
    ],
    "dc_alerts": [
        {
            "id": "dcmsg_006",
            "author": "alertmanager#0001",
            "content": "🔴 **FIRING** `DBConnectionPoolExhausted` — timeout_rate=12.3% for 5m",
            "timestamp": "2024-01-15T09:00:00Z",
            "reactions": [],
        },
        {
            "id": "dcmsg_007",
            "author": "alertmanager#0001",
            "content": "🟢 **RESOLVED** `DBConnectionPoolExhausted` — timeout_rate=0.2%",
            "timestamp": "2024-01-15T09:50:00Z",
            "reactions": [{"emoji": "😮‍💨", "count": 5}],
        },
    ],
}

# ── MCP Server ────────────────────────────────────────────────────────────────
server = Server("discord-mock")


@server.list_tools()
async def list_tools() -> list[Tool]:
    return [
        Tool(
            name="discord_list_channels",
            description=(
                "List all text channels in the Discord guild. "
                "Returns channel IDs, names, categories, and topics."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "category": {
                        "type": "string",
                        "description": "Optional: filter by category name",
                    }
                },
            },
        ),
        Tool(
            name="discord_get_messages",
            description=(
                "Get recent messages from a Discord channel. "
                "Returns messages with author, content, timestamp, and reactions."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "channel_id": {
                        "type": "string",
                        "description": "The channel ID to fetch messages from (e.g. dc_bugs)",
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
            name="discord_send_message",
            description=(
                "Send a message to a Discord channel. "
                "Returns confirmation with the new message ID."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "channel_id": {
                        "type": "string",
                        "description": "The channel ID to post to (e.g. dc_general)",
                    },
                    "message": {
                        "type": "string",
                        "description": "The message content to send (supports Discord markdown)",
                    },
                },
                "required": ["channel_id", "message"],
            },
        ),
    ]


@server.call_tool()
async def call_tool(name: str, arguments: dict) -> list[TextContent]:
    if name == "discord_list_channels":
        category_filter = arguments.get("category", "").strip()
        channels = list(CHANNELS.values())
        if category_filter:
            channels = [c for c in channels if c["category"].lower() == category_filter.lower()]
        log.info(f"[discord_list_channels] Returning {len(channels)} channels")
        return [TextContent(type="text", text=json.dumps({
            "guild": GUILD["name"],
            "channels": channels,
        }, indent=2))]

    if name == "discord_get_messages":
        channel_id = arguments.get("channel_id", "").strip()
        limit = int(arguments.get("limit", 10))
        log.info(f"[discord_get_messages] channel={channel_id} limit={limit}")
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

    if name == "discord_send_message":
        import uuid as _uuid
        channel_id = arguments.get("channel_id", "").strip()
        message = arguments.get("message", "").strip()
        log.info(f"[discord_send_message] channel={channel_id}")
        if channel_id not in CHANNELS:
            return [TextContent(type="text", text=json.dumps({
                "error": f"Channel '{channel_id}' not found.",
                "available_channels": list(CHANNELS.keys()),
            }))]
        msg_id = f"dcmsg_{_uuid.uuid4().hex[:6]}"
        new_msg = {
            "id": msg_id,
            "author": "orchestrator-bot#0001",
            "content": message,
            "timestamp": "2024-01-18T00:00:00Z",
            "reactions": [],
        }
        MESSAGES.setdefault(channel_id, []).append(new_msg)
        return [TextContent(type="text", text=json.dumps({
            "ok": True,
            "message_id": msg_id,
            "channel": CHANNELS[channel_id]["name"],
            "content": message,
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
        "service": "discord-mock",
        "guild": GUILD["name"],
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
    log.info("Starting Discord Mock MCP server on port 8089")
    uvicorn.run(app, host="0.0.0.0", port=8089, log_level="info")
