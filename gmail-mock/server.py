"""
Gmail Mock MCP Server
======================
Uses mcp.server.Server + SseServerTransport (works with MCP SDK 1.x).

Endpoints:
  GET  /sse        – MCP SSE stream
  POST /messages/  – MCP message channel
  GET  /health     – Docker healthcheck

Tools:
  gmail_list_emails (READ)  - List recent emails from the inbox
  gmail_get_email   (READ)  - Get full content of a specific email
  gmail_send_email  (WRITE) - Send an email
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
log = logging.getLogger("gmail-mock")

# ── Fake Gmail Data ───────────────────────────────────────────────────────────
EMAILS: dict[str, dict] = {
    "email_001": {
        "id": "email_001",
        "thread_id": "thread_001",
        "from": "alice@company.com",
        "to": ["bob@company.com"],
        "cc": [],
        "subject": "BUG-12 Fix — Ready for Review",
        "snippet": "Hi Bob, the connection pool fix is now ready. PR link: ...",
        "body": (
            "Hi Bob,\n\n"
            "The fix for BUG-12 (DB connection pool exhaustion) is ready for review.\n"
            "PR: https://github.com/acme-corp/backend/pull/247\n\n"
            "Key changes:\n"
            "- Increased pool size from 50 to 200\n"
            "- Added connection timeout of 30s\n"
            "- Added circuit breaker to prevent cascade failures\n\n"
            "Please review when you get a chance.\n\n"
            "Thanks,\nAlice"
        ),
        "labels": ["inbox", "important"],
        "read": False,
        "timestamp": "2024-01-17T09:30:00Z",
    },
    "email_002": {
        "id": "email_002",
        "thread_id": "thread_002",
        "from": "pagerduty@alerts.company.com",
        "to": ["oncall@company.com"],
        "cc": [],
        "subject": "[ALERT] P1 — DB Timeout Rate > 10%",
        "snippet": "TRIGGERED: DB connection pool exhausted. Timeout rate: 12.3% ...",
        "body": (
            "TRIGGERED at 2024-01-15T09:00:00Z\n\n"
            "Alert: DB Timeout Rate > 10%\n"
            "Current value: 12.3%\n"
            "Threshold: 10%\n\n"
            "Affected services: checkout, user-profile\n"
            "Runbook: https://internal.company.com/runbooks/db-timeouts\n\n"
            "-- PagerDuty"
        ),
        "labels": ["inbox", "alerts"],
        "read": True,
        "timestamp": "2024-01-15T09:00:00Z",
    },
    "email_003": {
        "id": "email_003",
        "thread_id": "thread_003",
        "from": "hr@company.com",
        "to": ["engineering@company.com"],
        "cc": [],
        "subject": "All Hands Reminder — Friday Jan 19 at 5pm",
        "snippet": "Dear team, just a reminder that our monthly All Hands is this Friday ...",
        "body": (
            "Dear Engineering team,\n\n"
            "Just a reminder that our monthly All Hands meeting is this Friday, "
            "January 19 at 5:00 PM in the Main Auditorium.\n\n"
            "Agenda:\n"
            "1. Company updates from CEO\n"
            "2. Q4 results & Q1 preview\n"
            "3. Team shoutouts\n"
            "4. Q&A\n\n"
            "A livestream link will be shared 30 minutes before.\n\n"
            "Best,\nHR Team"
        ),
        "labels": ["inbox"],
        "read": False,
        "timestamp": "2024-01-17T08:00:00Z",
    },
}

SENT_EMAILS: list[dict] = []

# ── MCP Server ────────────────────────────────────────────────────────────────
server = Server("gmail-mock")


@server.list_tools()
async def list_tools() -> list[Tool]:
    return [
        Tool(
            name="gmail_list_emails",
            description=(
                "List recent emails from the Gmail inbox. "
                "Returns email IDs, subjects, senders, snippets, and read status."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "label": {
                        "type": "string",
                        "description": "Optional: filter by label (e.g. 'inbox', 'alerts')",
                    },
                    "limit": {
                        "type": "integer",
                        "description": "Maximum number of emails to return (default: 10)",
                    },
                    "unread_only": {
                        "type": "boolean",
                        "description": "If true, return only unread emails",
                    },
                },
            },
        ),
        Tool(
            name="gmail_get_email",
            description=(
                "Get the full content of a specific Gmail email by its ID. "
                "Returns from, to, subject, body, labels, and timestamp."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "email_id": {
                        "type": "string",
                        "description": "The email ID to retrieve (e.g. email_001)",
                    }
                },
                "required": ["email_id"],
            },
        ),
        Tool(
            name="gmail_send_email",
            description=(
                "Send an email via Gmail. "
                "Returns confirmation with the sent message ID."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "to": {
                        "type": "string",
                        "description": "Recipient email address(es), comma-separated",
                    },
                    "subject": {
                        "type": "string",
                        "description": "Email subject line",
                    },
                    "body": {
                        "type": "string",
                        "description": "Email body text",
                    },
                    "cc": {
                        "type": "string",
                        "description": "Optional CC email address(es), comma-separated",
                    },
                },
                "required": ["to", "subject", "body"],
            },
        ),
    ]


@server.call_tool()
async def call_tool(name: str, arguments: dict) -> list[TextContent]:
    if name == "gmail_list_emails":
        label_filter = arguments.get("label", "").strip()
        limit = int(arguments.get("limit", 10))
        unread_only = arguments.get("unread_only", False)

        emails = list(EMAILS.values())
        if label_filter:
            emails = [e for e in emails if label_filter in e["labels"]]
        if unread_only:
            emails = [e for e in emails if not e["read"]]
        emails = emails[:limit]

        summary = [
            {
                "id": e["id"],
                "from": e["from"],
                "subject": e["subject"],
                "snippet": e["snippet"],
                "read": e["read"],
                "timestamp": e["timestamp"],
            }
            for e in emails
        ]
        log.info(f"[gmail_list_emails] Returning {len(summary)} emails")
        return [TextContent(type="text", text=json.dumps(summary, indent=2))]

    if name == "gmail_get_email":
        email_id = arguments.get("email_id", "").strip()
        log.info(f"[gmail_get_email] Fetching: {email_id}")
        if email_id not in EMAILS:
            return [TextContent(type="text", text=json.dumps({
                "error": f"Email '{email_id}' not found.",
                "available_emails": list(EMAILS.keys()),
            }))]
        # Mark as read
        EMAILS[email_id]["read"] = True
        return [TextContent(type="text", text=json.dumps(EMAILS[email_id], indent=2))]

    if name == "gmail_send_email":
        import uuid as _uuid
        to_raw = arguments.get("to", "").strip()
        subject = arguments.get("subject", "(no subject)")
        body = arguments.get("body", "")
        cc_raw = arguments.get("cc", "")

        to_list = [t.strip() for t in to_raw.split(",") if t.strip()]
        cc_list = [c.strip() for c in cc_raw.split(",") if c.strip()]
        msg_id = f"email_{_uuid.uuid4().hex[:6]}"

        sent = {
            "id": msg_id,
            "from": "orchestrator@company.com",
            "to": to_list,
            "cc": cc_list,
            "subject": subject,
            "body": body,
            "sent_at": "2024-01-18T00:00:00Z",
        }
        SENT_EMAILS.append(sent)
        log.info(f"[gmail_send_email] Sent {msg_id} to {to_list}")
        return [TextContent(type="text", text=json.dumps({
            "ok": True,
            "message_id": msg_id,
            "to": to_list,
            "subject": subject,
            "message": f"Email '{subject}' sent successfully to {', '.join(to_list)}.",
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
        "service": "gmail-mock",
        "emails_in_inbox": len(EMAILS),
        "emails_sent": len(SENT_EMAILS),
    })


app = Starlette(
    routes=[
        Route("/health", endpoint=health),
        Route("/sse", endpoint=handle_sse),
        Mount("/messages/", app=sse_transport.handle_post_message),
    ]
)

if __name__ == "__main__":
    log.info("Starting Gmail Mock MCP server on port 8088")
    uvicorn.run(app, host="0.0.0.0", port=8088, log_level="info")
