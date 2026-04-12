"use client";

import { useEffect, useState, useCallback } from "react";


// ── Types ──────────────────────────────────────────────────────────────────────
interface AdminUser {
  id: string;
  name: string;
  email: string;
  role: string;
  tenant_id: string;
  created_at: string;
}

interface RbacAuditEntry {
  id: number;
  user_id: string;
  role: string;
  tool: string;
  allowed: number;
  ts: string;
}

interface LoginAuditEntry {
  id: number;
  email: string;
  success: number;
  ip: string | null;
  ts: string;
}

type TabId = "users" | "rbac" | "logins";

// ── Role config ────────────────────────────────────────────────────────────────
const ROLES = ["intern", "engineer", "senior", "admin"] as const;

const ROLE_STYLE: Record<string, { color: string; bg: string; border: string }> = {
  intern:   { color: "var(--text-dim)",  bg: "rgba(74,112,144,0.12)",  border: "rgba(74,112,144,0.4)"  },
  engineer: { color: "#54a0ff",  bg: "rgba(84,160,255,0.12)",  border: "rgba(84,160,255,0.4)"  },
  senior:   { color: "var(--amber)",  bg: "rgba(255,163,64,0.12)",  border: "rgba(255,163,64,0.4)"  },
  admin:    { color: "var(--green)",  bg: "rgba(0,255,163,0.12)",   border: "rgba(0,255,163,0.4)"   },
};

function RoleBadge({ role }: { role: string }) {
  const s = ROLE_STYLE[role] ?? ROLE_STYLE.intern;
  return (
    <span style={{
      fontSize: 9, fontWeight: 700, letterSpacing: "0.15em",
      color: s.color, background: s.bg, border: `1px solid ${s.border}`,
      padding: "2px 10px", borderRadius: 2,
    }}>
      {role.toUpperCase()}
    </span>
  );
}

// ── Timestamp formatter ────────────────────────────────────────────────────────
function Ts({ ts }: { ts: string }) {
  const d = new Date(ts);
  return (
    <span style={{ fontSize: 10, color: "var(--text-dim)", fontFamily: "var(--font-mono)" }}>
      {d.toLocaleDateString()} {d.toLocaleTimeString()}
    </span>
  );
}

// ── Mini stat card ─────────────────────────────────────────────────────────────
function StatCard({ label, value, color }: { label: string; value: number | string; color: string }) {
  return (
    <div style={{
      background: "linear-gradient(135deg, #0b1623 0%, #060c14 100%)",
      border: `1px solid ${color}30`,
      borderRadius: 4,
      padding: "16px 20px",
      display: "flex",
      flexDirection: "column",
      gap: 4,
      flex: 1,
      minWidth: 120,
      boxShadow: `0 0 20px ${color}10`,
    }}>
      <span style={{ fontSize: 9, letterSpacing: "0.2em", color: "var(--text-dim)" }}>{label}</span>
      <span style={{ fontSize: 28, fontWeight: 800, color, fontFamily: "var(--font-display)", lineHeight: 1 }}>
        {value}
      </span>
    </div>
  );
}

