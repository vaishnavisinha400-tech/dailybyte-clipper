/* 8-Agent CrewAI Blueprint - Flat editorial dark/light, no gradients, no NEON.
 * 1. Campaign Guard  2. Schedule & Cron  3. Clip & Publish  4. Manual Bridge Ledger
 * 5. CSS & Build Fix  6. UI & Navigation  7. Git & Hygiene  8. Vercel Deploy & Visual Check
 * Crisp 1px borders, tabular numerals, oklch color variables only.
 */
"use client";

import { useEffect } from "react";
import { fetchCampaigns } from "@/lib/data-service";

/* ── Agent role types - exactly 8 roles per spec ──────────────────── */
type AgentRole =
  | "campaign-guard"
  | "schedule-cron"
  | "clip-publish"
  | "manual-bridge-ledger"
  | "css-build-fix"
  | "ui-navigation"
  | "git-hygiene"
  | "vercel-deploy";

interface Agent {
  id: string;
  role: AgentRole;
  name: string;
  status: "active" | "idle" | "offline" | "blocked";
  description: string;
}

/* ── The 8 CrewAI agents ──────────────────────────────────────── */
const agents: Agent[] = [
  /* 1. Campaign Guard Agent */
  {
    id: "1",
    role: "campaign-guard",
    name: "Campaign Guard Agent",
    status: "active",
    description: "Enforces active vs. closed/dropped campaigns; TJR blocked",
  },

  /* 2. Schedule & Cron Agent */
  {
    id: "2",
    role: "schedule-cron",
    name: "Schedule & Cron Agent",
    status: "active",
    description: "Manages IST schedules and enable/disable toggles; 0 10 * * *",
  },

  /* 3. Clip & Publish Agent */
  {
    id: "3",
    role: "clip-publish",
    name: "Clip & Publish Agent",
    status: "active",
    description: "Tracks cloud_clipper render/publish handoffs",
  },

  /* 4. Manual Bridge Ledger Agent */
  {
    id: "4",
    role: "manual-bridge-ledger",
    name: "Manual Bridge Ledger Agent",
    status: "active",
    description: "Tracks data/published_queue.json and submitted toggles",
  },

  /* 5. CSS & Build Fix Agent */
  {
    id: "5",
    role: "css-build-fix",
    name: "CSS & Build Fix Agent",
    status: "active",
    description: "Audits app/layout.tsx, globals.css, Tailwind import for .next/static/css/ emission",
  },

  /* 6. UI & Navigation Agent */
  {
    id: "6",
    role: "ui-navigation",
    name: "UI & Navigation Agent",
    status: "active",
    description: "Fixes top-bar spacing (gap-6), card borders, <Link> routing across routes",
  },

  /* 7. Git & Hygiene Agent */
  {
    id: "7",
    role: "git-hygiene",
    name: "Git & Hygiene Agent",
    status: "active",
    description: "Verifies .gitignore, stages intended files, commits to main, pushes",
  },

  /* 8. Vercel Deploy & Visual Check Agent */
  {
    id: "8",
    role: "vercel-deploy",
    name: "Vercel Deploy & Visual Check",
    status: "active",
    description: "Runs npx vercel --prod --yes --scope v-d6e3, checks HTTP 200, verifies CSS loads",
  },
];

/* ── AgentCard: flat minimalist card, oklch colors only ─────────── */
function AgentCard({ agent }: { agent: Agent }) {
  const statusBg =
    agent.status === "active"
      ? "bg-primary/10"
      : agent.status === "idle"
        ? "bg-muted/10"
        : agent.status === "blocked"
          ? "bg-destructive/10"
          : "bg-muted/10";

  return (
    <div
      className={`rounded-xl border border-card/50 bg-card/50 p-3 border border-muted/20 transition-colors hover:border-primary/20`}
    >
      <div className="flex items-center gap-2">
        <span
          className={`w-2 h-2 rounded-full ${statusBg}`}>
        </span>
        <span className="text-sm font-medium text-foreground">{agent.name}</span>
      </div>
      <p className="text-xs text-muted-foreground line-clamp-1">{agent.description}</p>
    </div>
  );
}

/* ── Layout: 8-agent row with gap-6 spacing ──────────────────────── */
export default function AgentsPage() {
  useEffect(() => {
    async function loadCampaigns() {
      await fetchCampaigns();
    }
    loadCampaigns();
  }, []);

  return (
    <div className="max-w-7xl mx-auto p-4">
      <h1 className="text-xl font-semibold mb-4">
        8-Agent CrewAI Status Panel
      </h1>

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4 xl:grid-cols-8">
        {agents.map((agent) => (
          <AgentCard key={agent.id} agent={agent} />
        ))}
      </div>
    </div>
  );
}