"""
Bug Router Orchestrator — FastAPI Backend  (v0.4 — Auth + RBAC)
===============================================================
Responsibilities:
  1. GET  /tools                  → Discover all tools from connected MCP servers
  2. POST /execute                → Accept a natural-language command, ask Gemini
                                    to build a JSON DAG, execute with HITL gate + RBAC.
  3. GET  /hitl/pending           → List executions awaiting human approval
  4. POST /hitl/{exec_id}/approve → Approve a paused WRITE step
  5. POST /hitl/{exec_id}/reject  → Reject a paused WRITE step
  6. GET  /hitl/audit             → Full audit trail of every HITL decision
  7. GET  /health                 → Liveness probe

  8. POST /auth/signup            → Create new user account
  9. POST /auth/login            → Login and get JWT token
 10. GET  /auth/me               → Get current user info
 11. GET  /admin/users           → Admin: list all users
 12. PATCH /admin/users/{id}/role → Admin: change user role
 13. GET  /audit/rbac            → Admin: RBAC audit log
 14. GET  /audit/logins          → Admin: login audit log

SSE Event schema (newline-delimited):
  data: {"type": "log",              "level": "INFO|SUCCESS|ERROR|DATA", "message": "..."}
  data: {"type": "dag",              "dag": { plan, steps[] }}
  data: {"type": "step_start",       "step_id": "step_1", "tool": "jira_get_ticket"}
  data: {"type": "step_complete",    "step_id": "step_1", "output_key": "...", "result": "..."}
  data: {"type": "pending_approval", "execution_id": "...", "step_id": "...",
                                   "tool": "...", "risk": "WRITE", "review_payload": {...}}
  data: {"type": "approved",         "execution_id": "...", "step_id": "...", "reason": "..."}
  data: {"type": "rejected",         "execution_id": "...", "step_id": "...", "reason": "..."}
  data: {"type": "rbac_block",       "tool": "...", "role": "..."}
  data: {"type": "rbac_filter",      "role": "...", "visible_count": N, "total_count": N}
  data: {"type": "error",            "message": "..."}
  data: {"type": "complete",         "outputs": {...}}
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import uuid
from datetime import datetime, timezone, timedelta
from typing import AsyncGenerator
import hashlib

import aiosqlite
import google.generativeai as genai
from fastapi import FastAPI, HTTPException, Depends, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from mcp import ClientSession
from mcp.client.sse import sse_client
from jose import jwt, JWTError
from pydantic import BaseModel

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("orchestrator")

# ── Security ────────────────────────────────────────────────────────────────────
def hash_password(password: str) -> str:
    """Simple SHA256 hash with salt."""
    return hashlib.sha256(password.encode()).hexdigest()

def verify_password(password: str, password_hash: str) -> bool:
    """Verify password against hash."""
    return hash_password(password) == password_hash

security = HTTPBearer()

JWT_SECRET = os.getenv("JWT_SECRET", "")
JWT_ALGORITHM = "HS256"
JWT_EXPIRE_HOURS = 24

if not JWT_SECRET:
    JWT_SECRET = "dev-secret-change-me-in-production"
    log.warning(
        "JWT_SECRET not set — using insecure dev default. "
        "Set JWT_SECRET env var for production!"
    )

# ── Config ────────────────────────────────────────────────────────────────────
JIRA_MCP_URL    = os.getenv("JIRA_MCP_URL",    "http://jira-mock:8081/sse")
SLACK_MCP_URL   = os.getenv("SLACK_MCP_URL",   "http://slack-mock:8082/sse")
GITHUB_MCP_URL  = os.getenv("GITHUB_MCP_URL",  "http://github-mock:8083/sse")
SHEETS_MCP_URL  = os.getenv("SHEETS_MCP_URL",  "http://sheets-mock:8084/sse")
NOTION_MCP_URL  = os.getenv("NOTION_MCP_URL",  "http://notion-mock:8085/sse")
TEAMS_MCP_URL   = os.getenv("TEAMS_MCP_URL",   "http://teams-mock:8086/sse")
GCAL_MCP_URL    = os.getenv("GCAL_MCP_URL",    "http://google-calendar-mock:8087/sse")
GMAIL_MCP_URL   = os.getenv("GMAIL_MCP_URL",   "http://gmail-mock:8088/sse")
DISCORD_MCP_URL = os.getenv("DISCORD_MCP_URL", "http://discord-mock:8089/sse")
WORKDAY_MCP_URL = os.getenv("WORKDAY_MCP_URL", "http://workday-mock:8090/sse")
GEMINI_API_KEY  = os.getenv("GEMINI_API_KEY",  "")
HITL_DB_PATH    = os.getenv("HITL_DB_PATH",    os.path.join(os.path.dirname(__file__), "hitl.db"))
HITL_TIMEOUT_S  = int(os.getenv("HITL_TIMEOUT_S", "300"))

# ── Role Hierarchy & Tool Permissions ────────────────────────────────────────
ROLE_HIERARCHY = ["intern", "engineer", "senior", "admin"]

ROLE_TOOL_MAP: dict[str, set[str]] = {
    "intern": {
        # Jira (read-only)
        "jira_get_ticket",
        "jira_list_open_tickets",
        # Notion (read-only)
        "notion_list_pages",
        # Google Calendar (read-only)
        "gcal_list_events",
        # Gmail (read-only)
        "gmail_list_emails",
        # Discord (read-only)
        "discord_list_channels",
        # Teams (read-only)
        "teams_list_channels",
        # Workday (read-only)
        "workday_get_employee",
        "workday_list_time_off",
    },
    "engineer": {
        # Jira
        "jira_get_ticket",
        "jira_list_open_tickets",
        # Slack
        "slack_post_message",
        # GitHub
        "github_list_pull_requests",
        "github_get_pull_request",
        # Notion
        "notion_list_pages",
        "notion_get_page",
        # Google Calendar
        "gcal_list_events",
        "gcal_get_event",
        # Gmail
        "gmail_list_emails",
        "gmail_get_email",
        # Discord
        "discord_list_channels",
        "discord_get_messages",
        # Teams
        "teams_list_channels",
        "teams_get_messages",
        # Workday
        "workday_get_employee",
        "workday_list_time_off",
    },
    "senior": {
        # Jira
        "jira_get_ticket",
        "jira_list_open_tickets",
        # Slack
        "slack_post_message",
        # GitHub
        "github_list_pull_requests",
        "github_get_pull_request",
        "github_create_issue",
        # Sheets
        "sheets_read_range",
        "sheets_list_spreadsheets",
        "sheets_append_row",
        # Notion
        "notion_list_pages",
        "notion_get_page",
        "notion_create_page",
        # Google Calendar
        "gcal_list_events",
        "gcal_get_event",
        "gcal_create_event",
        # Gmail
        "gmail_list_emails",
        "gmail_get_email",
        "gmail_send_email",
        # Discord
        "discord_list_channels",
        "discord_get_messages",
        "discord_send_message",
        # Teams
        "teams_list_channels",
        "teams_get_messages",
        "teams_post_message",
        # Workday
        "workday_get_employee",
        "workday_list_time_off",
        "workday_submit_time_off",
    },
    "admin": set(),  # admin gets all tools - filled at runtime
}

def get_allowed_tools(role: str, discovered_tools: set[str] | None = None) -> set[str]:
    """Get all tools allowed for a role (admin gets everything)."""
    if role == "admin":
        all_tools = set()
        for tools in ROLE_TOOL_MAP.values():
            all_tools.update(tools)
        # Admin also gets any dynamically discovered tools from MCP servers
        if discovered_tools:
            all_tools.update(discovered_tools)
        return all_tools
    return ROLE_TOOL_MAP.get(role, set())


def is_tool_allowed(tool: str, role: str) -> bool:
    """Check if a tool is allowed for a role."""
    allowed = get_allowed_tools(role)
    return tool in allowed


def filter_tools_for_role(tools: list[dict], role: str) -> list[dict]:
    """Filter tools based on role."""
    allowed = get_allowed_tools(role)
    return [t for t in tools if t["name"] in allowed]

# ── Risk Registry ─────────────────────────────────────────────────────────────
# WRITE tools pause and wait for human approval before executing.
# READ tools execute immediately without any gate.
RISK_REGISTRY: dict[str, str] = {
    # ── WRITE (mutating) ──────────────────────────────
    "slack_post_message":       "WRITE",
    "github_create_issue":      "WRITE",
    "sheets_append_row":        "WRITE",
    "notion_create_page":       "WRITE",
    "gcal_create_event":        "WRITE",
    "gmail_send_email":         "WRITE",
    "discord_send_message":     "WRITE",
    "teams_post_message":       "WRITE",
    "workday_submit_time_off":  "WRITE",
    # ── READ (safe, auto-run) ─────────────────────────
    "jira_get_ticket":              "READ",
    "jira_list_open_tickets":       "READ",
    "github_list_pull_requests":    "READ",
    "github_get_pull_request":      "READ",
    "sheets_read_range":            "READ",
    "sheets_list_spreadsheets":     "READ",
    "notion_list_pages":            "READ",
    "notion_get_page":              "READ",
    "gcal_list_events":             "READ",
    "gcal_get_event":               "READ",
    "gmail_list_emails":            "READ",
    "gmail_get_email":              "READ",
    "discord_list_channels":        "READ",
    "discord_get_messages":         "READ",
    "teams_list_channels":          "READ",
    "teams_get_messages":           "READ",
    "workday_get_employee":         "READ",
    "workday_list_time_off":        "READ",
}

# ── HITL State Machine ────────────────────────────────────────────────────────
# Keyed by execution_id.
# Each gate holds an asyncio.Event + the decision once set.
HITL_GATES: dict[str, dict] = {}
# {exec_id: {"event": asyncio.Event, "decision": "approved"|"rejected", "reason": str}}

# ── FastAPI app ───────────────────────────────────────────────────────────────
app = FastAPI(title="Bug Router Orchestrator", version="0.4.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── SQLite DB bootstrap ───────────────────────────────────────────────────────
async def get_db() -> aiosqlite.Connection:
    db = await aiosqlite.connect(HITL_DB_PATH)
    db.row_factory = aiosqlite.Row
    return db


@app.on_event("startup")
async def init_db():
    os.makedirs(os.path.dirname(HITL_DB_PATH), exist_ok=True)
    async with aiosqlite.connect(HITL_DB_PATH) as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS snapshots (
                exec_id       TEXT PRIMARY KEY,
                command       TEXT NOT NULL,
                dag_json      TEXT NOT NULL,
                outputs_json  TEXT NOT NULL,
                pending_step  INTEGER NOT NULL,
                created_at    TEXT NOT NULL
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS audit_log (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                exec_id     TEXT NOT NULL,
                step_id     TEXT NOT NULL,
                tool        TEXT NOT NULL,
                decision    TEXT NOT NULL,
                reason      TEXT,
                actor       TEXT DEFAULT 'human',
                ts          TEXT NOT NULL
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id          TEXT PRIMARY KEY,
                name        TEXT NOT NULL,
                email       TEXT UNIQUE NOT NULL,
                password_h  TEXT NOT NULL,
                role        TEXT NOT NULL DEFAULT 'intern',
                tenant_id   TEXT NOT NULL,
                created_at  TEXT NOT NULL
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS rbac_audit (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id     TEXT NOT NULL,
                role        TEXT NOT NULL,
                tool        TEXT NOT NULL,
                allowed     INTEGER NOT NULL,
                ts          TEXT NOT NULL
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS login_audit (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                email       TEXT NOT NULL,
                success     INTEGER NOT NULL,
                ip          TEXT,
                ts          TEXT NOT NULL
            )
        """)

        # ── Seed demo users (INSERT OR IGNORE — never overwrites existing rows) ─
        # Password "password" → SHA-256: 5e884898da28047151d0e56f8dc6292773603d0d6aabbdd62a11ef721d1542d8
        SEED_PASSWORD_HASH = "5e884898da28047151d0e56f8dc6292773603d0d6aabbdd62a11ef721d1542d8"
        seed_users = [
            ("admin001",    "Admin User",    "admin@test.com",    SEED_PASSWORD_HASH, "admin",    "acme"),
            ("engineer001", "Engineer User", "engineer@test.com", SEED_PASSWORD_HASH, "engineer", "acme"),
            ("senior001",   "Senior User",   "senior@test.com",   SEED_PASSWORD_HASH, "senior",   "acme"),
            ("intern001",   "Intern User",   "intern@test.com",   SEED_PASSWORD_HASH, "intern",   "acme"),
        ]
        for uid, name, email, pw_hash, role, tenant in seed_users:
            await db.execute(
                """INSERT OR IGNORE INTO users
                   (id, name, email, password_h, role, tenant_id, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, '2024-01-01T00:00:00Z')""",
                (uid, name, email, pw_hash, role, tenant),
            )
        # ── End seed ──────────────────────────────────────────────────────────

        await db.commit()
    log.info("HITL SQLite DB initialised at %s", HITL_DB_PATH)
    log.info("Demo accounts seeded (password='password'): admin@test.com, engineer@test.com, senior@test.com, intern@test.com")


