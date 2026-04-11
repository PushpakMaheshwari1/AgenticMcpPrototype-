"""
Google Calendar Mock MCP Server
=================================
Uses mcp.server.Server + SseServerTransport (works with MCP SDK 1.x).

Endpoints:
  GET  /sse        – MCP SSE stream
  POST /messages/  – MCP message channel
  GET  /health     – Docker healthcheck

Tools:
  gcal_list_events  (READ)  - List upcoming calendar events
  gcal_get_event    (READ)  - Get a specific event by ID
  gcal_create_event (WRITE) - Create a new calendar event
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
log = logging.getLogger("google-calendar-mock")

# ── Fake Calendar Data ────────────────────────────────────────────────────────
EVENTS: dict[str, dict] = {
    "evt_001": {
        "id": "evt_001",
        "title": "Q1 Engineering Planning",
        "description": "Review Q1 roadmap and assign owners for each initiative.",
        "organizer": "alice@company.com",
        "attendees": ["alice@company.com", "bob@company.com", "charlie@company.com"],
        "start": "2024-01-17T15:00:00Z",
        "end": "2024-01-17T16:00:00Z",
        "location": "Conference Room A / Google Meet",
        "status": "confirmed",
        "calendar": "Engineering",
    },
    "evt_002": {
        "id": "evt_002",
        "title": "Incident Review: DB Timeout 01-15",
        "description": "Post-mortem walkthrough for the Jan 15 production incident.",
        "organizer": "charlie@company.com",
        "attendees": ["charlie@company.com", "diana@company.com", "alice@company.com"],
        "start": "2024-01-18T10:00:00Z",
        "end": "2024-01-18T11:00:00Z",
        "location": "Google Meet",
        "status": "confirmed",
        "calendar": "Engineering",
    },
    "evt_003": {
        "id": "evt_003",
        "title": "All Hands — January 2024",
        "description": "Monthly company-wide all-hands meeting.",
        "organizer": "hr@company.com",
        "attendees": ["all@company.com"],
        "start": "2024-01-19T17:00:00Z",
        "end": "2024-01-19T18:00:00Z",
        "location": "Main Auditorium / Livestream",
        "status": "confirmed",
        "calendar": "Company",
    },
    "evt_004": {
        "id": "evt_004",
        "title": "1:1 Alice ↔ Bob",
        "description": "Weekly sync.",
        "organizer": "alice@company.com",
        "attendees": ["alice@company.com", "bob@company.com"],
        "start": "2024-01-19T09:00:00Z",
        "end": "2024-01-19T09:30:00Z",
        "location": "Google Meet",
        "status": "confirmed",
        "calendar": "Engineering",
    },
}

# ── MCP Server ────────────────────────────────────────────────────────────────
server = Server("google-calendar-mock")


@server.list_tools()
async def list_tools() -> list[Tool]:
    return [
        Tool(
            name="gcal_list_events",
            description=(
                "List upcoming Google Calendar events. "
                "Returns event IDs, titles, times, attendees, and locations."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "calendar": {
                        "type": "string",
                        "description": "Optional: filter by calendar name (e.g. 'Engineering')",
                    },
                    "limit": {
                        "type": "integer",
                        "description": "Maximum number of events to return (default: 10)",
                    },
                },
            },
        ),
        Tool(
            name="gcal_get_event",
            description=(
                "Get full details of a specific Google Calendar event by its ID. "
                "Returns title, description, attendees, time, location, and status."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "event_id": {
                        "type": "string",
                        "description": "The calendar event ID (e.g. evt_001)",
                    }
                },
                "required": ["event_id"],
            },
        ),
        Tool(
            name="gcal_create_event",
            description=(
                "Create a new Google Calendar event. "
                "Returns the new event ID and confirmation."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "title": {
                        "type": "string",
                        "description": "Title of the event",
                    },
                    "start": {
                        "type": "string",
                        "description": "Start datetime in ISO 8601 format (e.g. 2024-01-20T10:00:00Z)",
                    },
                    "end": {
                        "type": "string",
                        "description": "End datetime in ISO 8601 format (e.g. 2024-01-20T11:00:00Z)",
                    },
                    "attendees": {
                        "type": "string",
                        "description": "Comma-separated list of attendee emails",
                    },
                    "description": {
                        "type": "string",
                        "description": "Optional description or agenda for the event",
                    },
                    "location": {
                        "type": "string",
                        "description": "Optional location or meeting link",
                    },
                },
                "required": ["title", "start", "end"],
            },
        ),
    ]


@server.call_tool()
async def call_tool(name: str, arguments: dict) -> list[TextContent]:
    if name == "gcal_list_events":
        cal_filter = arguments.get("calendar", "").strip()
        limit = int(arguments.get("limit", 10))
        events = list(EVENTS.values())
        if cal_filter:
            events = [e for e in events if e["calendar"].lower() == cal_filter.lower()]
        events = events[:limit]
        summary = [
            {
                "id": e["id"],
                "title": e["title"],
                "start": e["start"],
                "end": e["end"],
                "calendar": e["calendar"],
                "attendees_count": len(e["attendees"]),
            }
            for e in events
        ]
        log.info(f"[gcal_list_events] Returning {len(summary)} events")
        return [TextContent(type="text", text=json.dumps(summary, indent=2))]

    if name == "gcal_get_event":
        event_id = arguments.get("event_id", "").strip()
        log.info(f"[gcal_get_event] Fetching: {event_id}")
        if event_id not in EVENTS:
            return [TextContent(type="text", text=json.dumps({
                "error": f"Event '{event_id}' not found.",
                "available_events": list(EVENTS.keys()),
            }))]
        return [TextContent(type="text", text=json.dumps(EVENTS[event_id], indent=2))]

    if name == "gcal_create_event":
        import uuid as _uuid
        title = arguments.get("title", "Untitled Event")
        start = arguments.get("start", "2024-01-20T10:00:00Z")
        end = arguments.get("end", "2024-01-20T11:00:00Z")
        description = arguments.get("description", "")
        location = arguments.get("location", "Google Meet")
        attendees_raw = arguments.get("attendees", "")
        attendees = [a.strip() for a in attendees_raw.split(",") if a.strip()]

        new_id = f"evt_{_uuid.uuid4().hex[:6]}"
        new_event = {
            "id": new_id,
            "title": title,
            "description": description,
            "organizer": "orchestrator@company.com",
            "attendees": attendees,
            "start": start,
            "end": end,
            "location": location,
            "status": "confirmed",
            "calendar": "Engineering",
        }
        EVENTS[new_id] = new_event
        log.info(f"[gcal_create_event] Created: {new_id} — {title}")
        return [TextContent(type="text", text=json.dumps({
            "ok": True,
            "event_id": new_id,
            "title": title,
            "start": start,
            "end": end,
            "attendees": attendees,
            "message": f"Event '{title}' created successfully.",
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
        "service": "google-calendar-mock",
        "events": list(EVENTS.keys()),
    })


app = Starlette(
    routes=[
        Route("/health", endpoint=health),
        Route("/sse", endpoint=handle_sse),
        Mount("/messages/", app=sse_transport.handle_post_message),
    ]
)

if __name__ == "__main__":
    log.info("Starting Google Calendar Mock MCP server on port 8087")
    uvicorn.run(app, host="0.0.0.0", port=8087, log_level="info")
