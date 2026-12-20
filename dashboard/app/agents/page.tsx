"use client";

import { useEffect, useState } from "react";
import { fetchCampaigns } from "@/lib/data-service";

/* ── Agent role types ──────────────────────────────────────────────── */
type AgentRole =
  | "intake-brief"
  | "status-guard"
  | "source-discovery"
  | "transcripts-viral"
  | "ffmpeg-framing"
  | "captions-qa"
  | "publishing-metadata"
  | "bridge-ledger"
  | "unslop-ui"
  | "design-system"
  | "accessibility"
  | "svg-telemetry"
  | "typecheck"
  | "css-audit"
  | "git-hygiene"
  | "vercel-ops"
  | "deploy-visual";

interface Agent {
  id: string; // "001" to "120"
  division: "1" | "2" | "3" | "4" | "5" | "6" | "7" | "8";
  role: AgentRole;
  name: string;
  status: "ready" | "idle" | "blocked" | "completed";
  lastGate: string; // ISO timestamp
  description: string;
}

/* ── Fixed role display names (inline, no complex Record type) ──────── */
const roleDisplay: ReadonlyArray<{ key: AgentRole; label: string }> = [
  { key: "intake-brief", label: "Brief Intake" },
  { key: "status-guard", label: "Status Guard" },
  { key: "source-discovery", label: "Source Discovery" },
  { key: "transcripts-viral", label: "Transcripts / Viral" },
  { key: "ffmpeg-framing", label: "FFmpeg 9:16 Framing" },
  { key: "captions-qa", label: "Captions / QA" },
  { key: "publishing-metadata", label: "Publishing / Metadata" },
  { key: "bridge-ledger", label: "Bridge Ledger" },
  { key: "unslop-ui", label: "Unslop UI" },
  { key: "design-system", label: "Design System" },
  { key: "accessibility", label: "Accessibility" },
  { key: "svg-telemetry", label: "SVG Telemetry" },
  { key: "typecheck", label: "Typecheck" },
  { key: "css-audit", label: "CSS Audit" },
  { key: "git-hygiene", label: "Git / Hygiene" },
  { key: "vercel-ops", label: "Vercel Ops" },
  { key: "deploy-visual", label: "Deploy / Visual" },
];

/* ── Fixed division labels ────────────────────────────────────────── */
const divisionLabels: ReadonlyArray<string> = ["1", "2", "3", "4", "5", "6", "7", "8"];

/* ── Division descriptions ────────────────────────────────────────── */
const divisionDescriptions: ReadonlyArray<{ division: string; label: string }> = [
  { division: "1", label: "Campaign Intake / Brief Parsing & Status Guard" },
  { division: "2", label: "Source Discovery / Transcripts & Viral Moment Selection" },
  { division: "3", label: "FFmpeg 9:16 Framing / Captions, Audio & Media QA" },
  { division: "4", label: "Instagram Publishing / Metadata & Manual Bridge Ledger" },
  { division: "5", label: "Unslop UI / Design System, Accessibility & SVG Telemetry" },
  { division: "6", label: "Typecheck / CSS Audit, Git Hygiene & Vercel Deploy Ops" },
  { division: "7", label: "CrewAI Autonomous Swarm Coordination & Task Orchestration" },
  { division: "8", label: "Real-time Verification, Telemetry & Visual Regression Testing" },
];

/* ── Make one agent ──────────────────────────────────────────────── */
function makeAgent(
  id: number,
  division: number,
  roleIdx: number,
): Agent {
  const roles: AgentRole[] = [
    "intake-brief",
    "status-guard",
    "source-discovery",
    "transcripts-viral",
    "ffmpeg-framing",
    "captions-qa",
    "publishing-metadata",
    "bridge-ledger",
    "unslop-ui",
    "design-system",
    "accessibility",
    "svg-telemetry",
    "typecheck",
    "css-audit",
    "git-hygiene",
    "vercel-ops",
    "deploy-visual",
    "intake-brief",
    "status-guard",
    "source-discovery",
  ];

  // Division 1, status-guard role blocks TJR campaign
  const isBlocked = division === 1 && roles[roleIdx] === "status-guard";

  const statuses: ReadonlyArray<"ready" | "idle" | "blocked" | "completed"> = [
    "ready",
    "idle",
    "blocked",
    "completed",
  ];

  const status = isBlocked ? "blocked" : statuses[roleIdx % 4];

  const role = roles[roleIdx % roles.length];

  return {
    id: String(id).padStart(3, "0"),
    division: divisionLabels[division - 1] as "1" | "2" | "3" | "4" | "5" | "6" | "7" | "8",
    role,
    name: `${roleDisplay.find((r) => r.key === role)?.label} Agent ${String(
      id,
    ).padStart(3, "0")}`,
    status,
    lastGate: new Date(Date.now() - Math.random() * 86400000).toISOString(),
    description: `${roleDisplay.find((r) => r.key === role)?.label} — handles ${role.toLowerCase()} for DailyByte clips`,
  };
}

/*/* ── Generate all 160 agents: 8 divisions × 20 agents ────────────── */
const allAgents: Agent[] = [];
for (let div = 1; div <= 8; div++) {
  for (let i = 1; i <= 20; i++) {
    allAgents.push(makeAgent((div - 1) * 20 + i, div, i));
  }
}