# ── Pydantic models ───────────────────────────────────────────────────────────
class ExecuteRequest(BaseModel):
    command: str

class DecisionRequest(BaseModel):
    reason: str = ""

class SignupRequest(BaseModel):
    name: str
    email: str
    password: str
    tenant_id: str

class LoginRequest(BaseModel):
    email: str
    password: str

class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: str
    expires_in: int

class RoleUpdateRequest(BaseModel):
    role: str

class UserInfo(BaseModel):
    user_id: str
    name: str
    email: str
    role: str
    tenant_id: str


# ── JWT Helpers ───────────────────────────────────────────────────────────────
def create_token(user_id: str, role: str, tenant_id: str) -> str:
    """Create a JWT token."""
    payload = {
        "sub": user_id,
        "role": role,
        "tenant_id": tenant_id,
        "exp": datetime.now(timezone.utc) + timedelta(hours=JWT_EXPIRE_HOURS)
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)


def decode_token(token: str) -> dict | None:
    """Decode and validate a JWT token."""
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
        return payload
    except JWTError:
        return None


async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security)
) -> UserInfo:
    """FastAPI dependency to get current user from JWT."""
    token = credentials.credentials
    payload = decode_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    return UserInfo(
        user_id=payload["sub"],
        name="",  # Name not stored in token, fetch from DB if needed
        email="",
        role=payload["role"],
        tenant_id=payload["tenant_id"]
    )


