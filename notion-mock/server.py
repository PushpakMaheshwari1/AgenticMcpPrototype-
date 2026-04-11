"""
Notion Mock MCP Server
======================
Uses mcp.server.Server + SseServerTransport (works with MCP SDK 1.x).

Endpoints:
  GET  /sse        – MCP SSE stream
  POST /messages/  – MCP message channel
  GET  /health     – Docker healthcheck

Tools:
  notion_list_pages  (READ)  - List all pages in the workspace
  notion_get_page    (READ)  - Get a specific page by ID
  notion_create_page (WRITE) - Create a new page in a database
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
log = logging.getLogger("notion-mock")

# ── Fake Notion database ──────────────────────────────────────────────────────
PAGES: dict[str, dict] = {
    "page_001": {
        "id": "page_001",
        "title": "Q1 Engineering Roadmap",
        "database": "Engineering Planning",
        "status": "In Progress",
        "owner": "alice@company.com",
        "tags": ["roadmap", "engineering", "q1"],
        "content": (
            "## Goals\n"
            "- Ship new auth service by Feb 28\n"
            "- Reduce P95 latency below 200ms\n"
            "- Complete SOC2 audit prep\n\n"
            "## Risks\n"
            "- Database migration may slip if BUG-12 is not resolved by Jan 31."
        ),
        "created": "2024-01-02T09:00:00Z",
        "updated": "2024-01-17T14:30:00Z",
    },
    "page_002": {
        "id": "page_002",
        "title": "Incident Post-Mortem: DB Timeout 2024-01-15",
        "database": "Incident Reports",
        "status": "Draft",
        "owner": "bob@company.com",
        "tags": ["incident", "database", "post-mortem"],
        "content": (
            "## Summary\n"
            "Production DB connection pool exhausted during peak traffic.\n\n"
            "## Timeline\n"
            "- 09:00Z: First alerts fired\n"
            "- 09:14Z: On-call engineer paged\n"
            "- 09:42Z: Pool size increased, issue mitigated\n\n"
            "## Action Items\n"
            "- Increase connection pool limits\n"
            "- Add circuit breaker to checkout service"
        ),
        "created": "2024-01-15T18:00:00Z",
        "updated": "2024-01-16T10:00:00Z",
    },
    "page_003": {
        "id": "page_003",
        "title": "Team Meeting Notes — Jan 17",
        "database": "Meeting Notes",
        "status": "Published",
        "owner": "charlie@company.com",
        "tags": ["meeting", "notes"],
        "content": (
            "## Attendees\nAlice, Bob, Charlie, Diana\n\n"
            "## Discussion\n"
            "- BUG-12 status update: fix in review\n"
            "- BUG-13 mobile redirect: Diana investigating\n"
            "- Q1 roadmap approved\n\n"
            "## Next Steps\n"
            "- Alice to merge DB fix PR\n"
            "- Bob to write post-mortem draft"
        ),
        "created": "2024-01-17T11:00:00Z",
        "updated": "2024-01-17T12:00:00Z",
    },
}

DATABASES = {
    "Engineering Planning": "db_eng_001",
    "Incident Reports": "db_inc_002",
    "Meeting Notes": "db_mtg_003",
}

# ── MCP Server ────────────────────────────────────────────────────────────────
server = Server("notion-mock")


@server.list_tools()
async def list_tools() -> list[Tool]:
    return [
        Tool(
            name="notion_list_pages",
            description=(
                "List all pages in the Notion workspace. "
                "Returns a summary array with page IDs, titles, databases, and statuses."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "database": {
                        "type": "string",
                        "description": "Optional: filter by database name (e.g. 'Engineering Planning')",
                    }
                },
            },
        ),
        Tool(
            name="notion_get_page",
            description=(
                "Retrieve the full content of a Notion page by its ID. "
                "Returns title, content, tags, owner, and metadata."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "page_id": {
                        "type": "string",
                        "description": "The Notion page ID (e.g. page_001)",
                    }
                },
                "required": ["page_id"],
            },
        ),
        Tool(
            name="notion_create_page",
            description=(
                "Create a new page in a Notion database. "
                "Returns the newly created page ID and confirmation."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "title": {
                        "type": "string",
                        "description": "Title of the new page",
                    },
                    "database": {
                        "type": "string",
                        "description": "Name of the database to create the page in",
                    },
                    "content": {
                        "type": "string",
                        "description": "Markdown content of the page body",
                    },
                },
                "required": ["title", "database"],
            },
        ),
    ]


@server.call_tool()
async def call_tool(name: str, arguments: dict) -> list[TextContent]:
    if name == "notion_list_pages":
        db_filter = arguments.get("database", "").strip()
        pages = list(PAGES.values())
        if db_filter:
            pages = [p for p in pages if p["database"].lower() == db_filter.lower()]
        summary = [
            {
                "id": p["id"],
                "title": p["title"],
                "database": p["database"],
                "status": p["status"],
                "updated": p["updated"],
            }
            for p in pages
        ]
        log.info(f"[notion_list_pages] Returning {len(summary)} pages")
        return [TextContent(type="text", text=json.dumps(summary, indent=2))]

    if name == "notion_get_page":
        page_id = arguments.get("page_id", "").strip()
        log.info(f"[notion_get_page] Fetching: {page_id}")
        if page_id not in PAGES:
            result = json.dumps({
                "error": f"Page '{page_id}' not found.",
                "available_pages": list(PAGES.keys()),
            })
        else:
            result = json.dumps(PAGES[page_id], indent=2)
        return [TextContent(type="text", text=result)]

    if name == "notion_create_page":
        import uuid as _uuid
        title = arguments.get("title", "Untitled")
        database = arguments.get("database", "General")
        content = arguments.get("content", "")
        new_id = f"page_{_uuid.uuid4().hex[:6]}"
        new_page = {
            "id": new_id,
            "title": title,
            "database": database,
            "status": "Draft",
            "owner": "system@company.com",
            "tags": [],
            "content": content,
            "created": "2024-01-18T00:00:00Z",
            "updated": "2024-01-18T00:00:00Z",
        }
        PAGES[new_id] = new_page
        log.info(f"[notion_create_page] Created: {new_id} — {title}")
        return [TextContent(type="text", text=json.dumps({
            "ok": True,
            "page_id": new_id,
            "title": title,
            "database": database,
            "message": f"Page '{title}' created successfully in '{database}'.",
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
        "service": "notion-mock",
        "pages": list(PAGES.keys()),
    })


app = Starlette(
    routes=[
        Route("/health", endpoint=health),
        Route("/sse", endpoint=handle_sse),
        Mount("/messages/", app=sse_transport.handle_post_message),
    ]
)

if __name__ == "__main__":
    log.info("Starting Notion Mock MCP server on port 8085")
    uvicorn.run(app, host="0.0.0.0", port=8085, log_level="info")
