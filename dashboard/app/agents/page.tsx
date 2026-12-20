/**
 * 8-Agent CrewAI Status Panel - flat minimalist styling.
 * Each agent has a specific role in the DailyByte Clipper workflow.
 * Flat editorial dark/light with oklch color variables, no gradients.
 */
"use client";

import { useEffect } from "react";
import { fetchCampaigns } from "@/lib/data-service";

/* ── Agent types ────────────────────────────────────────────── */
type AgentRole =
  | "campaign-guard"
  | "schedule-cron"
  | "clip-publish"
  | "manual-bridge"
  | "css-build"
  | "ui-nav"
  | "git-hygiene"
  | "vercel-deploy";

interface Agent {
  id: string;
  role: AgentRole;
  name: string;
  status: "active" | "idle" | "offline";
  description: string;
}

/* ── The 8 CrewAI agents ───────────────────────────────────── */
const agents: Agent[] = [
  {
    id: "a1",
    role: "campaign-guard",
    name: "Campaign Guard Agent",
    status: "active",
    description: "Enforces active vs. closed/dropped campaigns (e.g., TJR blocked)",
  },
  {
    id: "a2",
    role: "schedule-cron",
    name: "Schedule & Cron Agent",
    status: "active",
    description: "Manages IST schedules and enable/disable toggles",
  },
  {
    id: "a3",
    role: "clip-publish",
    name: "Clip & Publish Agent",
    status: "active",
    description: "Tracks cloud_clipper render/publish handoffs",
  },
  {
    id: "a4",
    role: "manual-bridge",
    name: "Manual Bridge Ledger Agent",
    status: "active",
    description: "Tracks data/published_queue.json and submitted toggles",
  },
  {
    id: "a5",
    role: "css-build",
    name: "CSS & Build Fix Agent",
    status: "active",
    description: "Audits app/layout.tsx, globals.css, postcss.config*, next.config*",
  },
  {
    id: "a6",
    role: "ui-nav",
    name: "UI & Navigation Agent",
    status: "active",
    description: "Fixes top-bar spacing, card borders, badges, and <Link> routing",
  },
  {
    id: "a7",
    role: "git-hygiene",
    name: "Git & Hygiene Agent",
    status: "active",
    description: "Verifies .gitignore, stages intended files, commits to main, pushes",
  },
  {
    id: "a8",
    role: "vercel-deploy",
    name: "Vercel Deploy & Visual Check Agent",
    status: "active",
    description: "Runs npx vercel --prod --yes --scope v-d6e3, checks HTTP 200, verifies /_next/static/css/*.css",
  },
];

/* ── Render: each agent as a card ──────────────────────────── */
function AgentCard({ agent }: { agent: Agent }) {
  const statusBg =
    agent.status === "active"
      ? "bg-primary/10"
      : agent.status === "idle"
        ? "bg-warning/10"
        : "bg-destructive/10";

  return (
    <div
      className={`rounded-xl border border-border bg-card/50 p-4 border border-border/20`}
    >
      <div className="flex items-center justify-between mb-3">
        <div className="flex items-center gap-2">
          <span
            className={`w-2 h-2 rounded-full ${statusBg}`}
          ></span>
          <span className="text-sm font-medium text-foreground">{agent.name}</span>
        </div>
        <span className="text-xs rounded bg-primary/10 text-primary px-1.5 py-0.5">
          {agent.role}
        </span>
      </div>
      <p className="text-xs text-muted-foreground line-clamp-2">{agent.description}</p>
    </div>
  );
}

/* ── Layout ────────────────────────────────────────────────── */
export default function AgentsPage() {
  useEffect(() => {
    async function loadCampaigns() {
      await fetchCampaigns();
    }
    loadCampaigns();
  }, []);

  return (
    <div className="max-w-7xl mx-auto p-4">
      <h1 className="text-2xl font-semibold mb-6">
        8-Agent CrewAI Status Panel
      </h1>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {agents.map((agent) => (
          <AgentCard key={agent.id} agent={agent} />
        ))}
      </div>
    </div>
  );
}