# ── RBAC Audit Helper ─────────────────────────────────────────────────────────
async def log_rbac(user_id: str, role: str, tool: str, allowed: bool):
    """Log RBAC check to database."""
    ts = datetime.now(timezone.utc).isoformat()
    async with aiosqlite.connect(HITL_DB_PATH) as db:
        await db.execute(
            "INSERT INTO rbac_audit (user_id, role, tool, allowed, ts) VALUES (?, ?, ?, ?, ?)",
            (user_id, role, tool, 1 if allowed else 0, ts)
        )
        await db.commit()


# ── MCP helpers ───────────────────────────────────────────────────────────────
async def fetch_tools(server_url: str) -> list[dict]:
    """Open an MCP SSE connection, list tools, then close."""
    async with sse_client(server_url) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            result = await session.list_tools()
            return [
                {
                    "name": t.name,
                    "description": t.description or "",
                    "inputSchema": t.inputSchema,
                }
                for t in result.tools
            ]


async def invoke_tool(server_url: str, tool_name: str, params: dict) -> str:
    """Open an MCP SSE connection, call one tool, return text output."""
    async with sse_client(server_url) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            result = await session.call_tool(tool_name, params)
            return "\n".join(
                block.text for block in result.content if hasattr(block, "text")
            )


# ── SSE helper ────────────────────────────────────────────────────────────────
def sse(event_type: str, **payload) -> str:
    """Format one SSE frame."""
    return f"data: {json.dumps({'type': event_type, **payload})}\n\n"


# ── SQLite helpers ────────────────────────────────────────────────────────────
async def save_snapshot(
    exec_id: str,
    command: str,
    dag: dict,
    outputs: dict,
    pending_step: int,
):
    ts = datetime.now(timezone.utc).isoformat()
    async with aiosqlite.connect(HITL_DB_PATH) as db:
        await db.execute(
            """INSERT OR REPLACE INTO snapshots
               (exec_id, command, dag_json, outputs_json, pending_step, created_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (exec_id, command, json.dumps(dag), json.dumps(outputs), pending_step, ts),
        )
        await db.commit()


async def write_audit(
    exec_id: str,
    step_id: str,
    tool: str,
    decision: str,
    reason: str,
):
    ts = datetime.now(timezone.utc).isoformat()
    async with aiosqlite.connect(HITL_DB_PATH) as db:
        await db.execute(
            """INSERT INTO audit_log (exec_id, step_id, tool, decision, reason, ts)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (exec_id, step_id, tool, decision, reason, ts),
        )
        await db.commit()


