"use client";

import { useEffect, useRef, useState } from "react";

// ── Types ─────────────────────────────────────────────────────────────────────
type LogLevel = "INFO" | "SUCCESS" | "ERROR" | "DATA";

interface LogEntry {
  id: string;
  level: LogLevel;
  message: string;
  ts: string;
}

interface DagStep {
  id: string;
  tool: string;
  description: string;
  params: Record<string, unknown>;
  depends_on: string[];
  output_key: string;
}

interface Dag {
  plan: string;
  steps: DagStep[];
}

type StepStatus = "idle" | "running" | "done" | "error" | "pending" | "healing" | "healed";

interface HitlRequest {
  execution_id: string;
  step_id: string;
  tool: string;
  risk: string;
  review_payload: {
    what: string;
    why: string;
    tool: string;
    params: Record<string, unknown>;
    context_from_prior_steps: Record<string, string>;
  };
}

interface User {
  user_id: string;
  name: string;
  email: string;
  role: string;
  tenant_id: string;
}

// ── Colour helpers ────────────────────────────────────────────────────────────
const LEVEL_COLOR: Record<LogLevel, string> = {
  INFO: "var(--text-dim)",
  SUCCESS: "var(--green)",
  ERROR: "var(--red)",
  DATA: "var(--blue)",
};

const LEVEL_PREFIX: Record<LogLevel, string> = {
  INFO: "[INFO]   ",
  SUCCESS: "[OK]     ",
  ERROR: "[ERROR]  ",
  DATA: "[DATA]   ",
};

