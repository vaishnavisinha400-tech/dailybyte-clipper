"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import {
  fetchCampaigns,
  fetchPipelineState,
  saveCampaigns,
} from "@/lib/data-service";
import type { Campaign, PipelineState } from "@/lib/types";
import { CampaignTab } from "./CampaignTab";
import { ScheduleTab } from "./ScheduleTab";
import { ManageCampaignsTab } from "./ManageCampaignsTab";

export type SwarmTabKey = "campaign" | "schedule" | "manage";

interface SwarmTabsProps {
  initialTab?: SwarmTabKey;
}

export function SwarmTabs({ initialTab = "campaign" }: SwarmTabsProps) {
  const [activeTab, setActiveTab] = useState<SwarmTabKey>(initialTab);
  const [campaigns, setCampaigns] = useState<Campaign[]>([]);
  const [pipelineState, setPipelineState] = useState<PipelineState>({
    processed_sources: [],
    posted_clips: [],
    daily_post_counts: {},
  });
  const [selectedCampaignId, setSelectedCampaignId] = useState<string | null>(
    null
  );
  const [isLoading, setIsLoading] = useState(true);

  useEffect(() => {
    let mounted = true;
    async function loadAll() {
      const [campaignsData, stateData] = await Promise.all([
        fetchCampaigns(),
        fetchPipelineState(),
      ]);
      if (!mounted) return;
      setCampaigns(campaignsData);
      setPipelineState(stateData);
      const firstActive = campaignsData.find((c) => c.status !== "removed");
      if (firstActive) {
        setSelectedCampaignId(firstActive.id);
      }
      setIsLoading(false);
    }
    loadAll();
    return () => {
      mounted = false;
    };
  }, []);

  const handleSaveCampaigns = async (updated: Campaign[]) => {
    setCampaigns(updated);
    return saveCampaigns(updated);
  };

  const handleCampaignCreated = (created: Campaign) => {
    setSelectedCampaignId(created.id);
  };

  const handleOpenSchedule = (campaignId: string) => {
    setSelectedCampaignId(campaignId);
    setActiveTab("schedule");
  };

  const activeCount = campaigns.filter((c) => c.status === "active").length;

  return (
    <div className="min-h-screen bg-background text-foreground">
      <header className="border-b border-border bg-card/60">
        <div className="max-w-5xl mx-auto px-4 py-3 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <Link
              href="/"
              className="flex items-center gap-2 text-foreground hover:text-primary transition-colors"
            >
              <span className="inline-flex h-6 w-6 items-center justify-center rounded border border-primary/40 bg-primary/15 text-xs font-bold text-primary">
                DB
              </span>
              <span className="text-sm font-semibold tracking-tight">
                DailyByte Clipper
              </span>
            </Link>
            <span className="rounded border border-border bg-background px-2 py-0.5 text-[11px] text-muted-foreground">
              {activeCount} active · {pipelineState.posted_clips.length} posted
            </span>
          </div>

          <nav className="flex items-center gap-4 text-xs text-muted-foreground">
            <Link href="/queue" className="hover:text-foreground transition-colors">
              Manual Queue
            </Link>
            <Link href="/agents" className="hover:text-foreground transition-colors">
              Agents
            </Link>
          </nav>
        </div>
      </header>

      <main className="max-w-5xl mx-auto px-4 py-6">
        {/* Compact 3-Tab Bar */}
        <div
          role="tablist"
          aria-label="Campaign Swarm Controls"
          className="inline-flex rounded-lg border border-border bg-card p-1 mb-5"
        >
          {(
            [
              { key: "campaign", label: "Campaign" },
              { key: "schedule", label: "Schedule" },
              {
                key: "manage",
                label: `Manage Campaigns (${campaigns.length})`,
              },
            ] as const
          ).map((tab) => {
            const isActive = activeTab === tab.key;
            return (
              <button
                key={tab.key}
                role="tab"
                type="button"
                aria-selected={isActive}
                onClick={() => setActiveTab(tab.key)}
                className={`rounded-md px-3.5 py-1.5 text-xs font-medium transition-colors ${
                  isActive
                    ? "bg-primary text-primary-foreground"
                    : "text-muted-foreground hover:text-foreground"
                }`}
              >
                {tab.label}
              </button>
            );
          })}
        </div>

        {/* Active Tab Card */}
        <div className="rounded-xl border border-border bg-card p-5">
          {isLoading ? (
            <div className="py-12 text-center text-sm text-muted-foreground">
              Loading campaigns & pipeline state...
            </div>
          ) : activeTab === "campaign" ? (
            <CampaignTab
              campaigns={campaigns}
              onSaveCampaigns={handleSaveCampaigns}
              onCampaignCreated={handleCampaignCreated}
            />
          ) : activeTab === "schedule" ? (
            <ScheduleTab
              campaigns={campaigns}
              selectedCampaignId={selectedCampaignId}
              onSelectCampaign={setSelectedCampaignId}
              onSaveCampaigns={handleSaveCampaigns}
            />
          ) : (
            <ManageCampaignsTab
              campaigns={campaigns}
              pipelineState={pipelineState}
              onSaveCampaigns={handleSaveCampaigns}
              onOpenSchedule={handleOpenSchedule}
            />
          )}
        </div>
      </main>
    </div>
  );
}