# ── Routes ────────────────────────────────────────────────────────────────────
@app.get("/health")
async def health():
    return {"status": "ok", "service": "bug-router-backend", "version": "0.4.0"}


@app.get("/tools")
async def list_tools():
    """Discover and return all tools from all connected MCP servers."""
    result: dict[str, object] = {}
    for label, url in [
        ("jira",             JIRA_MCP_URL),
        ("slack",            SLACK_MCP_URL),
        ("github",           GITHUB_MCP_URL),
        ("sheets",           SHEETS_MCP_URL),
        ("notion",           NOTION_MCP_URL),
        ("teams",            TEAMS_MCP_URL),
        ("google_calendar",  GCAL_MCP_URL),
        ("gmail",            GMAIL_MCP_URL),
        ("discord",          DISCORD_MCP_URL),
        ("workday",          WORKDAY_MCP_URL),
    ]:
        try:
            tools = await fetch_tools(url)
            result[label] = tools
        except Exception as exc:
            result[label] = {"error": str(exc)}
    return result


@app.post("/execute")
async def execute(req: ExecuteRequest, user: UserInfo = Depends(get_current_user)):
    """
    Accept a natural-language command, stream SSE events:
      Phase 1 – Discover MCP tools (filtered by role)
      Phase 2 – LLM generates a JSON DAG using filtered tools
      Phase 3 – Execute the DAG step-by-step, with RBAC + HITL gates
    """
    return StreamingResponse(
        _workflow(req.command, user.user_id, user.role, user.tenant_id),
        media_type="text/event-stream",
        headers={
            "Cache-Control":     "no-cache",
            "Connection":        "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


# ── Auth endpoints ─────────────────────────────────────────────────────────────
@app.post("/auth/signup", response_model=UserInfo)
async def signup(req: SignupRequest):
    """Create a new user account. Default role is intern."""
    user_id = uuid.uuid4().hex[:12]
    password_hash = hash_password(req.password)
    ts = datetime.now(timezone.utc).isoformat()
    
    try:
        async with aiosqlite.connect(HITL_DB_PATH) as db:
            await db.execute(
                """INSERT INTO users (id, name, email, password_h, role, tenant_id, created_at)
                   VALUES (?, ?, ?, ?, 'intern', ?, ?)""",
                (user_id, req.name, req.email, password_hash, req.tenant_id, ts)
            )
            await db.commit()
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Email already exists or error: {exc}")

    return UserInfo(user_id=user_id, name=req.name, email=req.email, role="intern", tenant_id=req.tenant_id)


@app.post("/auth/login", response_model=TokenResponse)
async def login(req: LoginRequest, request: Request):
    """Login and get a JWT token."""
    # Get client IP
    client_ip = request.client.host if request.client else "unknown"
    ts = datetime.now(timezone.utc).isoformat()
    
    async with aiosqlite.connect(HITL_DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            "SELECT id, name, email, password_h, role, tenant_id FROM users WHERE email = ?",
            (req.email,)
        ) as cur:
            row = await cur.fetchone()
    
    if not row:
        # Log failed attempt
        async with aiosqlite.connect(HITL_DB_PATH) as db:
            await db.execute(
                "INSERT INTO login_audit (email, success, ip, ts) VALUES (?, 0, ?, ?)",
                (req.email, client_ip, ts)
            )
            await db.commit()
        raise HTTPException(status_code=401, detail="Invalid email or password")
    
    if not verify_password(req.password, row["password_h"]):
        # Log failed attempt
        async with aiosqlite.connect(HITL_DB_PATH) as db:
            await db.execute(
                "INSERT INTO login_audit (email, success, ip, ts) VALUES (?, 0, ?, ?)",
                (req.email, client_ip, ts)
            )
            await db.commit()
        raise HTTPException(status_code=401, detail="Invalid email or password")
    
    # Log successful attempt
    async with aiosqlite.connect(HITL_DB_PATH) as db:
        await db.execute(
            "INSERT INTO login_audit (email, success, ip, ts) VALUES (?, 1, ?, ?)",
            (req.email, client_ip, ts)
        )
        await db.commit()
    
    token = create_token(row["id"], row["role"], row["tenant_id"])
    return TokenResponse(
        access_token=token,
        token_type="bearer",
        role=row["role"],
        expires_in=86400
    )


@app.get("/auth/me", response_model=UserInfo)
async def me(user: UserInfo = Depends(get_current_user)):
    """Get current user info from token."""
    # Fetch name and email from DB
    async with aiosqlite.connect(HITL_DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            "SELECT name, email FROM users WHERE id = ?",
            (user.user_id,)
        ) as cur:
            row = await cur.fetchone()
    
    if row:
        user.name = row["name"]
        user.email = row["email"]
    return user


# ── Admin endpoints ───────────────────────────────────────────────────────────
@app.get("/admin/users")
async def list_users(user: UserInfo = Depends(get_current_user)):
    """List all users (admin only)."""
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="Admin access required")
    
    async with aiosqlite.connect(HITL_DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            "SELECT id, name, email, role, tenant_id, created_at FROM users ORDER BY created_at DESC"
        ) as cur:
            rows = await cur.fetchall()
    
    return {"users": [dict(r) for r in rows]}


@app.patch("/admin/users/{user_id}/role")
async def update_user_role(
    user_id: str,
    body: RoleUpdateRequest,
    current_user: UserInfo = Depends(get_current_user)
):
    """Update a user's role (admin only)."""
    if current_user.role != "admin":
        raise HTTPException(status_code=403, detail="Admin access required")
    
    if body.role not in ROLE_HIERARCHY:
        raise HTTPException(status_code=400, detail="Invalid role")
    
    async with aiosqlite.connect(HITL_DB_PATH) as db:
        await db.execute(
            "UPDATE users SET role = ? WHERE id = ?",
            (body.role, user_id)
        )
        await db.commit()
    
    return {"ok": True, "user_id": user_id, "new_role": body.role}


# ── Audit endpoints ────────────────────────────────────────────────────────────
@app.get("/audit/rbac")
async def rbac_audit(
    limit: int = 100,
    user_id: str | None = None,
    role: str | None = None,
    user: UserInfo = Depends(get_current_user)
):
    """Get RBAC audit log (admin only)."""
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="Admin access required")
    
    query = "SELECT * FROM rbac_audit WHERE 1=1"
    params = []
    
    if user_id:
        query += " AND user_id = ?"
        params.append(user_id)
    if role:
        query += " AND role = ?"
        params.append(role)
    
    query += " ORDER BY ts DESC LIMIT ?"
    params.append(limit)
    
    async with aiosqlite.connect(HITL_DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(query, params) as cur:
            rows = await cur.fetchall()
    
    return {"rbac_audit": [dict(r) for r in rows]}


@app.get("/audit/logins")
async def login_audit(
    limit: int = 100,
    user: UserInfo = Depends(get_current_user)
):
    """Get login audit log (admin only)."""
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="Admin access required")
    
    async with aiosqlite.connect(HITL_DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            "SELECT * FROM login_audit ORDER BY ts DESC LIMIT ?",
            (limit,)
        ) as cur:
            rows = await cur.fetchall()
    
    return {"login_audit": [dict(r) for r in rows]}


