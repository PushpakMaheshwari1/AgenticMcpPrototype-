# 🐛 Automated Bug Router — Agentic MCP Gateway

An intelligent workflow automation system that uses AI to dynamically plan and execute cross-platform tasks. Features **Auth + RBAC** for secure multi-tenant access control.

---

## What it does

You type a plain-English command:

```
Read ticket BUG-12 and post it to the dev channel
```

Behind the scenes:

1. **FastAPI** discovers available tools from 4 MCP servers
2. **Gemini** builds a JSON execution plan (DAG) — dynamically, at runtime
3. **RBAC** filters tools based on user role before AI sees them
4. FastAPI executes the DAG: calls Jira MCP → injects result → calls Slack MCP
5. WRITE tools pause for Human-In-The-Loop (HITL) approval
6. Every step streams to a live terminal in the browser via SSE

---

## Architecture

```
Browser (Next.js :3000)
  │
  │  POST /execute  (natural-language command + JWT)
  │  ◀─── SSE stream (logs, DAG, step events, RBAC events)
  ▼
FastAPI Orchestrator (:8000)
  │
  ├── MCP SSE client ──▶  Jira Mock MCP  (:8081)
  │                         • jira_get_ticket
  │                         • jira_list_open_tickets
  │
  ├── MCP SSE client ──▶  Slack Mock MCP (:8082)
  │                         • slack_post_message
  │
  ├── MCP SSE client ──▶  GitHub Mock MCP (:8083)
  │                         • github_list_pull_requests
  │                         • github_get_pull_request
  │                         • github_create_issue
  │
  └── MCP SSE client ──▶  Sheets Mock MCP (:8084)
                            • sheets_read_range
                            • sheets_list_spreadsheets
                            • sheets_append_row
```

---

## Auth + RBAC System

### Roles & Permissions

| Role      | Can Access |
|-----------|------------|
| **intern** | Jira read-only (`jira_get_ticket`, `jira_list_open_tickets`) |
| **engineer** | Intern tools + Slack post + GitHub read |
| **senior** | Engineer tools + Sheets (read/write) |
| **admin** | All tools + user management |

### RBAC Flow

```
POST /execute { command, Authorization: Bearer <JWT> }
│
▼ [JWT Middleware extracts user_id, role, tenant_id]
│
▼ Phase 1: Discover ALL tools from MCP servers
│
▼ [RBAC Check 1] Filter tools by role
│  Intern sees only 2/9 tools → Slack/GitHub/Sheets hidden from Gemini
│
▼ Phase 2: Gemini generates DAG using FILTERED tools
│
▼ Phase 3: Execute DAG steps
│   ├── [RBAC Check 2] is_tool_allowed(tool, role)?
│   │    NO → log violation, reject, return
│   │
│   ├── [HITL Gate] WRITE tool? → wait for human approval
│   │
│   └── invoke_tool() → result
```

---

## Quick Start