// ── Main Page ──────────────────────────────────────────────────────────────────
export default function AdminPage() {
  const apiUrl = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

  // Auth state
  const [token, setToken] = useState("");
  const [adminEmail, setAdminEmail] = useState("");
  const [adminPassword, setAdminPassword] = useState("");
  const [loginError, setLoginError] = useState("");
  const [loginLoading, setLoginLoading] = useState(false);
  const [adminName, setAdminName] = useState("");

  // Data state
  const [users, setUsers] = useState<AdminUser[]>([]);
  const [rbacLog, setRbacLog] = useState<RbacAuditEntry[]>([]);
  const [loginLog, setLoginLog] = useState<LoginAuditEntry[]>([]);
  const [loading, setLoading] = useState(false);
  const [activeTab, setActiveTab] = useState<TabId>("users");
  const [theme, setTheme] = useState<"dark" | "light">("dark");

  useEffect(() => {
    // Read theme from document if already set by main page
    const current = document.documentElement.getAttribute("data-theme");
    if (current === "light" || current === "dark") setTheme(current);
  }, []);

  useEffect(() => {
    document.documentElement.setAttribute("data-theme", theme);
  }, [theme]);

  // Role update state
  const [updatingRole, setUpdatingRole] = useState<string | null>(null); // user id being updated
  const [roleMsg, setRoleMsg] = useState<{ id: string; msg: string; ok: boolean } | null>(null);

  // ── Fetch data ───────────────────────────────────────────────────────────────
  const fetchAll = useCallback(async (tok: string) => {
    setLoading(true);
    try {
      const [uRes, rRes, lRes] = await Promise.all([
        fetch(`${apiUrl}/admin/users`, { headers: { Authorization: `Bearer ${tok}` } }),
        fetch(`${apiUrl}/audit/rbac?limit=200`, { headers: { Authorization: `Bearer ${tok}` } }),
        fetch(`${apiUrl}/audit/logins?limit=200`, { headers: { Authorization: `Bearer ${tok}` } }),
      ]);
      if (uRes.ok) setUsers((await uRes.json()).users);
      if (rRes.ok) setRbacLog((await rRes.json()).rbac_audit);
      if (lRes.ok) setLoginLog((await lRes.json()).login_audit);
    } finally {
      setLoading(false);
    }
  }, [apiUrl]);

  // ── Admin login ──────────────────────────────────────────────────────────────
  async function handleLogin(e: React.FormEvent) {
    e.preventDefault();
    setLoginError("");
    setLoginLoading(true);
    try {
      const res = await fetch(`${apiUrl}/auth/login`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email: adminEmail, password: adminPassword }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Login failed");
      if (data.role !== "admin") throw new Error("Access denied — admin role required");
      setToken(data.access_token);
      // Fetch full name
      const meRes = await fetch(`${apiUrl}/auth/me`, {
        headers: { Authorization: `Bearer ${data.access_token}` },
      });
      if (meRes.ok) {
        const me = await meRes.json();
        setAdminName(me.name || me.email);
      }
      await fetchAll(data.access_token);
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : String(err);
      if (msg.includes("Failed to fetch") || msg.includes("NetworkError")) {
        setLoginError("Cannot reach server — is the backend running?");
      } else {
        setLoginError(msg);
      }
    } finally {
      setLoginLoading(false);
    }
  }

  // ── Update role ──────────────────────────────────────────────────────────────
  async function handleRoleChange(userId: string, newRole: string) {
    setUpdatingRole(userId);
    setRoleMsg(null);
    try {
      const res = await fetch(`${apiUrl}/admin/users/${userId}/role`, {
        method: "PATCH",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({ role: newRole }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Update failed");
      setUsers((prev) =>
        prev.map((u) => (u.id === userId ? { ...u, role: newRole } : u))
      );
      setRoleMsg({ id: userId, msg: `Role updated to ${newRole}`, ok: true });
    } catch (err: unknown) {
      setRoleMsg({ id: userId, msg: err instanceof Error ? err.message : String(err), ok: false });
    } finally {
      setUpdatingRole(null);
      setTimeout(() => setRoleMsg(null), 3000);
    }
  }

  // ── Stats ────────────────────────────────────────────────────────────────────
  const totalUsers   = users.length;
  const roleCount    = ROLES.reduce((acc, r) => ({ ...acc, [r]: users.filter((u) => u.role === r).length }), {} as Record<string, number>);
  const rbacBlocks   = rbacLog.filter((e) => !e.allowed).length;
  const loginFails   = loginLog.filter((e) => !e.success).length;

  // ── Not logged in ─────────────────────────────────────────────────────────────
  if (!token) {
    return (
      <div style={{
        minHeight: "100vh",
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        padding: 16,
        background: "var(--bg)",
      }}>
        {/* Background grid */}
        <div style={{
          position: "fixed", inset: 0, opacity: 0.03,
          backgroundImage: "linear-gradient(var(--border-lit) 1px, transparent 1px), linear-gradient(90deg, var(--border-lit) 1px, transparent 1px)",
          backgroundSize: "40px 40px",
          pointerEvents: "none",
        }} />

        <div style={{
          width: "min(420px, 95vw)",
          background: "linear-gradient(145deg, #0d1f35, #0b1623 60%, #060c14)",
          border: "1px solid var(--border-lit)",
          borderRadius: 6,
          overflow: "hidden",
          boxShadow: "0 0 80px rgba(0,255,163,0.06), 0 0 160px rgba(84,160,255,0.04)",
          animation: "fade-up 0.35s ease-out",
        }}>
          {/* Gradient top line */}
          <div style={{
            height: 2,
            background: "linear-gradient(90deg, transparent, #00ffa3 30%, #ffa340 70%, transparent)",
          }} />

          <div style={{ padding: "28px 28px 32px" }}>
            {/* Header */}
            <div style={{ marginBottom: 28 }}>
              <div style={{ fontSize: 9, letterSpacing: "0.4em", color: "var(--green)", marginBottom: 8 }}>
                BUG ROUTER · ADMIN CONSOLE
              </div>
              <div style={{ fontSize: 22, fontWeight: 800, color: "var(--text-bright)", fontFamily: "var(--font-display)", lineHeight: 1.1 }}>
                ADMIN ACCESS
              </div>
              <div style={{ fontSize: 10, color: "var(--text-dim)", marginTop: 6 }}>
                Restricted to <span style={{ color: "var(--green)" }}>admin</span> role only
              </div>
            </div>

            <form onSubmit={handleLogin} style={{ display: "flex", flexDirection: "column", gap: 14 }}>
              <div style={{ display: "flex", flexDirection: "column", gap: 5 }}>
                <label style={{ fontSize: 9, letterSpacing: "0.2em", color: "var(--text-dim)" }}>EMAIL ADDRESS</label>
                <input
                  type="email"
                  value={adminEmail}
                  onChange={(e) => setAdminEmail(e.target.value)}
                  placeholder="admin@company.com"
                  required
                  autoFocus
                  style={{
                    padding: "11px 14px",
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

              <div style={{ display: "flex", flexDirection: "column", gap: 5 }}>
                <label style={{ fontSize: 9, letterSpacing: "0.2em", color: "var(--text-dim)" }}>PASSWORD</label>
                <input
                  type="password"
                  value={adminPassword}
                  onChange={(e) => setAdminPassword(e.target.value)}
                  placeholder="••••••••"
                  required
                  style={{
                    padding: "11px 14px",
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

              {loginError && (
                <div style={{
                  padding: "9px 12px",
                  background: "rgba(255,69,88,0.08)",
                  border: "1px solid rgba(255,69,88,0.3)",
                  borderRadius: 3,
                  color: "var(--red)",
                  fontSize: 11,
                  display: "flex",
                  alignItems: "center",
                  gap: 8,
                }}>
                  <span>✗</span> {loginError}
                </div>
              )}

              <button
                type="submit"
                disabled={loginLoading}
                style={{
                  marginTop: 4,
                  padding: "12px 0",
                  background: loginLoading
                    ? "transparent"
                    : "linear-gradient(90deg, #00cc82, #00ffa3)",
                  color: loginLoading ? "#4a7090" : "#060c14",
                  border: `1px solid ${loginLoading ? "var(--border)" : "#00ffa3"}`,
                  borderRadius: 3,
                  fontFamily: "var(--font-mono)",
                  fontSize: 12,
                  fontWeight: 700,
                  letterSpacing: "0.15em",
                  cursor: loginLoading ? "not-allowed" : "pointer",
                  transition: "all 0.2s",
                }}
              >
                {loginLoading ? (
                  <span style={{ display: "flex", alignItems: "center", justifyContent: "center", gap: 8 }}>
                    <span style={{
                      display: "inline-block", width: 10, height: 10,
                      border: "1.5px solid #4a7090", borderTopColor: "transparent",
                      borderRadius: "50%", animation: "spin 0.7s linear infinite",
                    }} />
                    AUTHENTICATING…
                  </span>
                ) : "ENTER ADMIN CONSOLE →"}
              </button>

              <div style={{ fontSize: 9, color: "var(--text-dim)", textAlign: "center", lineHeight: 1.8 }}>
                Demo: <span style={{ color: "var(--amber)" }}>admin@test.com</span> / <code style={{ color: "var(--amber)" }}>password</code>
              </div>
            </form>
          </div>
        </div>
      </div>
    );
  }

  // ── Admin Dashboard ───────────────────────────────────────────────────────────
  const TABS: { id: TabId; label: string; count?: number }[] = [
    { id: "users",  label: "USER MANAGEMENT", count: totalUsers },
    { id: "rbac",   label: "RBAC AUDIT",      count: rbacLog.length },
    { id: "logins", label: "LOGIN AUDIT",     count: loginLog.length },
  ];

  return (
    <div style={{
      minHeight: "100vh",
      display: "flex",
      flexDirection: "column",
      padding: "16px 20px",
      gap: 16,
      maxWidth: 1400,
      margin: "0 auto",
    }}>
      {/* Background grid */}
      <div style={{
        position: "fixed", inset: 0, opacity: 0.025,
        backgroundImage: "linear-gradient(var(--border-lit) 1px, transparent 1px), linear-gradient(90deg, var(--border-lit) 1px, transparent 1px)",
        backgroundSize: "40px 40px",
        pointerEvents: "none",
        zIndex: 0,
      }} />

      {/* ── Header ─────────────────────────────────────────────────────────── */}
      <header style={{
        display: "flex",
        alignItems: "center",
        justifyContent: "space-between",
        paddingBottom: 14,
        borderBottom: "1px solid var(--border)",
        position: "relative",
        zIndex: 1,
        flexWrap: "wrap",
        gap: 12,
      }}>
        <div>
          <div style={{ fontSize: 9, letterSpacing: "0.4em", color: "var(--green)", marginBottom: 4 }}>
            BUG ROUTER · ADMIN CONSOLE
          </div>
          <h1 style={{
            fontFamily: "var(--font-display)",
            fontSize: 22,
            fontWeight: 800,
            color: "var(--text-bright)",
            letterSpacing: "0.05em",
            lineHeight: 1,
          }}>
            ADMIN DASHBOARD
          </h1>
        </div>

        <div style={{ display: "flex", alignItems: "center", gap: 14 }}>
          {/* Theme toggle */}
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
          {/* Back to main */}
          <a
            href="/"
            style={{
              padding: "6px 14px",
              background: "transparent",
              border: "1px solid var(--border-lit)",
              color: "var(--text)",
              borderRadius: 2,
              fontFamily: "var(--font-mono)",
              fontSize: 9,
              letterSpacing: "0.15em",
              cursor: "pointer",
              transition: "all 0.15s",
              textDecoration: "none",
            }}
          >
            ← BACK TO GATEWAY
          </a>
          {/* Refresh */}
          <button
            onClick={() => fetchAll(token)}
            disabled={loading}
            style={{
              padding: "6px 14px",
              background: "transparent",
              border: "1px solid var(--border-lit)",
              color: loading ? "#4a7090" : "#b8d4e8",
              borderRadius: 2,
              fontFamily: "var(--font-mono)",
              fontSize: 9,
              letterSpacing: "0.15em",
              cursor: loading ? "not-allowed" : "pointer",
              transition: "all 0.15s",
            }}
          >
            {loading ? "⟳ LOADING…" : "⟳ REFRESH"}
          </button>

          {/* Admin badge */}
          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <div style={{
              width: 28, height: 28, borderRadius: "50%",
              background: "rgba(0,255,163,0.1)",
              border: "1px solid rgba(0,255,163,0.4)",
              display: "flex", alignItems: "center", justifyContent: "center",
              fontSize: 11, color: "var(--green)", fontWeight: 700,
            }}>
              {adminName.charAt(0).toUpperCase() || "A"}
            </div>
            <div>
              <div style={{ fontSize: 10, color: "var(--text-bright)", fontFamily: "var(--font-mono)" }}>{adminName}</div>
              <RoleBadge role="admin" />
            </div>
          </div>

          {/* Logout */}
          <button
            onClick={() => { setToken(""); setAdminEmail(""); setAdminPassword(""); }}
            style={{
              padding: "6px 14px",
              background: "rgba(255,69,88,0.06)",
              border: "1px solid rgba(255,69,88,0.3)",
              color: "var(--red)",
              borderRadius: 2,
              fontFamily: "var(--font-mono)",
              fontSize: 9,
              letterSpacing: "0.15em",
              cursor: "pointer",
              transition: "all 0.15s",
            }}
          >
            LOGOUT
          </button>
        </div>
      </header>

      {/* ── Stat cards ─────────────────────────────────────────────────────── */}
      <div style={{
        display: "flex",
        gap: 12,
        flexWrap: "wrap",
        position: "relative",
        zIndex: 1,
      }}>
        <StatCard label="TOTAL USERS"    value={totalUsers}          color="#54a0ff" />
        <StatCard label="INTERNS"        value={roleCount.intern ?? 0}   color="#4a7090" />
        <StatCard label="ENGINEERS"      value={roleCount.engineer ?? 0} color="#54a0ff" />
        <StatCard label="SENIORS"        value={roleCount.senior ?? 0}   color="#ffa340" />
        <StatCard label="ADMINS"         value={roleCount.admin ?? 0}    color="#00ffa3" />
        <StatCard label="RBAC BLOCKS"    value={rbacBlocks}          color="#ff4558" />
        <StatCard label="FAILED LOGINS"  value={loginFails}          color="#ff7a30" />
      </div>

      {/* ── Tabs ───────────────────────────────────────────────────────────── */}
      <div style={{
        display: "flex",
        gap: 0,
        borderBottom: "1px solid var(--border)",
        position: "relative",
        zIndex: 1,
      }}>
        {TABS.map((tab) => {
          const active = activeTab === tab.id;
          return (
            <button
              key={tab.id}
              onClick={() => setActiveTab(tab.id)}
              style={{
                padding: "10px 20px",
                background: active ? "rgba(0,255,163,0.06)" : "transparent",
                border: "none",
                borderBottom: active ? "2px solid #00ffa3" : "2px solid transparent",
                color: active ? "#00ffa3" : "#4a7090",
                fontFamily: "var(--font-mono)",
                fontSize: 10,
                fontWeight: 700,
                letterSpacing: "0.15em",
                cursor: "pointer",
                transition: "all 0.15s",
                display: "flex",
                alignItems: "center",
                gap: 8,
              }}
            >
              {tab.label}
              {tab.count !== undefined && (
                <span style={{
                  fontSize: 9,
                  background: active ? "rgba(0,255,163,0.15)" : "rgba(74,112,144,0.15)",
                  color: active ? "#00ffa3" : "#4a7090",
                  padding: "1px 7px",
                  borderRadius: 10,
                }}>
                  {tab.count}
                </span>
              )}
            </button>
          );
        })}
      </div>

      {/* ── Tab content ────────────────────────────────────────────────────── */}
      <div style={{ flex: 1, position: "relative", zIndex: 1 }}>

        {/* ── Users Table ─────────────────────────────────────────────────── */}
        {activeTab === "users" && (
          <div style={{
            background: "#0b1623",
            border: "1px solid var(--border)",
            borderRadius: 4,
            overflow: "hidden",
          }}>
            {/* Table header */}
            <div style={{
              display: "grid",
              gridTemplateColumns: "1fr 1.4fr 110px 120px 160px 180px",
              gap: 0,
              padding: "10px 20px",
              borderBottom: "1px solid var(--border)",
              background: "#0d1f35",
            }}>
              {["NAME", "EMAIL", "ROLE", "TENANT", "JOINED", "CHANGE ROLE"].map((h) => (
                <div key={h} style={{ fontSize: 9, letterSpacing: "0.2em", color: "var(--text-dim)", fontWeight: 700 }}>{h}</div>
              ))}
            </div>

            {users.length === 0 && !loading && (
              <div style={{ padding: "40px 20px", textAlign: "center", color: "var(--text-dim)", fontSize: 11 }}>
                No users found.
              </div>
            )}

            {users.map((user, i) => (
              <div
                key={user.id}
                style={{
                  display: "grid",
                  gridTemplateColumns: "1fr 1.4fr 110px 120px 160px 180px",
                  gap: 0,
                  padding: "14px 20px",
                  borderBottom: i < users.length - 1 ? "1px solid var(--border)" : "none",
                  background: i % 2 === 0 ? "transparent" : "rgba(255,255,255,0.01)",
                  alignItems: "center",
                  transition: "background 0.15s",
                }}
              >
                {/* Name */}
                <div>
                  <div style={{ fontSize: 12, color: "var(--text-bright)", fontWeight: 600 }}>{user.name || "—"}</div>
                  <div style={{ fontSize: 9, color: "var(--text-dim)", fontFamily: "var(--font-mono)", marginTop: 2 }}>
                    {user.id}
                  </div>
                </div>

                {/* Email */}
                <div style={{ fontSize: 11, color: "var(--text)", fontFamily: "var(--font-mono)" }}>
                  {user.email}
                </div>

                {/* Role */}
                <div>
                  <RoleBadge role={user.role} />
                </div>

                {/* Tenant */}
                <div style={{ fontSize: 10, color: "var(--text-dim)", fontFamily: "var(--font-mono)" }}>
                  {user.tenant_id}
                </div>

                {/* Joined */}
                <Ts ts={user.created_at} />

                {/* Role selector */}
                <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                  <select
                    value={user.role}
                    onChange={(e) => handleRoleChange(user.id, e.target.value)}
                    disabled={updatingRole === user.id}
                    style={{
                      flex: 1,
                      padding: "5px 8px",
                      background: "#060c14",
                      border: "1px solid var(--border-lit)",
                      borderRadius: 2,
                      color: ROLE_STYLE[user.role]?.color ?? "#b8d4e8",
                      fontFamily: "var(--font-mono)",
                      fontSize: 10,
                      cursor: updatingRole === user.id ? "not-allowed" : "pointer",
                      outline: "none",
                    }}
                  >
                    {ROLES.map((r) => (
                      <option key={r} value={r}>{r}</option>
                    ))}
                  </select>

                  {updatingRole === user.id && (
                    <span style={{
                      display: "inline-block", width: 10, height: 10, flexShrink: 0,
                      border: "1.5px solid #4a7090", borderTopColor: "#00ffa3",
                      borderRadius: "50%", animation: "spin 0.7s linear infinite",
                    }} />
                  )}
                </div>

                {/* Flash message */}
                {roleMsg?.id === user.id && (
                  <div style={{
                    gridColumn: "1 / -1",
                    marginTop: 6,
                    fontSize: 10,
                    color: roleMsg.ok ? "#00ffa3" : "#ff4558",
                    display: "flex",
                    alignItems: "center",
                    gap: 6,
                  }}>
                    {roleMsg.ok ? "✓" : "✗"} {roleMsg.msg}
                    {roleMsg.ok && (
                      <span style={{ color: "var(--text-dim)" }}>
                        — user must <strong style={{ color: "var(--amber)" }}>log out and log back in</strong> for role to take effect
                      </span>
                    )}
                  </div>
                )}
              </div>
            ))}
          </div>
        )}

        {/* ── RBAC Audit Table ─────────────────────────────────────────────── */}
        {activeTab === "rbac" && (
          <div style={{
            background: "#0b1623",
            border: "1px solid var(--border)",
            borderRadius: 4,
            overflow: "hidden",
          }}>
            <div style={{
              display: "grid",
              gridTemplateColumns: "50px 160px 90px 180px 80px 180px",
              padding: "10px 20px",
              borderBottom: "1px solid var(--border)",
              background: "#0d1f35",
            }}>
              {["ID", "USER ID", "ROLE", "TOOL", "ALLOWED", "TIMESTAMP"].map((h) => (
                <div key={h} style={{ fontSize: 9, letterSpacing: "0.2em", color: "var(--text-dim)", fontWeight: 700 }}>{h}</div>
              ))}
            </div>

            {rbacLog.length === 0 && !loading && (
              <div style={{ padding: "40px 20px", textAlign: "center", color: "var(--text-dim)", fontSize: 11 }}>
                No RBAC events yet.
              </div>
            )}

            <div style={{ maxHeight: "60vh", overflowY: "auto" }}>
              {rbacLog.map((entry, i) => (
                <div
                  key={entry.id}
                  style={{
                    display: "grid",
                    gridTemplateColumns: "50px 160px 90px 180px 80px 180px",
                    padding: "10px 20px",
                    borderBottom: i < rbacLog.length - 1 ? "1px solid var(--border)" : "none",
                    background: !entry.allowed
                      ? "rgba(255,69,88,0.04)"
                      : i % 2 === 0 ? "transparent" : "rgba(255,255,255,0.008)",
                    alignItems: "center",
                    animation: "slide-in 0.15s ease-out",
                  }}
                >
                  <div style={{ fontSize: 10, color: "var(--text-dim)" }}>#{entry.id}</div>
                  <div style={{ fontSize: 9, color: "var(--text)", fontFamily: "var(--font-mono)", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                    {entry.user_id}
                  </div>
                  <RoleBadge role={entry.role} />
                  <div style={{ fontSize: 10, color: "#54a0ff", fontFamily: "var(--font-mono)" }}>
                    {entry.tool}
                  </div>
                  <div>
                    {entry.allowed ? (
                      <span style={{ fontSize: 10, color: "var(--green)", fontWeight: 700 }}>✓ ALLOW</span>
                    ) : (
                      <span style={{ fontSize: 10, color: "var(--red)", fontWeight: 700 }}>✗ BLOCK</span>
                    )}
                  </div>
                  <Ts ts={entry.ts} />
                </div>
              ))}
            </div>
          </div>
        )}

        {/* ── Login Audit Table ────────────────────────────────────────────── */}
        {activeTab === "logins" && (
          <div style={{
            background: "#0b1623",
            border: "1px solid var(--border)",
            borderRadius: 4,
            overflow: "hidden",
          }}>
            <div style={{
              display: "grid",
              gridTemplateColumns: "50px 220px 90px 160px 200px",
              padding: "10px 20px",
              borderBottom: "1px solid var(--border)",
              background: "#0d1f35",
            }}>
              {["ID", "EMAIL", "RESULT", "IP ADDRESS", "TIMESTAMP"].map((h) => (
                <div key={h} style={{ fontSize: 9, letterSpacing: "0.2em", color: "var(--text-dim)", fontWeight: 700 }}>{h}</div>
              ))}
            </div>

            {loginLog.length === 0 && !loading && (
              <div style={{ padding: "40px 20px", textAlign: "center", color: "var(--text-dim)", fontSize: 11 }}>
                No login events yet.
              </div>
            )}

            <div style={{ maxHeight: "60vh", overflowY: "auto" }}>
              {loginLog.map((entry, i) => (
                <div
                  key={entry.id}
                  style={{
                    display: "grid",
                    gridTemplateColumns: "50px 220px 90px 160px 200px",
                    padding: "10px 20px",
                    borderBottom: i < loginLog.length - 1 ? "1px solid var(--border)" : "none",
                    background: !entry.success
                      ? "rgba(255,69,88,0.04)"
                      : i % 2 === 0 ? "transparent" : "rgba(255,255,255,0.008)",
                    alignItems: "center",
                  }}
                >
                  <div style={{ fontSize: 10, color: "var(--text-dim)" }}>#{entry.id}</div>
                  <div style={{ fontSize: 11, color: "var(--text)", fontFamily: "var(--font-mono)" }}>
                    {entry.email}
                  </div>
                  <div>
                    {entry.success ? (
                      <span style={{
                        fontSize: 9, fontWeight: 700, letterSpacing: "0.1em",
                        color: "var(--green)", background: "rgba(0,255,163,0.1)",
                        border: "1px solid rgba(0,255,163,0.3)",
                        padding: "2px 8px", borderRadius: 2,
                      }}>✓ SUCCESS</span>
                    ) : (
                      <span style={{
                        fontSize: 9, fontWeight: 700, letterSpacing: "0.1em",
                        color: "var(--red)", background: "rgba(255,69,88,0.1)",
                        border: "1px solid rgba(255,69,88,0.3)",
                        padding: "2px 8px", borderRadius: 2,
                      }}>✗ FAILED</span>
                    )}
                  </div>
                  <div style={{ fontSize: 10, color: "var(--text-dim)", fontFamily: "var(--font-mono)" }}>
                    {entry.ip ?? "—"}
                  </div>
                  <Ts ts={entry.ts} />
                </div>
              ))}
            </div>
          </div>
        )}
      </div>

      {/* ── Footer ─────────────────────────────────────────────────────────── */}
      <footer style={{
        borderTop: "1px solid var(--border)",
        paddingTop: 10,
        display: "flex",
        justifyContent: "space-between",
        fontSize: 9,
        color: "var(--text-dim)",
        letterSpacing: "0.1em",
        position: "relative",
        zIndex: 1,
      }}>
        <span>BUG ROUTER ADMIN CONSOLE · v0.4</span>
        <span>
          <a href="/" style={{ color: "#54a0ff", textDecoration: "none" }}>← BACK TO DASHBOARD</a>
        </span>
      </footer>
    </div>
  );
}