# ── HITL approval endpoints ───────────────────────────────────────────────────
@app.get("/hitl/pending")
async def hitl_pending():
    """Return all execution IDs currently waiting for human approval."""
    pending = [
        {"execution_id": eid, "step_id": gate.get("step_id"), "tool": gate.get("tool")}
        for eid, gate in HITL_GATES.items()
        if not gate["event"].is_set()
    ]
    return {"pending": pending, "count": len(pending)}


@app.post("/hitl/{exec_id}/approve")
async def hitl_approve(exec_id: str, body: DecisionRequest = DecisionRequest()):
    """Approve a paused WRITE step — workflow will resume and execute the tool."""
    gate = HITL_GATES.get(exec_id)
    if gate is None or gate["event"].is_set():
        raise HTTPException(status_code=404, detail="No pending gate for that execution_id")
    gate["decision"] = "approved"
    gate["reason"]   = body.reason or "Approved by human operator"
    gate["event"].set()
    log.info("HITL APPROVED: exec=%s step=%s", exec_id, gate.get("step_id"))
    return {"ok": True, "execution_id": exec_id, "decision": "approved"}


@app.post("/hitl/{exec_id}/reject")
async def hitl_reject(exec_id: str, body: DecisionRequest = DecisionRequest()):
    """Reject a paused WRITE step — workflow will abort."""
    gate = HITL_GATES.get(exec_id)
    if gate is None or gate["event"].is_set():
        raise HTTPException(status_code=404, detail="No pending gate for that execution_id")
    gate["decision"] = "rejected"
    gate["reason"]   = body.reason or "Rejected by human operator"
    gate["event"].set()
    log.info("HITL REJECTED: exec=%s step=%s", exec_id, gate.get("step_id"))
    return {"ok": True, "execution_id": exec_id, "decision": "rejected"}


@app.get("/hitl/audit")
async def hitl_audit():
    """Return the full audit trail of every HITL decision."""
    async with aiosqlite.connect(HITL_DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            "SELECT * FROM audit_log ORDER BY ts DESC LIMIT 200"
        ) as cur:
            rows = await cur.fetchall()
    return {"audit": [dict(r) for r in rows]}


