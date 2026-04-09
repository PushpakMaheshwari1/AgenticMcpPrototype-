### Agentic MCP Gateway

## Features

**1. Dynamic DAG Execution via Gemini 2.0 Flash**
- Backend connects to all MCP servers and discovers available tools dynamically
- User's natural language command + tool list is sent to Gemini 2.0 Flash
- Gemini returns a JSON execution plan (DAG) at runtime — no hardcoded logic
- Output of each step is automatically injected into the next step's params via `{{variable}}` references

**2. Human-In-The-Loop (HITL) Safety Gate**
- READ tools (e.g. `jira_get_ticket`) execute instantly
- WRITE tools (e.g. `slack_post_message`) pause and wait for human approval
- `GET /hitl/pending` — view all paused executions
- `POST /hitl/{exec_id}/approve` — approve and resume
- `POST /hitl/{exec_id}/reject` — reject with reason

**3. Self-Healing with Auto-Retry**
- On step failure, engine retries up to 3 times with a 25 second delay between attempts
- If all retries fail, Gemini is called again with the full failure history to generate a new plan
- Anti-loop protection — failed attempts are passed to Gemini explicitly so it doesn't retry the same thing
- Idempotency awareness — Gemini is instructed to verify state with a READ before retrying a WRITE

**4. Audit Trail**
- Every HITL approval, rejection, and RBAC block is saved to SQLite
- Full execution snapshots saved before every HITL gate
- `GET /hitl/audit` — query the complete audit log

**5. Real-Time SSE Streaming**
- Live terminal with colour-coded logs (INFO / SUCCESS / ERROR / DATA)
- DAG flowchart renders as soon as Gemini returns the plan
- Step cards update in real time: pending → running (amber) → done (green) → error (red) → healing (orange)

---

## How to Run

### Prerequisites
- [Docker Desktop](https://www.docker.com/products/docker-desktop/) installed and running
- A [Gemini API key](https://aistudio.google.com/app/apikey) — free tier works

### With Docker (recommended)

```bash
# 1. Edit .env → set GEMINI_API_KEY=AIzaSy...

# 2. Build and start all services
docker compose up --build

# 3. Open the dashboard
# http://localhost:3000
```

> First build takes ~2–3 minutes. Subsequent starts take ~10 seconds.

### Without Docker (dev mode)

Open 4 terminal tabs:

```bash
# Tab 1 — Jira Mock
cd jira-mock && pip install -r requirements.txt && python server.py

# Tab 2 — Slack Mock
cd slack-mock && pip install -r requirements.txt && python server.py

# Tab 3 — Backend
cd backend
pip install -r requirements.txt
JIRA_MCP_URL=http://localhost:8081/sse \
SLACK_MCP_URL=http://localhost:8082/sse \
GEMINI_API_KEY=AIzaSy... \
python main.py

# Tab 4 — Frontend
cd frontend && npm install
NEXT_PUBLIC_API_URL=http://localhost:8000 npm run dev
```

---

## Try These Commands

```
Read ticket BUG-12 and post it to the dev channel
Get the details of BUG-13 and notify #alerts on Slack
List all open Jira tickets and post a summary to #standup
```

Pre-loaded tickets: `BUG-12` (Database timeout issue) and `BUG-13` (Login redirect loop on mobile)

---