### Prerequisites
- [Docker Desktop](https://www.docker.com/products/docker-desktop/) installed and running
- A [Gemini API key](https://aistudio.google.com/app/apikey) — free tier works

- Docker + Docker Compose
- A Google Gemini API key

### 1. Configure

```bash
cd AgenticMcp
# Edit .env and set:
GEMINI_API_KEY=your-gemini-key
JWT_SECRET=any-random-string-for-jwt-signing
```

### 2. Launch all services

```bash
docker compose up --build
```

### 3. Open the control room

```
http://localhost:3000
```

- **Sign Up** to create an account (default role: intern)
- **Login** with your credentials
- Type a command and click **EXECUTE →**

---

## Test Users

| Email | Password | Role |
|-------|----------|------|
| `admin@test.com` | `password` | admin (all tools) |
| `engineer@test.com` | `password` | engineer |
| `senior@test.com` | `password` | senior |
| (sign up new) | any | intern |

---

## API Endpoints

### Auth
| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/auth/signup` | Create new account |
| POST | `/auth/login` | Login → get JWT token |
| GET | `/auth/me` | Get current user info |

### Admin (admin only)
| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/admin/users` | List all users |
| PATCH | `/admin/users/{id}/role` | Update user role |

### Audit (admin only)
| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/audit/rbac` | RBAC permission logs |
| GET | `/audit/logins` | Login attempt logs |

### Execution
| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/tools` | Discover all MCP tools |
| POST | `/execute` | Execute natural-language command |

### HITL
| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/hitl/pending` | List pending approvals |
| POST | `/hitl/{exec_id}/approve` | Approve a step |
| POST | `/hitl/{exec_id}/reject` | Reject a step |
| GET | `/hitl/audit` | HITL decision history |

### Debug
| URL | What you'll see |
|-----|-----------------|
| `http://localhost:8081/health` | Jira mock status |
| `http://localhost:8082/health` | Slack mock status |
| `http://localhost:8082/inbox` | All Slack messages |
| `http://localhost:8083/health` | GitHub mock status |
| `http://localhost:8084/health` | Sheets mock status |
| `http://localhost:8000/health` | Backend liveness |

---

## SSE Event Types

| `type` | Payload | UI effect |
|--------|---------|-----------|
| `log` | `level`, `message` | Terminal output |
| `dag` | `dag` (JSON plan) | Flowchart render |
| `rbac_filter` | `role`, `visible_count`, `total_count` | Shows filtered tools |
| `rbac_block` | `tool`, `role` | Blocked tool alert |
| `step_start` | `step_id`, `tool` | Card highlights amber |
| `step_complete` | `step_id`, `output_key`, `result` | Card turns green |
| `pending_approval` | `execution_id`, `step_id`, ... | HITL modal |
| `approved` | `execution_id`, `step_id` | Continue execution |
| `rejected` | `execution_id`, `step_id` | Stop execution |
| `error` | `message` | Error alert |
| `complete` | `outputs` | Workflow complete |

---

## Preloaded Demo Data

**Jira Mock Tickets:**

| ID | Title | Status | Priority |
|----|-------|--------|----------|
| BUG-12 | Database timeout issue | Open | High |
| BUG-13 | Login redirect loop on mobile | In Progress | Medium |

**Example Commands:**

```
Read ticket BUG-12 and post it to the #dev channel
List all open Jira tickets and notify #alerts on Slack
Get pull request #47 from acme-corp/backend and log to Sheets
```

---

## File Structure

```
AgenticMcp/
├── docker-compose.yml
├── .env
├── README.md
│
├── backend/
│   ├── main.py         # FastAPI: Auth + RBAC + Execution
│   ├── requirements.txt
│   └── Dockerfile
│
├── frontend/
│   ├── app/
│   │   ├── page.tsx    # UI + Auth + DAG viewer
│   │   ├── layout.tsx
│   │   └── globals.css
│   ├── package.json
│   └── Dockerfile
│
├── jira-mock/
│   ├── server.py
│   └── requirements.txt
│
├── slack-mock/
│   ├── server.py
│   └── requirements.txt
│
├── github-mock/
│   ├── server.py
│   └── requirements.txt
│
└── sheets-mock/
    ├── server.py
    └── requirements.txt
```

---

## Running Without Docker

### Mock MCP Servers

```bash
# Terminal 1
cd jira-mock && pip install -r requirements.txt && python server.py

# Terminal 2
cd slack-mock && pip install -r requirements.txt && python server.py

# Terminal 3
cd github-mock && pip install -r requirements.txt && python server.py

# Terminal 4
cd sheets-mock && pip install -r requirements.txt && python server.py
```

### Backend

```bash
cd backend
pip install -r requirements.txt
JIRA_MCP_URL=http://localhost:8081/sse \
SLACK_MCP_URL=http://localhost:8082/sse \
GITHUB_MCP_URL=http://localhost:8083/sse \
SHEETS_MCP_URL=http://localhost:8084/sse \
GEMINI_API_KEY=your-key \
JWT_SECRET=your-secret \
python main.py

# Tab 4 — Frontend
cd frontend && npm install
NEXT_PUBLIC_API_URL=http://localhost:8000 npm run dev
```

---

## Key Talking Points

> "Notice we never wrote `if 'BUG' in command: call_jira()`.
> The LLM read the tool list and wrote that logic itself, live, as JSON.
> Change the command → the plan changes. Add a tool → it gets used."

> "We added Auth + RBAC with TWO enforcement points:
> 1. Tool Discovery - filters tools BEFORE Gemini sees them
> 2. Execution Gate - blocks forbidden tools at runtime
> Interns can only read Jira - they never even see Slack as an option!"

> "WRITE tools (like posting to Slack) trigger HITL approval.
> The human must explicitly approve before the action executes.
> Every permission check is logged to SQLite for audit."