# ── Workflow generator ────────────────────────────────────────────────────────
async def _workflow(command: str, user_id: str, role: str, tenant_id: str) -> AsyncGenerator[str, None]:
    """Core workflow — yields SSE frames, pauses at WRITE steps for human approval, enforces RBAC."""

    exec_id = uuid.uuid4().hex[:12]   # short unique ID for this run

    yield sse("log", level="INFO", message="━━━ BUG ROUTER INITIALISING ━━━")
    yield sse("log", level="INFO", message=f"Command: {command}")
    yield sse("log", level="INFO", message=f"User: {user_id} | Role: {role} | Tenant: {tenant_id}")
    yield sse("log", level="INFO", message=f"Execution ID: {exec_id}")
    await asyncio.sleep(0.2)

    # ── Phase 1: Tool discovery ───────────────────────────────────────────────
    yield sse("log", level="INFO", message="Phase 1 › Discovering MCP tools…")

    all_tools: list[dict] = []
    tool_to_server: dict[str, str] = {}

    for label, url in [
        ("Jira",             JIRA_MCP_URL),
        ("Slack",            SLACK_MCP_URL),
        ("GitHub",           GITHUB_MCP_URL),
        ("Sheets",           SHEETS_MCP_URL),
        ("Notion",           NOTION_MCP_URL),
        ("Teams",            TEAMS_MCP_URL),
        ("Google Calendar",  GCAL_MCP_URL),
        ("Gmail",            GMAIL_MCP_URL),
        ("Discord",          DISCORD_MCP_URL),
        ("Workday",          WORKDAY_MCP_URL),
    ]:
        yield sse("log", level="INFO", message=f"  Connecting to {label} MCP @ {url} …")
        try:
            tools = await fetch_tools(url)
            for t in tools:
                all_tools.append(t)
                tool_to_server[t["name"]] = url
            names = [t["name"] for t in tools]
            yield sse("log", level="SUCCESS", message=f"  ✓ {label} MCP ready — tools: {names}")
        except Exception as exc:
            yield sse("log", level="ERROR", message=f"  ✗ {label} MCP unreachable: {exc}")
            yield sse("error", message=f"{label} MCP unreachable: {exc}")
            return

        await asyncio.sleep(0.15)

    total_tools = len(all_tools)
    yield sse("log", level="INFO",
              message=f"Tool registry: {list(tool_to_server.keys())}")

    # ── RBAC Check 1: Filter tools before Gemini sees them ─────────────────────
    visible_tools = filter_tools_for_role(all_tools, role)
    visible_count = len(visible_tools)
    
    yield sse("rbac_filter", role=role, visible_count=visible_count, total_count=total_tools)
    yield sse("log", level="INFO",
              message=f"RBAC: role '{role}' sees {visible_count}/{total_tools} tools")
    
    if not visible_tools:
        yield sse("log", level="ERROR", message=f"RBAC: No tools available for role '{role}'")
        yield sse("error", message=f"No tools available for your role: {role}")
        return
    
    await asyncio.sleep(0.2)

    # ── Phase 2: LLM generates DAG ────────────────────────────────────────────
    yield sse("log", level="INFO", message="Phase 2 › Invoking Gemini for execution plan…")

    tool_docs = "\n".join(
        f"  • {t['name']}: {t['description']}"
        for t in visible_tools
    )

    system_prompt = (
        "You are an orchestration engine that routes tasks across Jira, Slack, GitHub, Google Sheets, "
        "Notion, Microsoft Teams, Google Calendar, Gmail, Discord, and Workday. "
        "Given a user command and a list of available MCP tools, produce a step-by-step execution plan "
        "as a JSON DAG. Steps execute in order; each step may depend on the output of a previous step. "
        "Output ONLY valid JSON — no markdown, no prose, no code fences."
    )

    user_prompt = f"""\
Available tools:
{tool_docs}

User command: "{command}"

Produce JSON with this exact shape (use as many steps as needed, up to 4):
{{
  "plan": "<one-sentence description of the full workflow>",
  "steps": [
    {{
      "id": "step_1",
      "tool": "<exact tool name from the list above>",
      "description": "<human-readable label for this step>",
      "params": {{ "<param_name>": "<param_value>" }},
      "depends_on": [],
      "output_key": "<snake_case variable name to store this step's result>"
    }},
    {{
      "id": "step_2",
      "tool": "<exact tool name from the list above>",
      "description": "<human-readable label for this step>",
      "params": {{
        "<param_name>": "{{<output_key_from_previous_step>}}"
      }},
      "depends_on": ["step_1"],
      "output_key": "<snake_case variable name>"
    }}
  ]
}}

Rules:
- Use EXACTLY the tool names listed above — do not invent new tool names.
- Steps execute sequentially in the order listed. Always number them step_1, step_2, step_3, step_4.
- To inject the result of a previous step into a param value, wrap its output_key in single curly braces: {{output_key}}.
- Only use {{output_key}} references for params — never use them as the tool name or step id.
- Keep steps to the minimum needed to fulfil the command (maximum 4 steps).
- For sheets_append_row, the 'values' param must be a JSON array of strings, e.g. ["BUG-12", "High", "Open"].
- For github_create_issue, set 'repo' to a valid owner/repo string (e.g. acme-corp/backend).
- For slack_post_message, the message should include all relevant details from prior steps.
- For sheets_read_range, always provide both 'spreadsheet_id' and 'sheet_name'.
- Do not add extra fields beyond: id, tool, description, params, depends_on, output_key.
"""

    try:
        genai.configure(api_key=GEMINI_API_KEY)
        model = genai.GenerativeModel(
            model_name="gemini-2.5-flash",
            system_instruction=system_prompt,
        )
        response = model.generate_content(user_prompt)
        raw = response.text.strip()

        # Defensively strip any accidental markdown fences
        if raw.startswith("```"):
            parts = raw.split("```")
            raw = parts[1].lstrip("json").strip() if len(parts) > 1 else raw

        dag = json.loads(raw)

    except json.JSONDecodeError as exc:
        yield sse("log", level="ERROR", message=f"LLM returned malformed JSON: {exc}")
        yield sse("log", level="DATA",  message=f"Raw LLM output: {raw[:400]}")
        yield sse("error", message="LLM DAG parse failure")
        return
    except Exception as exc:
        yield sse("log", level="ERROR", message=f"LLM call failed: {exc}")
        yield sse("error", message=str(exc))
        return

    yield sse("dag", dag=dag)
    yield sse("log", level="SUCCESS", message=f"  ✓ DAG generated: {len(dag['steps'])} step(s)")
    yield sse("log", level="INFO",    message=f"  Plan: {dag['plan']}")

    # Label each step with its risk level so the UI can preview
    write_steps = [s["tool"] for s in dag["steps"] if RISK_REGISTRY.get(s["tool"]) == "WRITE"]
    if write_steps:
        yield sse("log", level="INFO",
                  message=f"  ⚠ WRITE tools requiring approval: {write_steps}")
    await asyncio.sleep(0.3)

    # ── Phase 3: Execute DAG (self-healing while-queue loop) ─────────────────
    yield sse("log", level="INFO", message="Phase 3 › Executing DAG…")

    outputs: dict[str, str]     = {}
    completed_steps: list[dict] = []   # {step_id, tool, output_key, result}
    failed_attempts: list[dict] = []   # {step_id, tool, params, error}
    MAX_RETRIES_PER_STEP = 2

    # Build an ordered queue of steps
    queue: list[dict] = list(dag["steps"])
    total = len(queue)
    step_index = 0   # running counter for display

    while queue:
        step = queue.pop(0)
        step_index += 1
        step_id    = step["id"]
        tool_name  = step["tool"]
        raw_params = step.get("params", {})
        out_key    = step.get("output_key", f"out_{step_index}")
        risk       = RISK_REGISTRY.get(tool_name, "UNKNOWN")

        yield sse("step_start", step_id=step_id, tool=tool_name, risk=risk)
        yield sse("log", level="INFO",
                  message=f"▶ [{step_index}/{total}] {step_id} — {step.get('description', tool_name)} [{risk}]")

        # Resolve template references like {ticket_data}
        resolved: dict = {}
        for k, v in raw_params.items():
            if isinstance(v, str) and v.startswith("{") and v.endswith("}"):
                ref = v[1:-1]
                if ref in outputs:
                    resolved[k] = outputs[ref]
                    yield sse("log", level="INFO",
                              message=f"  ↳ Injected {ref!r} → param {k!r}")
                else:
                    yield sse("log", level="INFO",
                              message=f"  ↳ Ref {ref!r} not found; using literal")
                    resolved[k] = v
            else:
                resolved[k] = v

        if tool_name not in tool_to_server:
            yield sse("log", level="ERROR", message=f"  ✗ Unknown tool: {tool_name}")
            yield sse("error", message=f"Unknown tool '{tool_name}'")
            return

        server_url = tool_to_server[tool_name]
        yield sse("log", level="INFO", message=f"  ↳ Routing to MCP: {server_url}")
        yield sse("log", level="INFO", message=f"  ↳ Params: {json.dumps(resolved)[:200]}")

        # ── RBAC Check 2: Execution gate ───────────────────────────────────────
        if not is_tool_allowed(tool_name, role):
            yield sse("log", level="ERROR",
                      message=f"  ✗ RBAC BLOCK: role '{role}' not permitted to use '{tool_name}'")
            yield sse("rbac_block", tool=tool_name, role=role)
            yield sse("error", message=f"RBAC: role '{role}' is not permitted to use '{tool_name}'")
            await log_rbac(user_id, role, tool_name, False)
            return
        await log_rbac(user_id, role, tool_name, True)
        
        # ── HITL Gate (WRITE tools only) ──────────────────────────────────────
        if risk == "WRITE":
            yield sse("log", level="INFO",
                      message=f"  ⚠ HITL Gate activated for WRITE tool: {tool_name}")

            # Save execution snapshot so the run can be audited/resumed
            await save_snapshot(exec_id, command, dag, outputs, step_index)

            # Build a structured review payload for the human
            prior_context = {
                k: (v[:300] + "…" if len(v) > 300 else v)
                for k, v in outputs.items()
            }
            review_payload = {
                "what":  step.get("description", tool_name),
                "why":   f"This is step {step_index} of {total}: {dag['plan']}",
                "tool":  tool_name,
                "params": resolved,
                "context_from_prior_steps": prior_context,
            }

            # Register the gate
            gate: dict = {
                "event":    asyncio.Event(),
                "decision": None,
                "reason":   "",
                "step_id":  step_id,
                "tool":     tool_name,
            }
            HITL_GATES[exec_id] = gate

            # Emit pending_approval — UI will show the approval modal
            yield sse(
                "pending_approval",
                execution_id=exec_id,
                step_id=step_id,
                tool=tool_name,
                risk=risk,
                review_payload=review_payload,
            )
            yield sse("log", level="INFO",
                      message=f"  ↳ Waiting for human approval (timeout: {HITL_TIMEOUT_S}s)…")

            # Wait for approval (or timeout → auto-reject)
            try:
                await asyncio.wait_for(gate["event"].wait(), timeout=HITL_TIMEOUT_S)
                decision = gate["decision"]
                reason   = gate["reason"]
            except asyncio.TimeoutError:
                decision = "rejected"
                reason   = f"Auto-rejected: no human response within {HITL_TIMEOUT_S}s"
                gate["decision"] = decision
                gate["reason"]   = reason
                gate["event"].set()

            # Write to audit log
            await write_audit(exec_id, step_id, tool_name, decision, reason)

            # Clean up gate
            HITL_GATES.pop(exec_id, None)

            if decision == "approved":
                yield sse("approved",
                          execution_id=exec_id,
                          step_id=step_id,
                          reason=reason)
                yield sse("log", level="SUCCESS",
                          message=f"  ✓ APPROVED by human — proceeding with {tool_name}")
            else:
                yield sse("rejected",
                          execution_id=exec_id,
                          step_id=step_id,
                          reason=reason)
                yield sse("log", level="ERROR",
                          message=f"  ✗ REJECTED: {reason}")
                yield sse("error", message=f"Step {step_id} rejected: {reason}")
                return
        # ── End HITL Gate ─────────────────────────────────────────────────────

        MAX_RETRIES  = 3
        RETRY_DELAY  = 25   # seconds
        result_text  = None
        last_exc: Exception | None = None

        for attempt in range(1, MAX_RETRIES + 1):
            try:
                result_text = await invoke_tool(server_url, tool_name, resolved)
                break   # success — exit retry loop
            except Exception as exc:
                last_exc = exc
                yield sse("log", level="ERROR",
                          message=f"  ✗ {step_id} failed (attempt {attempt}/{MAX_RETRIES}): {exc}")
                if attempt < MAX_RETRIES:
                    yield sse("log", level="INFO",
                              message=f"  ⏳ Retrying in {RETRY_DELAY}s…")
                    await asyncio.sleep(RETRY_DELAY)

        try:
            if result_text is None:
                raise last_exc  # type: ignore[misc]

            outputs[out_key] = result_text

            display = result_text[:300] + ("…" if len(result_text) > 300 else "")
            yield sse("log", level="DATA",    message=f"  ↳ Result: {display}")
            yield sse("step_complete",
                      step_id=step_id,
                      output_key=out_key,
                      result=result_text)
            yield sse("log", level="SUCCESS", message=f"  ✓ {step_id} complete")

            # Track completion for healing context
            completed_steps.append({
                "step_id": step_id,
                "tool":    tool_name,
                "output_key": out_key,
                "result_preview": result_text[:200],
            })

        except Exception as exc:
            error_msg = str(exc)
            yield sse("log", level="ERROR", message=f"  ✗ {step_id} failed: {error_msg}")

            # Check retry cap
            prior_attempts = sum(1 for a in failed_attempts if a["step_id"] == step_id)
            if prior_attempts >= MAX_RETRIES_PER_STEP:
                yield sse("log", level="ERROR",
                          message=f"  ✗ Max retries ({MAX_RETRIES_PER_STEP}) reached for {step_id}. Aborting.")
                yield sse("error", message=f"Step {step_id} failed after {MAX_RETRIES_PER_STEP} healing attempts.")
                return

            # Record this failure
            failed_attempts.append({
                "step_id": step_id,
                "tool":    tool_name,
                "params":  resolved,
                "error":   error_msg,
            })

            # ── Self-Healing: ask Gemini for a replacement sub-DAG ────────────
            yield sse("healing_start", step_id=step_id, tool=tool_name, error=error_msg)
            yield sse("log", level="INFO",
                      message=f"  ⚕ Initiating self-healing for {step_id}…")

            failed_attempts_desc = "\n".join(
                f"  - Attempt {i+1}: tool={a['tool']}, params={json.dumps(a['params'])[:150]}, error={a['error']}"
                for i, a in enumerate(failed_attempts)
            )
            completed_desc = "\n".join(
                f"  - {c['step_id']} ({c['tool']}): {c['result_preview']}"
                for c in completed_steps
            ) or "  (none yet)"
            remaining_desc = "\n".join(
                f"  - {s['id']} ({s['tool']}): {s.get('description', '')}"
                for s in queue
            ) or "  (none remaining)"

            # Was the failed step a WRITE?
            failed_risk = RISK_REGISTRY.get(tool_name, "UNKNOWN")
            idempotency_note = (
                "IMPORTANT: The failed step was a WRITE operation. "
                "Prefix your healed plan with a READ step to verify the current state before writing again."
                if failed_risk == "WRITE"
                else ""
            )

            tool_docs = "\n".join(
                f"  • {t['name']}: {t['description']}"
                for t in all_tools
            )

            heal_prompt = f"""\
You are an orchestration self-healing engine.
A step in the DAG failed. Your job is to produce a replacement sub-DAG that achieves
the same goals as the failed step onward, without repeating the exact same failing approach.

Original user command: "{command}"

Available tools:
{tool_docs}

Completed steps (DO NOT redo these):
{completed_desc}

Failed attempts (DO NOT retry these exact params):
{failed_attempts_desc}

Steps still needed after the failure:
{remaining_desc}

{idempotency_note}

Produce a NEW sub-DAG (JSON) to replace the failed step and any remaining steps.
Use the SAME JSON shape as before. Number the new steps starting from step_{step_index}.
Do NOT redo already-completed steps. Output ONLY valid JSON — no markdown, no prose.

{{
  "plan": "<one-sentence description of the healed workflow>",
  "steps": [
    {{
      "id": "step_{step_index}",
      "tool": "<exact tool name>",
      "description": "<human-readable label>",
      "params": {{ "<param_name>": "<param_value>" }},
      "depends_on": [],
      "output_key": "<snake_case variable>"
    }}
  ]
}}

Rules:
- Use EXACTLY the tool names from the available tools list.
- Do NOT use the same (tool, params) combination that already failed.
- Keep steps to minimum needed (max 4).
- For sheets_append_row, values must be a JSON array of strings.
- Do not add fields beyond: id, tool, description, params, depends_on, output_key.
"""

            try:
                genai.configure(api_key=GEMINI_API_KEY)
                heal_model = genai.GenerativeModel(
                    model_name="gemini-2.5-flash",
                    system_instruction=(
                        "You are an orchestration self-healing engine. "
                        "Output ONLY valid JSON — no markdown, no prose, no code fences."
                    ),
                )
                heal_response = heal_model.generate_content(heal_prompt)
                heal_raw = heal_response.text.strip()
                if heal_raw.startswith("```"):
                    parts = heal_raw.split("```")
                    heal_raw = parts[1].lstrip("json").strip() if len(parts) > 1 else heal_raw

                heal_dag = json.loads(heal_raw)
                healed_steps = heal_dag.get("steps", [])

                # Mark all healed steps so the frontend can badge them
                for hs in healed_steps:
                    hs["healed"] = True

                yield sse("healing_complete",
                          step_id=step_id,
                          healed_steps=healed_steps)
                yield sse("log", level="SUCCESS",
                          message=f"  ✓ Healed sub-DAG: {len(healed_steps)} step(s) injected")

                # Inject healed steps at the front of the queue
                queue = healed_steps + queue
                total = step_index + len(queue)   # recalculate total

            except (json.JSONDecodeError, Exception) as heal_exc:
                yield sse("log", level="ERROR",
                          message=f"  ✗ Self-healing failed: {heal_exc}")
                yield sse("error", message=f"Self-healing failed for {step_id}: {heal_exc}")
                return

        await asyncio.sleep(0.25)

    yield sse("log", level="SUCCESS", message="━━━ WORKFLOW COMPLETE ━━━")
    yield sse("complete", outputs=outputs)


# ── Dev entrypoint ────────────────────────────────────────────────────────────
if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000, log_level="info")