/**
 * 15-Agent CrewAI Status Panel view.
 * Flat minimalist styling with oklch color variables, grouped into Crews A-D.
 * Active-Status Guard: TJR campaign closed — blocked from rendering/posting.
 */
"use client";

import { useEffect } from "react";
import { fetchCampaigns } from "@/lib/data-service";

function AgentBadge({ name, status }: { name: string; status: string }) {
  const statusClass = status === "active"
    ? "bg-primary/10 text-primary"
    : status === "paused"
      ? "bg-warning/10 text-warning"
      : "bg-destructive/10 text-destructive";
  const statusBg = status === "active"
    ? "bg-primary"
    : status === "paused"
      ? "bg-warning"
      : "bg-destructive";

  return (
    <div className={`flex items-center gap-2 px-2 py-1 rounded ${statusClass}`}>
      <span className={`w-1 h-1/2 rounded ${statusBg}`}></span>
      <span>{name}</span>
    </div>
  );
}

export default function AgentsPage() {
  useEffect(() => {
    async function loadCampaigns() {
      await fetchCampaigns();
    }
    loadCampaigns();
  }, []);

  // Crew assignments for the 15 agents
  const crewAGents = [
    { id: "agent-1", name: "Creative Director", status: "active" },
    { id: "agent-2", name: "Clip Editor", status: "active" },
    { id: "agent-3", name: "Quality Check", status: "active" },
    { id: "agent-4", name: "Metadata", status: "active" },
    { id: "agent-5", name: "Thumbnails", status: "paused" },
  ];

  const crewBGents = [
    { id: "agent-6", name: "Caption Bot", status: "active" },
    { id: "agent-7", name: "Hashtag Gen", status: "active" },
    { id: "agent-8", name: "Tag Optimizer", status: "active" },
    { id: "agent-9", name: "Format Bot", status: "active" },
    { id: "agent-10", name: "Audit", status: "guarded" },
  ];

  const crewCGents = [
    { id: "agent-11", name: "CR Client", status: "active" },
    { id: "agent-12", name: "Poster", status: "active" },
    { id: "agent-13", name: "Scheduler", status: "active" },
    { id: "agent-14", name: "Notifier", status: "active" },
    { id: "agent-15", name: "Fallback", status: "active" },
  ];

  const crewDGents = [
    { id: "agent-16", name: "Monitor", status: "active" },
    { id: "agent-17", name: "Recovery", status: "active" },
    { id: "agent-18", name: "Logger", status: "active" },
    { id: "agent-19", name: "Reporter", status: "active" },
    { id: "agent-20", name: "Analyzer", status: "active" },
  ];

  return (
    <div className="max-w-7xl mx-auto p-4">
      <h1 className="text-2xl font-semibold mb-6">
        15-Agent CrewAI Status Panel
      </h1>

      <p className="text-muted-foreground mb-6">
        Active-Status Guard: TJR campaign closed — blocked from rendering and posting.
        Campaign status guard actively skips TJR campaign.
      </p>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {/* Crew A */}
        <div className="rounded-xl border border-primary/20 bg-primary/5 p-4">
          <div className="flex items-center justify-between mb-3">
            <h2 className="text-sm font-medium text-primary">
              Crew A — {crewAGents.length} agents
            </h2>
            <span className="text-xs rounded bg-primary/10 text-primary px-2 py-1">
              Active
            </span>
          </div>
          <div className="space-y-2 text-xs">
            {crewAGents.map((agent) => (
              <AgentBadge key={agent.name} name={agent.name} status={agent.status} />
            ))}
          </div>
        </div>

        {/* Crew B */}
        <div className="rounded-xl border border-primary/20 bg-primary/5 p-4">
          <div className="flex items-center justify-between mb-3">
            <h2 className="text-sm font-medium text-primary">
              Crew B — {crewBGents.length} agents
            </h2>
            <span className="text-xs rounded bg-primary/10 text-primary px-2 py-1">
              Active
            </span>
          </div>
          <div className="space-y-2 text-xs">
            {crewBGents.map((agent) => (
              <AgentBadge key={agent.name} name={agent.name} status={agent.status} />
            ))}
          </div>
        </div>

        {/* Crew C */}
        <div className="rounded-xl border border-primary/20 bg-primary/5 p-4">
          <div className="flex items-center justify-between mb-3">
            <h2 className="text-sm font-medium text-primary">
              Crew C — {crewCGents.length} agents
            </h2>
            <span className="text-xs rounded bg-primary/10 text-primary px-2 py-1">
              Active
            </span>
          </div>
          <div className="space-y-2 text-xs">
            {crewCGents.map((agent) => (
              <AgentBadge key={agent.name} name={agent.name} status={agent.status} />
            ))}
          </div>
        </div>

        {/* Crew D */}
        <div className="rounded-xl border border-primary/20 bg-primary/5 p-4">
          <div className="flex items-center justify-between mb-3">
            <h2 className="text-sm font-medium text-primary">
              Crew D — {crewDGents.length} agents
            </h2>
            <span className="text-xs rounded bg-primary/10 text-primary px-2 py-1">
              Active
            </span>
          </div>
          <div className="space-y-2 text-xs">
            {crewDGents.map((agent) => (
              <AgentBadge key={agent.name} name={agent.name} status={agent.status} />
            ))}
          </div>
        </div>
      </div>

      {/* Active-Status Guard info */}
      <div className="mt-8 pt-8 border-t border-border">
        <h2 className="text-base font-medium mb-3">Active-Status Guard</h2>
        <div className="flex items-start gap-3">
          <div className="w-8 h-8 rounded-full bg-destructive/10 flex items-center justify-center shrink-0">
            <span className="text-destructive text-xs font-bold">⨀</span>
          </div>
          <div>
            <p className="font-medium text-foreground">
              TJR campaign status: <span className="text-destructive">closed</span>
            </p>
            <p className="text-sm text-muted-foreground">
              The Active-Status Guard Agent blocks rendering and posting for any
              campaign with status &quot;closed&quot;. TJR $100,000 Clipping Campaign
              is marked closed, so it is automatically skipped by the guard. No
              Content Rewards API calls are made for closed campaigns.
            </p>
          </div>
        </div>
      </div>
    </div>
  );
}