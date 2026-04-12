import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Bug Router · Agentic MCP Gateway",
  description: "10-Server MCP Gateway with RBAC, HITL Approval & Self-Healing DAG Orchestration",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