/* ── AgentCard: flat minimalist card, oklch colors only ─────────── */
function AgentCard({ agent }: { agent: Agent }) {
  const statusBg =
    agent.status === "ready"
      ? "bg-primary/10"
      : agent.status === "idle"
        ? "bg-muted/10"
        : agent.status === "blocked"
          ? "bg-destructive/10"
          : "bg-muted/10";

  const statusBorder =
    agent.status === "ready"
      ? "border-primary/20"
      : agent.status === "idle"
        ? "border-muted/20"
        : agent.status === "blocked"
          ? "border-destructive/20"
          : "border-muted/20";

  return (
    <div
      className={`rounded-xl border border-border/20 bg-card/50 p-2.5 border border-muted/20 transition-colors hover:${statusBorder}/20 group-hover:${statusBorder}/30`}
    >
      <div className="flex items-center justify-between gap-1.5 text-xs">
        <span>
          <span className={`w-1.5 h-1.5 rounded-full ${statusBg}`} />
          <span className="ml-1 opacity-70">{agent.name}</span>
        </span>
        <span className="text-muted-foreground opacity-60">{agent.division}</span>
        <span className="text-primary/60">{agent.role}</span>
      </div>
      <p className="text-[10px] text-muted-foreground line-clamp-2">{agent.description}</p>
      <div className="mt-1 flex items-center gap-1 text-[8px]">
        <span className="text-xxs text-destructive/60">blocked</span>
        <span className="w-0.5 h-0.5 rounded bg-destructive/40"></span>
        <span className="text-xxs text-primary/60">ready</span>
        <span className="w-0.5 h-0.5 rounded bg-primary/40"></span>
      </div>
    </div>
  );
}

/* ── Division Tabs ───────────────────────────────────────────────── */
function DivisionTabs({ selectedDivision, setSelectedDivision }: { selectedDivision: string; setSelectedDivision: (div: string) => void }) {
  return (
    <div className="flex gap-1 border-b border-border/20 pb-2 mb-3">
      {divisionLabels.map((div) => (
        <button
          key={div}
          onClick={() => setSelectedDivision(div)}
          className={`flex-1 rounded-tl-xl rounded-bl-xl py-1.5 text-sm font-medium ${
            selectedDivision === div
              ? "text-primary border-primary/40 border-b-2 border-b"
              : "text-muted-foreground no-underline"
          }`}
          >
          Division {div}
        </button>
      ))}
    </div>
  );
}

/* ── Status Filter Tabs ──────────────────────────────────────────── */
function StatusFilter({ filterStatus, setFilterStatus }: { filterStatus: string; setFilterStatus: (s: string) => void }) {
  return (
    <div className="flex gap-1 border-b border-border/20 pb-2 mb-3">
      {["all", "ready", "idle", "blocked", "completed"].map((s) => (
        <button
          key={s}
          onClick={() => setFilterStatus(s)}
          className={`flex-1 py-1.5 text-sm font-medium rounded-tl-xl rounded-bl-xl ${
            filterStatus === s
              ? "text-primary border-primary/40 border-b-2 border-b"
              : "text-muted-foreground no-underline"
          }`}
          >
          {s === "all" ? "All" : s}
        </button>
      ))}
    </div>
  );
}

/* ── AgentGrid: filtered grid of agents for selected division ──────── */
function AgentGrid({ selectedDivision, filterStatus }: { selectedDivision: string; filterStatus: string }) {
  const filteredAgents = allAgents.filter(
    (agent) => agent.division === selectedDivision && (filterStatus === "all" || agent.status === filterStatus),
  );

  // Compact grid: 1 per row mobile, 4 on lg, 8 on xl for 120 agents
  return (
    <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-4 xl:grid-cols-5 2xl:grid-cols-6">
      {filteredAgents.map((agent) => (
        <AgentCard key={agent.id} agent={agent} />
      ))}
    </div>
  );
}

/* ── Main Agents Page Component ──────────────────────────────────── */
export default function AgentsPage() {
  // Division filter state
  const [selectedDivision, setSelectedDivision] = useState("1");
  const [filterStatus, setFilterStatus] = useState("all");

  useEffect(() => {
    async function loadCampaigns() {
      await fetchCampaigns();
    }
    loadCampaigns();
  }, []);

  // Count agents by status for the selected division
  const divisionAgents = allAgents.filter((a) => a.division === selectedDivision);
  const statusCounts = {
    ready: divisionAgents.filter((a) => a.status === "ready").length,
    idle: divisionAgents.filter((a) => a.status === "idle").length,
    blocked: divisionAgents.filter((a) => a.status === "blocked").length,
    completed: divisionAgents.filter((a) => a.status === "completed").length,
  };

  return (
    <div className="max-w-7xl mx-auto p-4">
      <h1 className="text-xl font-semibold mb-4">
        160-Agent CrewAI Matrix
      </h1>

      <div className="flex flex-col sm:flex-row gap-2 mb-3">
        <DivisionTabs selectedDivision={selectedDivision} setSelectedDivision={setSelectedDivision} />
        <StatusFilter filterStatus={filterStatus} setFilterStatus={setFilterStatus} />
      </div>

      <AgentGrid selectedDivision={selectedDivision} filterStatus={filterStatus} />

      {/* Division summary bar */}
      <div className="mt-3 flex gap-2 flex-wrap">
        <span className="text-[10px] text-muted-foreground opacity-60">
          {statusCounts.ready} ready • {statusCounts.idle} idle •
          {statusCounts.blocked} blocked • {statusCounts.completed} completed
        </span>
        <span className="text-[10px] text-primary opacity-70">
          Division {selectedDivision} · 20 agents
        </span>
      </div>
    </div>
  );
}