// ── DAG Flowchart ─────────────────────────────────────────────────────────────
function DagFlowchart({
  dag,
  statuses,
  healedStepIds,
}: {
  dag: Dag | null;
  statuses: Record<string, StepStatus>;
  healedStepIds: Set<string>;
}) {
  if (!dag) {
    return (
      <div
        style={{
          flex: 1,
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          justifyContent: "center",
          gap: 16,
          color: "var(--text-dim)",
          fontSize: 12,
          padding: 24,
        }}
      >
        <svg width="48" height="48" viewBox="0 0 48 48" fill="none">
          <rect x="4" y="6" width="18" height="12" rx="2" stroke="var(--border-lit)" strokeWidth="1.5" fill="var(--bg-elevated)" />
          <rect x="26" y="6" width="18" height="12" rx="2" stroke="var(--border-lit)" strokeWidth="1.5" fill="var(--bg-elevated)" />
          <rect x="14" y="30" width="20" height="12" rx="2" stroke="var(--border-lit)" strokeWidth="1.5" fill="var(--bg-elevated)" />
          <line x1="13" y1="18" x2="20" y2="30" stroke="var(--border-lit)" strokeWidth="1.5" strokeDasharray="3 2" />
          <line x1="35" y1="18" x2="28" y2="30" stroke="var(--border-lit)" strokeWidth="1.5" strokeDasharray="3 2" />
        </svg>
        <span>Awaiting command…</span>
        <span style={{ fontSize: 10, opacity: 0.5 }}>
          Your execution plan will appear here
        </span>
      </div>
    );
  }

  const PAD = 20;

  function statusColor(s: StepStatus) {
    if (s === "done")    return "var(--green)";
    if (s === "running") return "var(--amber)";
    if (s === "error")   return "var(--red)";
    if (s === "healing") return "var(--orange)";
    if (s === "healed")  return "var(--purple)";
    return "var(--border-lit)";
  }

  function statusFill(s: StepStatus) {
    if (s === "done")    return "rgba(0,255,163,0.07)";
    if (s === "running") return "rgba(255,163,64,0.07)";
    if (s === "error")   return "rgba(255,69,88,0.10)";
    if (s === "healing") return "rgba(255,122,48,0.10)";
    if (s === "healed")  return "rgba(176,107,255,0.10)";
    return "var(--bg-elevated)";
  }

  function statusAnimation(s: StepStatus) {
    if (s === "running") return "pulse-amber 1.4s ease-in-out infinite";
    if (s === "healing") return "pulse-orange 1.2s ease-in-out infinite";
    if (s === "healed")  return "pulse-purple 2s ease-in-out infinite";
    return undefined;
  }

  function StatusBadge({ s }: { s: StepStatus }) {
    if (s === "idle")    return <span style={{ color: "var(--text-dim)", fontSize: 10 }}>PENDING</span>;
    if (s === "running") return <span style={{ color: "var(--amber)", fontSize: 10, animation: "blink 0.8s step-end infinite" }}>● RUNNING</span>;
    if (s === "done")    return <span style={{ color: "var(--green)", fontSize: 10 }}>✓ DONE</span>;
    if (s === "healing") return <span style={{ color: "var(--orange)", fontSize: 10, animation: "blink 0.8s step-end infinite" }}>⚕ HEALING…</span>;
    if (s === "healed")  return <span style={{ color: "var(--purple)", fontSize: 10 }}>✦ HEALED</span>;
    return <span style={{ color: "var(--red)", fontSize: 10 }}>✗ ERROR</span>;
  }

  return (
    <div style={{ flex: 1, overflow: "auto", padding: PAD }}>
      {/* Plan description */}
      <div
        style={{
          fontSize: 11,
          color: "var(--text-dim)",
          borderLeft: "2px solid var(--green)",
          paddingLeft: 10,
          marginBottom: 20,
          lineHeight: 1.5,
        }}
      >
        <span style={{ color: "var(--green)", letterSpacing: "0.1em" }}>PLAN</span>
        <br />
        {dag.plan}
      </div>

      {/* Steps */}
      <div style={{ display: "flex", flexDirection: "column", gap: 0 }}>
        {dag.steps.map((step, idx) => {
          const s = statuses[step.id] ?? "idle";
          const isLast = idx === dag.steps.length - 1;

          return (
            <div key={step.id}>
              {/* Card */}
              <div
                style={{
                  border: `1px solid ${statusColor(s)}`,
                  borderRadius: 3,
                  background: statusFill(s),
                  padding: "12px 16px",
                  transition: "all 0.3s ease",
                  animation: statusAnimation(s),
                  position: "relative",
                  overflow: "hidden",
                }}
              >
                {/* Step number badge */}
                <div
                  style={{
                    position: "absolute",
                    top: 0,
                    right: 0,
                    background: statusColor(s),
                    color: "var(--bg)",
                    fontSize: 9,
                    fontWeight: 700,
                    padding: "2px 8px",
                    letterSpacing: "0.1em",
                  }}
                >
                  {healedStepIds.has(step.id) ? "HEALED" : `STEP ${idx + 1}`}
                </div>

                <div
                  style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", marginBottom: 6 }}
                >
                  <div>
                    <div
                      style={{ color: statusColor(s), fontSize: 12, fontWeight: 700, letterSpacing: "0.05em" }}
                    >
                      {step.tool}
                    </div>
                    <div style={{ fontSize: 11, color: "var(--text-dim)", marginTop: 2 }}>
                      {step.description}
                    </div>
                  </div>
                </div>

                <div
                  style={{
                    display: "flex",
                    justifyContent: "space-between",
                    alignItems: "center",
                    marginTop: 8,
                    paddingTop: 8,
                    borderTop: "1px solid var(--border)",
                  }}
                >
                  <code
                    style={{
                      fontSize: 9,
                      color: "var(--text-dim)",
                      background: "var(--bg)",
                      padding: "2px 6px",
                      borderRadius: 2,
                    }}
                  >
                    out → {step.output_key}
                  </code>
                  <StatusBadge s={s} />
                </div>
              </div>

              {/* Connector arrow */}
              {!isLast && (
                <div
                  style={{
                    display: "flex",
                    flexDirection: "column",
                    alignItems: "center",
                    padding: "6px 0",
                    gap: 2,
                    color: "var(--text-dim)",
                  }}
                >
                  <div style={{ width: 1, height: 16, background: "var(--border-lit)" }} />
                  <svg width="10" height="8" viewBox="0 0 10 8" fill="none">
                    <path d="M5 8L0 0h10L5 8z" fill="var(--border-lit)" />
                  </svg>
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}

// ── Log Terminal ──────────────────────────────────────────────────────────────
function Terminal({
  logs,
  isRunning,
  endRef,
}: {
  logs: LogEntry[];
  isRunning: boolean;
  endRef: React.RefObject<HTMLDivElement>;
}) {
  return (
    <div
      style={{
        flex: 1,
        overflow: "auto",
        padding: "12px 16px",
        display: "flex",
        flexDirection: "column",
        gap: 3,
        fontFamily: "var(--font-mono)",
        fontSize: 11,
        lineHeight: 1.7,
      }}
    >
      {logs.length === 0 ? (
        <div style={{ color: "var(--text-dim)", opacity: 0.5 }}>
          ─ Waiting for execution ─
        </div>
      ) : (
        logs.map((entry) => (
          <div
            key={entry.id}
            className="animate-slide-in"
            style={{ display: "flex", gap: 10, alignItems: "flex-start" }}
          >
            <span style={{ color: "var(--text-dim)", flexShrink: 0, fontSize: 10 }}>
              {entry.ts}
            </span>
            <span
              style={{
                color: LEVEL_COLOR[entry.level],
                flexShrink: 0,
                fontWeight: entry.level === "SUCCESS" || entry.level === "ERROR" ? 700 : 400,
              }}
            >
              {LEVEL_PREFIX[entry.level]}
            </span>
            <span
              style={{
                color: entry.level === "DATA"
                  ? "var(--blue)"
                  : entry.level === "SUCCESS"
                    ? "var(--green)"
                    : entry.level === "ERROR"
                      ? "var(--red)"
                      : "var(--text)",
                wordBreak: "break-word",
                whiteSpace: "pre-wrap",
              }}
            >
              {entry.message}
            </span>
          </div>
        ))
      )}

      {isRunning && (
        <div style={{ display: "flex", alignItems: "center", gap: 8, color: "var(--amber)", marginTop: 4 }}>
          <span
            style={{
              display: "inline-block",
              width: 10,
              height: 10,
              border: "1.5px solid var(--amber)",
              borderTopColor: "transparent",
              borderRadius: "50%",
              animation: "spin 0.7s linear infinite",
            }}
          />
          <span style={{ fontSize: 11, opacity: 0.8 }}>executing…</span>
        </div>
      )}

      <div ref={endRef} />
    </div>
  );
}

// ── HITL Approval Modal ───────────────────────────────────────────────────────
function ApprovalModal({
  request,
  onDecision,
  isDeciding,
}: {
  request: HitlRequest;
  onDecision: (decision: "approve" | "reject", reason?: string) => void;
  isDeciding: boolean;
}) {
  const { review_payload: rp, tool, step_id, execution_id } = request;

  return (
    <div
      style={{
        position: "fixed",
        inset: 0,
        background: "rgba(6,12,20,0.85)",
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        zIndex: 1000,
        backdropFilter: "blur(4px)",
        animation: "fade-up 0.2s ease-out",
      }}
    >
      <div
        style={{
          background: "var(--bg-surface)",
          border: "1px solid var(--amber)",
          borderRadius: 4,
          width: "min(640px, 95vw)",
          boxShadow: "0 0 40px rgba(255,163,64,0.2)",
          overflow: "hidden",
          animation: "fade-up 0.25s ease-out",
        }}
      >
        {/* Modal Header */}
        <div
          style={{
            background: "rgba(255,163,64,0.08)",
            borderBottom: "1px solid var(--amber)",
            padding: "12px 18px",
            display: "flex",
            alignItems: "center",
            gap: 12,
          }}
        >
          <span
            style={{
              width: 8, height: 8, borderRadius: "50%",
              background: "var(--amber)",
              animation: "pulse-amber 1.2s ease-in-out infinite",
              flexShrink: 0,
            }}
          />
          <span style={{ color: "var(--amber)", fontSize: 11, fontWeight: 700, letterSpacing: "0.15em" }}>
            ⚠ HUMAN APPROVAL REQUIRED
          </span>
          <span style={{ marginLeft: "auto", fontSize: 9, color: "var(--text-dim)", fontFamily: "var(--font-mono)" }}>
            exec: {execution_id}
          </span>
        </div>

        {/* Modal Body */}
        <div style={{ padding: "18px 20px", display: "flex", flexDirection: "column", gap: 14 }}>

          {/* Tool + risk badge */}
          <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
            <code style={{
              fontSize: 13, fontWeight: 700,
              color: "var(--amber)",
              background: "rgba(255,163,64,0.1)",
              padding: "4px 12px", borderRadius: 3,
              border: "1px solid var(--amber)",
            }}>{tool}</code>
            <span style={{
              fontSize: 9, letterSpacing: "0.15em",
              color: "var(--red)", border: "1px solid var(--red)",
              padding: "2px 8px", borderRadius: 2,
            }}>WRITE · SENSITIVE</span>
            <span style={{ fontSize: 9, color: "var(--text-dim)", marginLeft: "auto" }}>{step_id}</span>
          </div>

          {/* What + Why */}
          <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
            <div style={{ fontSize: 10, color: "var(--text-dim)", letterSpacing: "0.1em" }}>ACTION</div>
            <div style={{
              fontSize: 12, color: "var(--text-bright)",
              background: "var(--bg-elevated)",
              border: "1px solid var(--border-lit)",
              borderRadius: 3, padding: "10px 14px",
              lineHeight: 1.6,
            }}>{rp.what}</div>
            <div style={{ fontSize: 10, color: "var(--text-dim)", marginTop: 4 }}>{rp.why}</div>
          </div>

          {/* Params */}
          <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
            <div style={{ fontSize: 10, color: "var(--text-dim)", letterSpacing: "0.1em" }}>EXACT PAYLOAD BEING SENT</div>
            <pre style={{
              fontSize: 10, color: "var(--blue)",
              background: "var(--bg)",
              border: "1px solid var(--border-lit)",
              borderRadius: 3, padding: "10px 14px",
              overflow: "auto", maxHeight: 140,
              fontFamily: "var(--font-mono)",
              lineHeight: 1.6,
            }}>{JSON.stringify(rp.params, null, 2)}</pre>
          </div>

          {/* Prior context */}
          {Object.keys(rp.context_from_prior_steps).length > 0 && (
            <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
              <div style={{ fontSize: 10, color: "var(--text-dim)", letterSpacing: "0.1em" }}>CONTEXT FROM PRIOR STEPS</div>
              <pre style={{
                fontSize: 10, color: "var(--green)",
                background: "var(--bg)",
                border: "1px solid var(--border-lit)",
                borderRadius: 3, padding: "10px 14px",
                overflow: "auto", maxHeight: 120,
                fontFamily: "var(--font-mono)",
                lineHeight: 1.6,
              }}>{JSON.stringify(rp.context_from_prior_steps, null, 2)}</pre>
            </div>
          )}

          {/* CTA Buttons */}
          <div style={{ display: "flex", gap: 10, paddingTop: 4 }}>
            <button
              id="hitl-approve-btn"
              onClick={() => onDecision("approve")}
              disabled={isDeciding}
              style={{
                flex: 1,
                background: isDeciding ? "transparent" : "var(--green)",
                color: isDeciding ? "var(--green)" : "var(--bg)",
                border: "1px solid var(--green)",
                padding: "10px 0",
                fontFamily: "var(--font-mono)",
                fontSize: 12, fontWeight: 700,
                letterSpacing: "0.15em",
                cursor: isDeciding ? "not-allowed" : "pointer",
                borderRadius: 3,
                transition: "all 0.15s",
              }}
            >
              {isDeciding ? "⠋ PROCESSING…" : "✓ APPROVE"}
            </button>
            <button
              id="hitl-reject-btn"
              onClick={() => onDecision("reject", "Rejected by operator")}
              disabled={isDeciding}
              style={{
                flex: 1,
                background: "transparent",
                color: isDeciding ? "var(--text-dim)" : "var(--red)",
                border: `1px solid ${isDeciding ? "var(--border)" : "var(--red)"}`,
                padding: "10px 0",
                fontFamily: "var(--font-mono)",
                fontSize: 12, fontWeight: 700,
                letterSpacing: "0.15em",
                cursor: isDeciding ? "not-allowed" : "pointer",
                borderRadius: 3,
                transition: "all 0.15s",
              }}
            >
              ✗ REJECT
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}

// ── Preset commands (grouped by server combo) ────────────────────────────────
const PRESET_GROUPS = [
  {
    label: "JIRA → SLACK",
    color: "var(--blue)",
    presets: [
      "Read ticket BUG-12 and post it to the #dev channel",
      "List all open Jira tickets and notify #alerts on Slack",
    ],
  },
  {
    label: "JIRA → GITHUB",
    color: "var(--amber)",
    presets: [
      "Read ticket BUG-12 and create a GitHub issue for it in acme-corp/backend",
      "List all open Jira tickets and create a GitHub issue tracking them in acme-corp/backend",
    ],
  },
  {
    label: "GITHUB → SHEETS",
    color: "var(--green)",
    presets: [
      "Get pull request #47 from acme-corp/backend and log its details into the On-Call Log sheet of sheet_oncall_log",
      "List open PRs in acme-corp/backend and log the summary into the Incidents sheet of sheet_bug_tracker",
    ],
  },
  {
    label: "NOTION",
    color: "var(--purple)",
    presets: [
      "List all Notion pages in the Engineering Planning database and get the Q1 roadmap page",
      "Get the Incident Post-Mortem page from Notion and create a new summary page in Incident Reports database",
    ],
  },
  {
    label: "GMAIL → GCAL",
    color: "#ff6b9d",
    presets: [
      "List my unread Gmail emails and create a Google Calendar event for the All Hands meeting",
      "Read email email_001 from Gmail and schedule a 1-hour review meeting in Google Calendar with alice@company.com",
    ],
  },
  {
    label: "TEAMS → DISCORD",
    color: "#54aaff",
    presets: [
      "Get the latest messages from the Teams incidents channel and post a summary to the Discord alerts channel",
      "List Teams channels in Engineering team and post the deployment status to Discord deployments channel",
    ],
  },
  {
    label: "WORKDAY",
    color: "#4ecdc4",
    presets: [
      "Get employee profile for alice@company.com and list her time-off requests from Workday",
      "Check Bob's Workday profile and submit a 3-day PTO request from 2024-02-05 to 2024-02-07",
    ],
  },
  {
    label: "ALL 10 SERVERS",
    color: "var(--red)",
    presets: [
      "Read ticket BUG-12, create a GitHub issue for it in acme-corp/backend, log it in the Incidents sheet of sheet_bug_tracker, then notify #dev",
      "List open Jira tickets, post a summary to Teams general channel, send a Gmail to alice@company.com, and create a tracking Notion page in Incident Reports",
    ],
  },
];


const PRESETS = PRESET_GROUPS.flatMap((g) => g.presets);

// ── Main Page ─────────────────────────────────────────────────────────────────
export default function Home() {
  const [command, setCommand] = useState(PRESETS[0]);
  const [isRunning, setIsRunning] = useState(false);
  const [logs, setLogs] = useState<LogEntry[]>([]);
  const [dag, setDag] = useState<Dag | null>(null);
  const [stepStatuses, setStepStatuses] = useState<Record<string, StepStatus>>({});
  const [isDone, setIsDone] = useState(false);
  const [hitlRequest, setHitlRequest] = useState<HitlRequest | null>(null);
  const [isDeciding, setIsDeciding] = useState(false);
  const [healedStepIds, setHealedStepIds] = useState<Set<string>>(new Set());
  const [isHealing, setIsHealing] = useState(false);
  const logsEndRef = useRef<HTMLDivElement>(null!);
  const apiUrl = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

  // Auth state
  const [showAuthModal, setShowAuthModal] = useState(true);
  const [authMode, setAuthMode] = useState<"login" | "signup">("login");
  const [authError, setAuthError] = useState("");
  const [authLoading, setAuthLoading] = useState(false);
  const [currentUser, setCurrentUser] = useState<User | null>(null);
  const [token, setToken] = useState("");

  // Auth form fields
  const [signupName, setSignupName] = useState("");
  const [signupTenant, setSignupTenant] = useState("");
  const [authEmail, setAuthEmail] = useState("");
  const [authPassword, setAuthPassword] = useState("");
  const [showPresets, setShowPresets] = useState(false);
  const [theme, setTheme] = useState<"dark" | "light">("dark");

  // Apply theme to document
  useEffect(() => {
    document.documentElement.setAttribute("data-theme", theme);
  }, [theme]);

  // Auto-scroll terminal
  useEffect(() => {
    logsEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [logs]);

  function addLog(level: LogLevel, message: string) {
    setLogs((prev) => [
      ...prev,
      {
        id: Math.random().toString(36).slice(2),
        level,
        message,
        ts: new Date().toTimeString().slice(0, 8),
      },
    ]);
  }

  async function handleAuth(e: React.FormEvent) {
    e.preventDefault();
    setAuthError("");
    setAuthLoading(true);

    try {
      if (authMode === "signup") {
        // 1. Create account
        const res = await fetch(`${apiUrl}/auth/signup`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            name: signupName,
            email: authEmail,
            password: authPassword,
            tenant_id: signupTenant,
          }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "Signup failed");
        // 2. Auto-login after signup to get JWT token
        const loginRes = await fetch(`${apiUrl}/auth/login`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ email: authEmail, password: authPassword }),
        });
        const loginData = await loginRes.json();
        if (!loginRes.ok) throw new Error(loginData.detail || "Auto-login after signup failed");
        const tok = loginData.access_token;
        setToken(tok);
        // 3. Fetch full user info
        const meRes = await fetch(`${apiUrl}/auth/me`, {
          headers: { Authorization: `Bearer ${tok}` },
        });
        const meData = await meRes.json();
        setCurrentUser(meData);
        setShowAuthModal(false);
      } else {
        // Login flow
        const res = await fetch(`${apiUrl}/auth/login`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ email: authEmail, password: authPassword }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "Login failed");
        const tok = data.access_token;
        setToken(tok);
        // Fetch full user info from /auth/me
        const meRes = await fetch(`${apiUrl}/auth/me`, {
          headers: { Authorization: `Bearer ${tok}` },
        });
        const meData = await meRes.json();
        setCurrentUser(meData);
        setShowAuthModal(false);
      }
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : String(err);
      if (msg.includes("Failed to fetch") || msg.includes("NetworkError")) {
        setAuthError("Cannot reach server — is the backend running?");
      } else {
        setAuthError(msg);
      }
    } finally {
      setAuthLoading(false);
    }
  }

  async function handleLogout() {
    setToken("");
    setCurrentUser(null);
    setShowAuthModal(true);
    setAuthMode("login");
    setAuthEmail("");
    setAuthPassword("");
    setSignupName("");
    setSignupTenant("");
  }

  async function handleExecute() {
    if (!command.trim() || isRunning) return;
    if (!token) {
      addLog("ERROR", "Please login first");
      setShowAuthModal(true);
      return;
    }

    setIsRunning(true);
    setLogs([]);
    setDag(null);
    setStepStatuses({});
    setIsDone(false);
    setHealedStepIds(new Set());
    setIsHealing(false);

    try {
      const res = await fetch(`${apiUrl}/execute`, {
        method: "POST",
        headers: { 
          "Content-Type": "application/json",
          "Authorization": `Bearer ${token}`
        },
        body: JSON.stringify({ command }),
      });

      if (!res.ok) {
        if (res.status === 401 || res.status === 403) {
          addLog("ERROR", "Session expired — please login again");
          setToken("");
          setCurrentUser(null);
          setShowAuthModal(true);
        } else {
          addLog("ERROR", `HTTP ${res.status} — ${res.statusText}`);
        }
        return;
      }

      const reader = res.body!.getReader();
      const dec = new TextDecoder();
      let buf = "";

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buf += dec.decode(value, { stream: true });

        // SSE frames are separated by "\n\n"
        const frames = buf.split("\n\n");
        buf = frames.pop() ?? "";

        for (const frame of frames) {
          for (const line of frame.split("\n")) {
            if (!line.startsWith("data: ")) continue;
            try {
              const evt = JSON.parse(line.slice(6));

              switch (evt.type) {
                case "log":
                  addLog(evt.level as LogLevel, evt.message);
                  break;
                case "dag":
                  setDag(evt.dag);
                  break;
                case "step_start":
                  setStepStatuses((p) => ({ ...p, [evt.step_id]: "running" }));
                  break;
                case "step_complete":
                  setStepStatuses((p) => ({ ...p, [evt.step_id]: "done" }));
                  break;
                case "rbac_filter":
                  addLog("INFO", `RBAC: role '${evt.role}' — ${evt.visible_count}/${evt.total_count} tools visible`);
                  break;
                case "rbac_block":
                  addLog("ERROR", `RBAC BLOCKED: role '${evt.role}' cannot use '${evt.tool}'`);
                  break;
                case "pending_approval":
                  setHitlRequest(evt as HitlRequest);
                  setStepStatuses((p) => ({ ...p, [evt.step_id]: "pending" }));
                  break;
                case "approved":
                  addLog("SUCCESS", `✓ Approved by human — step ${evt.step_id} will execute`);
                  setHitlRequest(null);
                  setIsDeciding(false);
                  break;
                case "rejected":
                  addLog("ERROR", `✗ Rejected — ${evt.reason}`);
                  setHitlRequest(null);
                  setIsDeciding(false);
                  setStepStatuses((p) => ({ ...p, [evt.step_id]: "error" }));
                  break;
                // ── Self-healing events ────────────────────────────────────
                case "healing_start":
                  setIsHealing(true);
                  addLog("ERROR", `⚕ Self-healing triggered for ${evt.step_id} (${evt.tool}): ${evt.error}`);
                  // Failed card goes orange/healing state
                  setStepStatuses((p) => ({ ...p, [evt.step_id]: "healing" }));
                  break;
                case "healing_complete": {
                  setIsHealing(false);
                  addLog("SUCCESS", `✦ Healed — ${(evt.healed_steps ?? []).length} new step(s) injected`);
                  // Keep failed step card showing as error (it failed, healing replaced it)
                  setStepStatuses((p) => ({ ...p, [evt.step_id]: "error" }));
                  // Append healed steps to the DAG so they appear in the flowchart
                  const healedSteps: DagStep[] = evt.healed_steps ?? [];
                  setDag((prev) => {
                    if (!prev) return prev;
                    // Avoid duplicates if event fires twice
                    const existingIds = new Set(prev.steps.map((s) => s.id));
                    const newSteps = healedSteps.filter((s) => !existingIds.has(s.id));
                    return { ...prev, steps: [...prev.steps, ...newSteps] };
                  });
                  // Track IDs of healed steps for badge rendering
                  setHealedStepIds((prev) => {
                    const next = new Set(prev);
                    healedSteps.forEach((s) => next.add(s.id));
                    return next;
                  });
                  break;
                }
                // ── End healing events ─────────────────────────────────────
                case "error":
                  addLog("ERROR", evt.message ?? "Unknown error");
                  setHitlRequest(null);
                  setIsDeciding(false);
                  setStepStatuses((p) => {
                    const next = { ...p };
                    for (const k in next) {
                      if (next[k] === "running" || next[k] === "pending") next[k] = "error";
                    }
                    return next;
                  });
                  break;
                case "complete":
                  setIsDone(true);
                  break;
              }
            } catch {
              /* skip malformed frame */
            }
          }
        }
      }
    } catch (e) {
      const msg = e instanceof Error ? e.message : String(e);
      if (msg.includes("Failed to fetch") || msg.includes("NetworkError")) {
        addLog("ERROR", "Cannot reach backend — is the server running on " + apiUrl + "?");
      } else {
        addLog("ERROR", `Connection failed: ${msg}`);
      }
    } finally {
      setIsRunning(false);
      setHitlRequest(null);
      setIsDeciding(false);
      setIsHealing(false);
    }
  }

  async function handleDecision(decision: "approve" | "reject", reason?: string) {
    if (!hitlRequest || isDeciding) return;
    setIsDeciding(true);
    try {
      await fetch(`${apiUrl}/hitl/${hitlRequest.execution_id}/${decision}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ reason: reason ?? "" }),
      });
      // Modal will be dismissed by the `approved` / `rejected` SSE event
    } catch (e) {
      addLog("ERROR", `Failed to send decision: ${e instanceof Error ? e.message : String(e)}`);
      setIsDeciding(false);
    }
  }

  // Derive panel dot status
  const dagDotClass = isHealing ? "purple" : hitlRequest ? "amber" : isRunning && dag ? "amber" : dag ? "green" : "";
  const logDotClass = isHealing ? "purple" : hitlRequest ? "amber" : isRunning ? "amber" : isDone ? "green" : "";

  return (
    <div
      style={{
        minHeight: "100vh",
        display: "flex",
        flexDirection: "column",
        padding: "20px 24px",
        gap: 16,
        maxWidth: 1440,
        margin: "0 auto",
      }}
    >
      {/* ── HITL Approval Modal (renders on top of everything) ───────────────── */}
      {hitlRequest && (
        <ApprovalModal
          request={hitlRequest}
          onDecision={handleDecision}
          isDeciding={isDeciding}
        />
      )}

      {showAuthModal && (
        <div
          style={{
            position: "fixed",
            inset: 0,
            background: theme === "dark" ? "rgba(4,9,16,0.92)" : "rgba(241,245,249,0.92)",
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            zIndex: 2000,
            backdropFilter: "blur(12px)",
            animation: "fade-up 0.3s ease-out",
          }}
        >
          <div
            style={{
              background: "var(--bg-surface)",
              border: "1px solid var(--border-lit)",
              borderRadius: 10,
              width: "min(420px, 92vw)",
              overflow: "hidden",
              boxShadow: "var(--shadow-lg)",
              animation: "fade-up 0.3s ease-out",
            }}
          >
            {/* Top accent line */}
            <div style={{
              height: 3,
              background: "linear-gradient(90deg, var(--green), var(--blue))",
              opacity: 0.8,
            }} />

            {/* Header */}
            <div style={{
              padding: "24px 28px 0",
              display: "flex",
              flexDirection: "column",
              gap: 4,
            }}>
              <div style={{ fontSize: 10, letterSpacing: "0.25em", color: "var(--text-dim)", marginBottom: 2, fontFamily: "var(--font-mono)" }}>
                BUG ROUTER
              </div>
              <div style={{ display: "flex", gap: 0, marginBottom: 24, background: "var(--bg-elevated)", borderRadius: "var(--radius)", padding: 3 }}>
                <button
                  onClick={() => { setAuthMode("login"); setAuthError(""); }}
                  style={{
                    flex: 1,
                    padding: "8px 0",
                    background: authMode === "login" ? "var(--bg-surface)" : "transparent",
                    border: "none",
                    borderRadius: 4,
                    color: authMode === "login" ? "var(--text-bright)" : "var(--text-dim)",
                    fontFamily: "var(--font-mono)",
                    fontSize: 11,
                    fontWeight: 600,
                    letterSpacing: "0.1em",
                    cursor: "pointer",
                    transition: "all 0.2s",
                    boxShadow: authMode === "login" ? "var(--shadow-sm)" : "none",
                  }}
                >
                  LOGIN
                </button>
                <button
                  onClick={() => { setAuthMode("signup"); setAuthError(""); }}
                  style={{
                    flex: 1,
                    padding: "8px 0",
                    background: authMode === "signup" ? "var(--bg-surface)" : "transparent",
                    border: "none",
                    borderRadius: 4,
                    color: authMode === "signup" ? "var(--text-bright)" : "var(--text-dim)",
                    fontFamily: "var(--font-mono)",
                    fontSize: 11,
                    fontWeight: 600,
                    letterSpacing: "0.1em",
                    cursor: "pointer",
                    transition: "all 0.2s",
                    boxShadow: authMode === "signup" ? "var(--shadow-sm)" : "none",
                  }}
                >
                  SIGN UP
                </button>
              </div>
            </div>

            {/* Form */}
            <form onSubmit={handleAuth} style={{ padding: "0 28px 28px", display: "flex", flexDirection: "column", gap: 12 }}>
              {authMode === "signup" && (
                <>
                  <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
                    <label style={{ fontSize: 10, letterSpacing: "0.08em", color: "var(--text-dim)", fontWeight: 500 }}>FULL NAME</label>
                    <input
                      type="text"
                      placeholder="Jane Doe"
                      value={signupName}
                      onChange={(e) => setSignupName(e.target.value)}
                      required
                      autoFocus
                      style={{
                        width: "100%",
                        padding: "10px 14px",
                        background: "var(--bg-elevated)",
                        border: "1px solid var(--border-lit)",
                        borderRadius: 3,
                        color: "var(--text-bright)",
                        fontFamily: "var(--font-mono)",
                        fontSize: 12,
                        outline: "none",
                        transition: "border-color 0.2s",
                      }}
                    />
                  </div>
                  <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
                    <label style={{ fontSize: 10, letterSpacing: "0.08em", color: "var(--text-dim)", fontWeight: 500 }}>TENANT / COMPANY ID</label>
                    <input
                      type="text"
                      placeholder="acme-corp"
                      value={signupTenant}
                      onChange={(e) => setSignupTenant(e.target.value)}
                      required
                      style={{
                        width: "100%",
                        padding: "10px 14px",
                        background: "var(--bg-elevated)",
                        border: "1px solid var(--border-lit)",
                        borderRadius: 3,
                        color: "var(--text-bright)",
                        fontFamily: "var(--font-mono)",
                        fontSize: 12,
                        outline: "none",
                      }}
                    />
                  </div>
                </>
              )}
              <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
                <label style={{ fontSize: 10, letterSpacing: "0.08em", color: "var(--text-dim)", fontWeight: 500 }}>EMAIL</label>
                <input
                  type="email"
                  placeholder="you@company.com"
                  value={authEmail}
                  onChange={(e) => setAuthEmail(e.target.value)}
                  required
                  autoFocus={authMode === "login"}
                  style={{
                    width: "100%",
                    padding: "10px 14px",
                    background: "rgba(255,255,255,0.03)",
                    border: "1px solid var(--border-lit)",
                    borderRadius: 3,
                    color: "var(--text-bright)",
                    fontFamily: "var(--font-mono)",
                    fontSize: 12,
                    outline: "none",
                  }}
                />
              </div>
              <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
                <label style={{ fontSize: 10, letterSpacing: "0.08em", color: "var(--text-dim)", fontWeight: 500 }}>PASSWORD</label>
                <input
                  type="password"
                  placeholder="••••••••"
                  value={authPassword}
                  onChange={(e) => setAuthPassword(e.target.value)}
                  required
                  style={{
                    width: "100%",
                    padding: "10px 14px",
                    background: "rgba(255,255,255,0.03)",
                    border: "1px solid var(--border-lit)",
                    borderRadius: 3,
                    color: "var(--text-bright)",
                    fontFamily: "var(--font-mono)",
                    fontSize: 12,
                    outline: "none",
                  }}
                />
              </div>

              {authMode === "signup" && (
                <div style={{
                  padding: "8px 12px",
                  background: "rgba(84,160,255,0.06)",
                  border: "1px solid rgba(84,160,255,0.2)",
                  borderRadius: 3,
                  fontSize: 10,
                  color: "var(--blue)",
                  lineHeight: 1.6,
                }}>
                  ℹ New accounts are assigned <strong>intern</strong> role by default.
                  An admin can upgrade your role after sign-up.
                </div>
              )}

              {authError && (
                <div style={{
                  padding: "8px 12px",
                  background: "rgba(255,69,88,0.08)",
                  border: "1px solid rgba(255,69,88,0.3)",
                  borderRadius: 3,
                  color: "var(--red)",
                  fontSize: 11,
                  display: "flex",
                  alignItems: "center",
                  gap: 8,
                }}>
                  <span style={{ flexShrink: 0 }}>✗</span>
                  {authError}
                </div>
              )}

              <button
                type="submit"
                disabled={authLoading}
                style={{
                  marginTop: 6,
                  width: "100%",
                  padding: "12px 0",
                  background: authLoading
                    ? "var(--bg-elevated)"
                    : authMode === "login"
                      ? "var(--green)"
                      : "var(--blue)",
                  color: authLoading ? "var(--text-dim)" : "#fff",
                  border: "none",
                  borderRadius: "var(--radius)",
                  fontFamily: "var(--font-mono)",
                  fontSize: 12,
                  fontWeight: 600,
                  letterSpacing: "0.1em",
                  cursor: authLoading ? "not-allowed" : "pointer",
                  transition: "all 0.2s",
                  boxShadow: authLoading ? "none" : "var(--shadow-sm)",
                }}
              >
                {authLoading ? (
                  <span style={{ display: "flex", alignItems: "center", justifyContent: "center", gap: 8 }}>
                    <span style={{
                      display: "inline-block",
                      width: 10, height: 10,
                      border: "1.5px solid var(--text-dim)",
                      borderTopColor: "transparent",
                      borderRadius: "50%",
                      animation: "spin 0.7s linear infinite",
                    }} />
                    AUTHENTICATING…
                  </span>
                ) : authMode === "login" ? "LOGIN" : "CREATE ACCOUNT"}
              </button>

              {/* Quick demo hints */}
              {authMode === "login" && (
                <div style={{ fontSize: 9, color: "var(--text-dim)", textAlign: "center", lineHeight: 1.8 }}>
                  Demo accounts: admin@test.com · engineer@test.com · senior@test.com
                  <br />
                  <span style={{ opacity: 0.6 }}>password: <code style={{ color: "var(--amber)" }}>password</code></span>
                </div>
              )}
            </form>
          </div>
        </div>
      )}
      {/* ── Header ────────────────────────────────────────────────────────── */}
      <header
        style={{
          display: "flex",
          flexDirection: "column",
          gap: 12,
          paddingBottom: 12,
          borderBottom: "1px solid var(--border)",
        }}
      >
        {/* Top row: title + user info */}
        <div style={{ display: "flex", alignItems: "flex-start", justifyContent: "space-between", flexWrap: "wrap", gap: 12 }}>
          <div>
            <div
              style={{
                fontSize: 10,
                letterSpacing: "0.2em",
                color: "var(--text-dim)",
                marginBottom: 4,
                fontFamily: "var(--font-mono)",
                fontWeight: 500,
              }}
            >
              MCP GATEWAY
            </div>
            <h1
              style={{
                fontFamily: "var(--font-display)",
                fontSize: 24,
                fontWeight: 700,
                color: "var(--text-bright)",
                letterSpacing: "-0.01em",
                lineHeight: 1,
              }}
            >
              Bug Router
            </h1>
            <div
              style={{ fontSize: 11, color: "var(--text-dim)", marginTop: 6 }}
            >
              10-server orchestration gateway
            </div>
          </div>

          {/* User info */}
          {currentUser && (
            <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
              {/* Avatar + name + role */}
              <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                <div style={{
                  width: 28, height: 28, borderRadius: "50%",
                  background: `color-mix(in srgb, ${
                    currentUser.role === "admin" ? "var(--green)" :
                    currentUser.role === "senior" ? "var(--amber)" :
                    currentUser.role === "engineer" ? "var(--blue)" : "var(--text-dim)"
                  } 15%, transparent)`,
                  border: `1px solid ${
                    currentUser.role === "admin" ? "var(--green)" :
                    currentUser.role === "senior" ? "var(--amber)" :
                    currentUser.role === "engineer" ? "var(--blue)" : "var(--border-lit)"
                  }50`,
                  display: "flex", alignItems: "center", justifyContent: "center",
                  fontSize: 11, fontWeight: 700,
                  color: currentUser.role === "admin" ? "var(--green)" :
                         currentUser.role === "senior" ? "var(--amber)" :
                         currentUser.role === "engineer" ? "var(--blue)" : "var(--text-dim)",
                }}>
                  {(currentUser.name || currentUser.email).charAt(0).toUpperCase()}
                </div>
                <div style={{ display: "flex", flexDirection: "column", gap: 1 }}>
                  <span style={{ fontSize: 11, color: "var(--text-bright)", fontFamily: "var(--font-mono)", lineHeight: 1 }}>
                    {currentUser.name || currentUser.email}
                  </span>
                  <span style={{ fontSize: 9, color: "var(--text-dim)", lineHeight: 1 }}>
                    {currentUser.role.toUpperCase()} · {currentUser.tenant_id}
                  </span>
                </div>
              </div>

              {/* Actions */}
              <button
                onClick={() => setTheme((t) => t === "dark" ? "light" : "dark")}
                title={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}
                style={{
                  fontSize: 14,
                  background: "var(--bg-elevated)",
                  border: "1px solid var(--border)",
                  color: "var(--text)",
                  width: 32, height: 32,
                  borderRadius: "50%",
                  cursor: "pointer",
                  display: "flex", alignItems: "center", justifyContent: "center",
                  transition: "all 0.2s",
                }}
              >
                {theme === "dark" ? "\u2600" : "\u263E"}
              </button>
              {currentUser.role === "admin" && (
                <a
                  href="/admin"
                  style={{
                    fontSize: 9,
                    color: "var(--green)",
                    background: "rgba(0,255,163,0.07)",
                    border: "1px solid var(--green)",
                    padding: "4px 12px",
                    borderRadius: 2,
                    letterSpacing: "0.1em",
                    textDecoration: "none",
                    transition: "all 0.15s",
                    fontFamily: "var(--font-mono)",
                  }}
                >
                  ADMIN
                </a>
              )}
              <button
                onClick={handleLogout}
                style={{
                  fontSize: 9,
                  color: "var(--text-dim)",
                  background: "none",
                  border: "1px solid var(--border)",
                  padding: "4px 12px",
                  cursor: "pointer",
                  borderRadius: 2,
                  letterSpacing: "0.1em",
                  transition: "all 0.15s",
                  fontFamily: "var(--font-mono)",
                }}
              >
                LOGOUT
              </button>
            </div>
          )}
        </div>

        {/* Bottom row: Service status pills */}
        <div style={{ display: "flex", gap: 5, flexWrap: "wrap" }}>
          {[
            { label: "JIRA",     port: "8081", color: "var(--blue)" },
            { label: "SLACK",    port: "8082", color: "var(--green)" },
            { label: "GITHUB",   port: "8083", color: "var(--amber)" },
            { label: "SHEETS",   port: "8084", color: "var(--green)" },
            { label: "NOTION",   port: "8085", color: "var(--purple)" },
            { label: "TEAMS",    port: "8086", color: "#54aaff" },
            { label: "CAL",      port: "8087", color: "#ff6b9d" },
            { label: "GMAIL",    port: "8088", color: "var(--red)" },
            { label: "DISCORD",  port: "8089", color: "#b06bff" },
            { label: "WORKDAY",  port: "8090", color: "#4ecdc4" },
            { label: "BACKEND",  port: "8000", color: "var(--green)" },
          ].map((s) => (
            <div
              key={s.label}
              style={{
                fontSize: 8,
                letterSpacing: "0.1em",
                color: s.color,
                border: `1px solid ${s.color}40`,
                background: `color-mix(in srgb, ${s.color} 5%, transparent)`,
                padding: "3px 8px",
                borderRadius: 2,
                display: "flex",
                alignItems: "center",
                gap: 5,
              }}
            >
              <span
                style={{
                  width: 4,
                  height: 4,
                  borderRadius: "50%",
                  background: s.color,
                  display: "inline-block",
                  boxShadow: `0 0 6px ${s.color}`,
                }}
              />
              {s.label}
            </div>
          ))}
        </div>
      </header>

      {/* ── Command Input ──────────────────────────────────────────────────── */}
      <div className="panel">
        <div className="panel-header">
          <div className={`dot ${isRunning ? "amber" : "green"}`} />
          NATURAL LANGUAGE COMMAND
        </div>

        <div style={{ padding: "14px 16px" }}>
          <div
            style={{
              display: "flex",
              alignItems: "center",
              gap: 12,
              border: "1px solid var(--border-lit)",
              background: "var(--bg)",
              borderRadius: 2,
              padding: "10px 14px",
              marginBottom: 10,
            }}
          >
            <span style={{ color: "var(--green)", fontSize: 13, flexShrink: 0, fontFamily: "var(--font-mono)" }}>
              $
            </span>
            <input
              style={{
                flex: 1,
                background: "transparent",
                border: "none",
                outline: "none",
                color: "var(--text-bright)",
                fontFamily: "var(--font-mono)",
                fontSize: 13,
                caretColor: "var(--green)",
              }}
              placeholder="Type a natural language command…"
              value={command}
              onChange={(e) => setCommand(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && handleExecute()}
              disabled={isRunning}
            />
            <span className={isRunning ? "" : "blink"} style={{ color: "var(--green)", fontSize: 14 }}>
              ▋
            </span>
          </div>

          {/* Preset commands toggle */}
          <div style={{ marginBottom: 12 }}>
            <button
              onClick={() => setShowPresets((p) => !p)}
              style={{
                fontSize: 9,
                letterSpacing: "0.12em",
                color: "var(--text-dim)",
                background: "transparent",
                border: "1px solid var(--border)",
                padding: "5px 12px",
                borderRadius: 2,
                cursor: "pointer",
                fontFamily: "var(--font-mono)",
                transition: "all 0.15s",
                marginBottom: showPresets ? 10 : 0,
                display: "flex",
                alignItems: "center",
                gap: 6,
              }}
            >
              <span style={{ transform: showPresets ? "rotate(90deg)" : "rotate(0deg)", transition: "transform 0.15s", display: "inline-block" }}>
                ▸
              </span>
              PRESET COMMANDS ({PRESETS.length})
            </button>

            {showPresets && (
              <div style={{ display: "flex", flexDirection: "column", gap: 8, animation: "fade-up 0.2s ease-out" }}>
                {PRESET_GROUPS.map((group) => (
                  <div key={group.label} style={{ display: "flex", alignItems: "flex-start", gap: 8 }}>
                    <span
                      style={{
                        fontSize: 9,
                        letterSpacing: "0.1em",
                        color: group.color,
                        border: `1px solid ${group.color}`,
                        padding: "3px 8px",
                        borderRadius: 2,
                        flexShrink: 0,
                        marginTop: 1,
                        whiteSpace: "nowrap",
                        fontFamily: "var(--font-mono)",
                      }}
                    >
                      {group.label}
                    </span>
                    <div style={{ display: "flex", flexWrap: "wrap", gap: 5 }}>
                      {group.presets.map((p, i) => (
                        <button
                          key={i}
                          onClick={() => { setCommand(p); setShowPresets(false); }}
                          disabled={isRunning}
                          style={{
                            fontSize: 10,
                            color: command === p ? group.color : "var(--text-dim)",
                            border: `1px solid ${command === p ? group.color : "var(--border)"}`,
                            background: command === p ? `color-mix(in srgb, ${group.color} 10%, transparent)` : "transparent",
                            padding: "3px 10px",
                            borderRadius: 2,
                            cursor: isRunning ? "not-allowed" : "pointer",
                            fontFamily: "var(--font-mono)",
                            transition: "all 0.15s",
                            textAlign: "left",
                            maxWidth: 380,
                            overflow: "hidden",
                            textOverflow: "ellipsis",
                            whiteSpace: "nowrap",
                          }}
                          title={p}
                        >
                          {p.length > 52 ? p.slice(0, 52) + "…" : p}
                        </button>
                      ))}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>

          <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
            <button
              onClick={handleExecute}
              disabled={isRunning || !command.trim()}
              style={{
                background: isRunning ? "transparent" : "var(--green)",
                color: isRunning ? "var(--amber)" : "var(--bg)",
                border: `1px solid ${isRunning ? "var(--amber)" : "var(--green)"}`,
                padding: "10px 32px",
                fontFamily: "var(--font-mono)",
                fontSize: 12,
                fontWeight: 700,
                letterSpacing: "0.12em",
                cursor: isRunning || !command.trim() ? "not-allowed" : "pointer",
                borderRadius: "var(--radius)",
                transition: "all 0.15s",
                animation: isRunning ? "pulse-amber 1.4s ease-in-out infinite" : undefined,
                opacity: !command.trim() && !isRunning ? 0.5 : 1,
              }}
            >
              {isRunning ? "EXECUTING…" : "EXECUTE"}
            </button>
            {isDone && !isRunning && (
              <button
                onClick={() => {
                  setLogs([]);
                  setDag(null);
                  setStepStatuses({});
                  setIsDone(false);
                  setHealedStepIds(new Set());
                }}
                style={{
                  background: "transparent",
                  color: "var(--text-dim)",
                  border: "1px solid var(--border)",
                  padding: "10px 20px",
                  fontFamily: "var(--font-mono)",
                  fontSize: 11,
                  letterSpacing: "0.1em",
                  cursor: "pointer",
                  borderRadius: "var(--radius)",
                  transition: "all 0.15s",
                }}
              >
                CLEAR
              </button>
            )}
          </div>
        </div>
      </div>

      {/* ── Main Content: DAG + Terminal ───────────────────────────────────── */}
      <div
        className="grid-two-col"
        style={{
          flex: 1,
          display: "grid",
          gridTemplateColumns: "1fr 1fr",
          gap: 14,
          minHeight: 460,
        }}
      >
        {/* ── Left: DAG Viewer ────────────────────────────────────────────── */}
        <div
          className="panel"
          style={{ display: "flex", flexDirection: "column", overflow: "hidden" }}
        >
          <div className="panel-header">
            <div className={`dot ${dagDotClass}`} />
            EXECUTION PLAN · LLM-GENERATED DAG
            {dag && (
              <span
                style={{
                  marginLeft: "auto",
                  fontSize: 9,
                  color: "var(--green)",
                  border: "1px solid var(--green)",
                  padding: "1px 8px",
                  borderRadius: 2,
                }}
              >
                {dag.steps.length} STEP{dag.steps.length !== 1 ? "S" : ""}
              </span>
            )}
          </div>
          <DagFlowchart dag={dag} statuses={stepStatuses} healedStepIds={healedStepIds} />
        </div>

        {/* ── Right: Terminal ──────────────────────────────────────────────── */}
        <div
          className="panel"
          style={{
            display: "flex",
            flexDirection: "column",
            overflow: "hidden",
            background: "var(--terminal-bg)",
          }}
        >
          <div className="panel-header" style={{ background: "var(--terminal-bg)" }}>
            <div className={`dot ${logDotClass}`} />
            LIVE EXECUTION LOGS
            {isDone && (
              <span
                style={{
                  marginLeft: "auto",
                  fontSize: 9,
                  color: "var(--green)",
                  fontWeight: 700,
                }}
              >
                WORKFLOW COMPLETE ✓
              </span>
            )}
          </div>
          <Terminal logs={logs} isRunning={isRunning} endRef={logsEndRef} />
        </div>
      </div>

      {/* ── Footer ────────────────────────────────────────────────────────── */}
      <footer
        style={{
          borderTop: "1px solid var(--border)",
          paddingTop: 12,
          display: "flex",
          justifyContent: "space-between",
          flexWrap: "wrap",
          gap: 8,
          fontSize: 10,
          color: "var(--text-dim)",
          letterSpacing: "0.05em",
          fontFamily: "var(--font-mono)",
        }}
      >
        <span>Agentic MCP Gateway v0.5</span>
        <span style={{ opacity: 0.6 }}>10-server orchestration with RBAC + HITL + self-healing</span>
      </footer>
    </div>
  );
}
