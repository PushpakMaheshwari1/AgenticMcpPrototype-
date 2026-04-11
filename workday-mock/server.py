"""
Workday Mock MCP Server
========================
Uses mcp.server.Server + SseServerTransport (works with MCP SDK 1.x).

Endpoints:
  GET  /sse        – MCP SSE stream
  POST /messages/  – MCP message channel
  GET  /health     – Docker healthcheck

Tools:
  workday_get_employee      (READ)  - Retrieve employee profile by ID or email
  workday_list_time_off     (READ)  - List time-off requests for a worker
  workday_submit_time_off   (WRITE) - Submit a new time-off request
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
log = logging.getLogger("workday-mock")

# ── Fake Workday Data ─────────────────────────────────────────────────────────
EMPLOYEES: dict[str, dict] = {
    "emp_alice": {
        "id": "emp_alice",
        "name": "Alice Chen",
        "email": "alice@company.com",
        "title": "Senior Software Engineer",
        "department": "Engineering",
        "manager": "emp_manager",
        "location": "San Francisco, CA",
        "start_date": "2021-03-15",
        "employment_type": "Full-time",
        "pto_balance": 14.5,
        "sick_balance": 8.0,
        "status": "Active",
    },
    "emp_bob": {
        "id": "emp_bob",
        "name": "Bob Smith",
        "email": "bob@company.com",
        "title": "Software Engineer",
        "department": "Engineering",
        "manager": "emp_alice",
        "location": "New York, NY",
        "start_date": "2022-07-01",
        "employment_type": "Full-time",
        "pto_balance": 9.0,
        "sick_balance": 10.0,
        "status": "Active",
    },
    "emp_charlie": {
        "id": "emp_charlie",
        "name": "Charlie Davis",
        "email": "charlie@company.com",
        "title": "Engineering Manager",
        "department": "Engineering",
        "manager": "emp_vp",
        "location": "Austin, TX",
        "start_date": "2020-01-06",
        "employment_type": "Full-time",
        "pto_balance": 18.0,
        "sick_balance": 5.5,
        "status": "Active",
    },
    "emp_diana": {
        "id": "emp_diana",
        "name": "Diana Park",
        "email": "diana@company.com",
        "title": "Software Engineer",
        "department": "Engineering",
        "manager": "emp_charlie",
        "location": "Remote",
        "start_date": "2023-01-16",
        "employment_type": "Full-time",
        "pto_balance": 5.0,
        "sick_balance": 12.0,
        "status": "Active",
    },
}

# Build email lookup index
EMAIL_INDEX: dict[str, str] = {
    emp["email"]: emp_id for emp_id, emp in EMPLOYEES.items()
}

TIME_OFF_REQUESTS: dict[str, list[dict]] = {
    "emp_alice": [
        {
            "id": "pto_001",
            "type": "PTO",
            "start_date": "2024-01-22",
            "end_date": "2024-01-26",
            "days": 5,
            "reason": "Family vacation",
            "status": "Approved",
            "submitted": "2024-01-05T10:00:00Z",
        }
    ],
    "emp_bob": [],
    "emp_charlie": [
        {
            "id": "pto_002",
            "type": "Sick",
            "start_date": "2024-01-10",
            "end_date": "2024-01-10",
            "days": 1,
            "reason": "Flu",
            "status": "Approved",
            "submitted": "2024-01-10T07:30:00Z",
        }
    ],
    "emp_diana": [],
}

# ── MCP Server ────────────────────────────────────────────────────────────────
server = Server("workday-mock")


@server.list_tools()
async def list_tools() -> list[Tool]:
    return [
        Tool(
            name="workday_get_employee",
            description=(
                "Retrieve an employee's profile from Workday by employee ID or email address. "
                "Returns name, title, department, manager, PTO balance, and employment details."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "employee_id": {
                        "type": "string",
                        "description": "Employee ID (e.g. emp_alice) or email address",
                    }
                },
                "required": ["employee_id"],
            },
        ),
        Tool(
            name="workday_list_time_off",
            description=(
                "List time-off requests for a specific employee in Workday. "
                "Returns all PTO/sick requests with dates, days, status, and reason."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "employee_id": {
                        "type": "string",
                        "description": "Employee ID (e.g. emp_alice) or email address",
                    },
                    "status": {
                        "type": "string",
                        "description": "Optional: filter by status ('Approved', 'Pending', 'Denied')",
                    },
                },
                "required": ["employee_id"],
            },
        ),
        Tool(
            name="workday_submit_time_off",
            description=(
                "Submit a new time-off request in Workday for an employee. "
                "Returns the new request ID and confirmation."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "employee_id": {
                        "type": "string",
                        "description": "Employee ID (e.g. emp_alice) or email address",
                    },
                    "type": {
                        "type": "string",
                        "description": "Type of time-off: 'PTO', 'Sick', or 'Unpaid'",
                    },
                    "start_date": {
                        "type": "string",
                        "description": "Start date in YYYY-MM-DD format",
                    },
                    "end_date": {
                        "type": "string",
                        "description": "End date in YYYY-MM-DD format",
                    },
                    "reason": {
                        "type": "string",
                        "description": "Reason for the time-off request",
                    },
                },
                "required": ["employee_id", "type", "start_date", "end_date"],
            },
        ),
    ]


def _resolve_employee(identifier: str) -> tuple[str | None, dict | None]:
    """Resolve employee by ID or email."""
    identifier = identifier.strip()
    if identifier in EMPLOYEES:
        return identifier, EMPLOYEES[identifier]
    if identifier in EMAIL_INDEX:
        emp_id = EMAIL_INDEX[identifier]
        return emp_id, EMPLOYEES[emp_id]
    return None, None


@server.call_tool()
async def call_tool(name: str, arguments: dict) -> list[TextContent]:
    if name == "workday_get_employee":
        identifier = arguments.get("employee_id", "")
        log.info(f"[workday_get_employee] Fetching: {identifier}")
        emp_id, emp = _resolve_employee(identifier)
        if not emp:
            return [TextContent(type="text", text=json.dumps({
                "error": f"Employee '{identifier}' not found.",
                "available_ids": list(EMPLOYEES.keys()),
                "available_emails": list(EMAIL_INDEX.keys()),
            }))]
        return [TextContent(type="text", text=json.dumps(emp, indent=2))]

    if name == "workday_list_time_off":
        identifier = arguments.get("employee_id", "")
        status_filter = arguments.get("status", "").strip()
        log.info(f"[workday_list_time_off] employee={identifier}")
        emp_id, emp = _resolve_employee(identifier)
        if not emp:
            return [TextContent(type="text", text=json.dumps({
                "error": f"Employee '{identifier}' not found.",
            }))]
        requests = TIME_OFF_REQUESTS.get(emp_id, [])
        if status_filter:
            requests = [r for r in requests if r["status"].lower() == status_filter.lower()]
        return [TextContent(type="text", text=json.dumps({
            "employee": emp["name"],
            "pto_balance": emp["pto_balance"],
            "sick_balance": emp["sick_balance"],
            "time_off_requests": requests,
            "count": len(requests),
        }, indent=2))]

    if name == "workday_submit_time_off":
        import uuid as _uuid
        from datetime import date as _date

        identifier = arguments.get("employee_id", "")
        off_type = arguments.get("type", "PTO")
        start_date = arguments.get("start_date", "")
        end_date = arguments.get("end_date", "")
        reason = arguments.get("reason", "")

        emp_id, emp = _resolve_employee(identifier)
        if not emp:
            return [TextContent(type="text", text=json.dumps({
                "error": f"Employee '{identifier}' not found.",
            }))]

        # Calculate days (simple weekday count approximation)
        try:
            s = _date.fromisoformat(start_date)
            e = _date.fromisoformat(end_date)
            days = max(1, (e - s).days + 1)
        except ValueError:
            days = 1

        req_id = f"pto_{_uuid.uuid4().hex[:6]}"
        new_request = {
            "id": req_id,
            "type": off_type,
            "start_date": start_date,
            "end_date": end_date,
            "days": days,
            "reason": reason,
            "status": "Pending",
            "submitted": "2024-01-18T00:00:00Z",
        }
        TIME_OFF_REQUESTS.setdefault(emp_id, []).append(new_request)
        log.info(f"[workday_submit_time_off] Submitted {req_id} for {emp['name']}")
        return [TextContent(type="text", text=json.dumps({
            "ok": True,
            "request_id": req_id,
            "employee": emp["name"],
            "type": off_type,
            "start_date": start_date,
            "end_date": end_date,
            "days": days,
            "status": "Pending",
            "message": (
                f"Time-off request ({off_type}, {days} day(s) from {start_date} to {end_date}) "
                f"submitted for {emp['name']}. Awaiting manager approval."
            ),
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
        "service": "workday-mock",
        "employees": list(EMPLOYEES.keys()),
    })


app = Starlette(
    routes=[
        Route("/health", endpoint=health),
        Route("/sse", endpoint=handle_sse),
        Mount("/messages/", app=sse_transport.handle_post_message),
    ]
)

if __name__ == "__main__":
    log.info("Starting Workday Mock MCP server on port 8090")
    uvicorn.run(app, host="0.0.0.0", port=8090, log_level="info")
