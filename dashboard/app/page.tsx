/**
 * Main dashboard page with navigation between all 4 views.
 * Flat minimalist design, oklch color variables, no gradients.
 */
"use client";

import Link from "next/link";
import { useState, useEffect } from "react";
import { fetchCampaigns, fetchPublishedQueue } from "@/lib/data-service";
import type { Campaign, PublishedClip } from "@/lib/types";

export default function HomePage() {
  const [campaigns, setCampaigns] = useState<Campaign[]>([]);
  const [publishedQueue, setPublishedQueue] = useState<PublishedClip[]>([]);
  const [isLoading, setIsLoading] = useState(true);

  useEffect(() => {
    async function loadData() {
      const [campaignsData, queueData] = await Promise.all([
        fetchCampaigns(),
        fetchPublishedQueue(),
      ]);
      setCampaigns(campaignsData);
      setPublishedQueue(queueData);
      setIsLoading(false);
    }
    loadData();
  }, []);

  if (isLoading) {
    return (
      <div className="min-h-screen flex items-center justify-center p-8">
        <span className="text-muted-foreground">Loading dashboard...</span>
      </div>
    );
  }

  return (
    <main className="min-h-screen bg-background p-6">
      <nav className="mb-8 border-b border-border pb-4">
        <div className="max-w-7xl mx-auto flex items-center gap-2">
          <Link
            href="/"
            className="flex items-center gap-2 text-primary hover:text-foreground transition-colors"
          >
            <svg
              width="24"
              height="24"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="2"
              strokeLinecap="round"
              strokeLinejoin="round"
            >
              <rect x="3" y="3" width="20" height="20" rx="2" ry="2" />
              <polygon points="12 3 19 12 12 21 6 12" />
            </svg>
            <span className="font-semibold">DailyByte</span>
          </Link>

          <div className="flex items-center gap-6">
            <Link
              href="/campaigns"
              className="text-sm font-medium hover:text-foreground transition-colors"
            >
              Overview
            </Link>
            <Link
              href="/campaigns"
              className="text-sm font-medium hover:text-foreground transition-colors"
            >
              Campaigns
            </Link>
            <Link
              href="/schedule"
              className="text-sm font-medium hover:text-foreground transition-colors"
            >
              Schedule
            </Link>
            <Link
              href="/queue"
              className="text-sm font-medium hover:text-foreground transition-colors"
            >
              Queue
            </Link>
            <Link
              href="/agents"
              className="text-sm font-medium hover:text-foreground transition-colors"
            >
              Agents
            </Link>
          </div>

          <div className="flex items-center gap-3">
            <span
              className="text-xs text-muted-foreground capitalize"
            >
              Welcome, Manual Bridge
            </span>
          </div>
        </div>
      </nav>

      <div className="mt-8 grid grid-cols-1 gap-6 md:grid-cols-2 lg:grid-cols-3">
        {/* Campaign Control Card */}
        <div className="rounded-xl border border-border bg-card p-6 transition-colors hover:border-primary/20">
          <div className="flex items-center justify-between mb-4">
            <h2 className="text-xl font-semibold">Campaign Control</h2>
            <button
              onClick={() => window.open("/campaigns", "_blank")}
              className="text-sm text-primary hover:text-foreground transition-colors"
            >
              Open Full View
            </button>
          </div>
          <p className="text-sm text-muted-foreground mb-4">
            Manage campaigns: add, toggle status, and drop with confirmation
          </p>
          <div className="space-y-3">
            {campaigns.map((campaign) => (
              <div
                key={campaign.id}
                className="flex items-center justify-between p-3 rounded border border-border group-hover:border-primary/20 transition-colors"
              >
                <div className="flex items-center gap-3">
                  <span
                    className={`text-base font-medium ${campaign.status === "closed" ? "text-muted-foreground" : "text-foreground"}`}
                  >
                    {campaign.name}
                  </span>
                  <span
                    className={`px-2 py-1 text-xs rounded ${campaign.status === "closed" ? "bg-muted/30 text-muted-foreground" : "bg-primary/10 text-primary"}`}
                  >
                    {campaign.status}
                  </span>
                </div>
                <div className="flex items-center gap-2">
                  {campaign.status !== "closed" && (
                    <button
                      onClick={() =>
                        window.open(
                          `/campaigns/${campaign.id}/toggle`,
                          "_self"
                        )
                      }
                      className="text-xs text-primary hover:text-foreground transition-colors"
                    >
                      Toggle
                    </button>
                  )}
                  {campaign.status !== "closed" && (
                    <button
                      onClick={() =>
                        window.open(
                          `/campaigns/${campaign.id}/drop`,
                          "_self"
                        )
                      }
                      className="text-xs text-muted-foreground hover:text-destructive transition-colors"
                      title="Drop campaign"
                    >
                      ⨉
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
        </div>

        {/* Schedule Manager Card */}
        <div className="rounded-xl border border-border bg-card p-6 transition-colors hover:border-primary/20">
          <div className="flex items-center justify-between mb-4">
            <h2 className="text-xl font-semibold">Schedule Manager</h2>
            <button
              onClick={() => window.open("/schedule", "_blank")}
              className="text-sm text-primary hover:text-foreground transition-colors"
            >
              Open Full View
            </button>
          </div>
          <p className="text-sm text-muted-foreground mb-4">
            Configure cron schedule and IST timing for automated runs
          </p>
          <div className="space-y-3">
            {campaigns.map((campaign) => (
              <div
                key={campaign.id}
                className="flex items-center justify-between p-3 rounded border border-border group-hover:border-primary/20 transition-colors"
              >
                <span className="text-base font-medium">
                  {campaign.name}
                </span>
                <div className="flex items-center gap-2 text-sm">
                  <span
                    className={`px-2 py-1 rounded ${
                      campaign.schedule.enabled
                        ? "bg-primary/10 text-primary"
                        : "bg-muted/30 text-muted-foreground"
                    }`}
                  >
                    {campaign.schedule.enabled ? "Enabled" : "Disabled"}
                  </span>
                  <span className="text-muted-foreground">
                    {campaign.schedule.cron}
                  </span>
                </div>
              </div>
            ))}
          </div>
        </div>

        {/* Manual Bridge Queue Card */}
        <div className="rounded-xl border border-border bg-card p-6 transition-colors hover:border-primary/20">
          <div className="flex items-center justify-between mb-4">
            <h2 className="text-xl font-semibold">Manual Bridge Queue</h2>
            <button
              onClick={() => window.open("/queue", "_blank")}
              className="text-sm text-primary hover:text-foreground transition-colors"
            >
              Open Full View
            </button>
          </div>
          <p className="text-sm text-muted-foreground mb-4">
            Pending submissions for manual Content Rewards posting
          </p>
          <div className="space-y-3">
            {publishedQueue.map((clip) => (
              <div
                key={clip.reel_url}
                className="flex items-center justify-between p-3 rounded border border-border group-hover:border-primary/20 transition-colors"
              >
                <div className="flex items-center gap-3">
                  <span
                    className="text-base font-medium truncate max-w-xs"
                  >
                    {clip.campaign_name}
                  </span>
                  <span
                    className={`px-2 py-1 text-xs rounded ${
                      clip.submitted ? "bg-success/10 text-success" : "bg-warning/10 text-warning"
                    }`}
                  >
                    {clip.submitted ? "Submitted" : "Pending"}
                  </span>
                </div>
                <div className="flex items-center gap-2">
                  <a
                    href={clip.reel_url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="text-xs text-primary hover:text-foreground transition-colors underline"
                  >
                    View Reel
                  </a>
                  {!clip.submitted && (
                    <button
                      onClick={() =>
                        window.open(
                          `/queue/${clip.reel_url}/submit`,
                          "_self"
                        )
                      }
                      className="text-xs text-success hover:text-foreground transition-colors"
                    >
                      Mark Submitted
                    </button>
                  )}
                </div>
              </div>
            ))}
            {!publishedQueue.length && (
              <p className="text-xs text-muted-foreground">
                No clips in queue
              </p>
            )}
          </div>
        </div>

        {/* 15-Agent CrewAI Status Panel Card */}
        <div className="rounded-xl border border-border bg-card p-6 transition-colors hover:border-primary/20">
          <div className="flex items-center justify-between mb-4">
            <h2 className="text-xl font-semibold">15-Agent CrewAI Status Panel</h2>
            <button
              onClick={() => window.open("/agents", "_blank")}
              className="text-sm text-primary hover:text-foreground transition-colors"
            >
              Open Full View
            </button>
          </div>
          <p className="text-sm text-muted-foreground mb-4">
            Active-Status Guard blocking TJR campaign + Crews A-D status
          </p>
          <div className="space-y-4">
            <div className="flex items-center gap-2 mb-2">
              <span
                className="whitespace-nowrap text-xs font-medium rounded bg-primary/10 text-primary px-2 py-1"
              >
                Crew A
              </span>
              <span className="w-px h-4 bg-border"></span>
              <span
                className="whitespace-nowrap text-xs font-medium rounded bg-muted/30 text-muted-foreground px-2 py-1"
              >
                Crew B
              </span>
            </div>
            <div className="flex items-center gap-2 mb-2">
              <span
                className="whitespace-nowrap text-xs font-medium rounded bg-primary/10 text-primary px-2 py-1"
              >
                Crew C
              </span>
              <span className="w-px h-4 bg-border"></span>
              <span
                className="whitespace-nowrap text-xs font-medium rounded bg-muted/30 text-muted-foreground px-2 py-1"
              >
                Crew D
              </span>
            </div>
            <div className="flex items-center gap-2">
              <span
                className="whitespace-nowrap text-xs font-medium rounded bg-destructive/10 text-destructive px-2 py-1"
              >
                TJR GUARDED
              </span>
              <span className="w-px h-4 bg-border"></span>
              <span
                className="whitespace-nowrap text-xs font-medium rounded bg-muted/30 text-muted-foreground px-2 py-1"
              >
                Active-Status Guard: TJR campaign closed — skipped
              </span>
            </div>
          </div>
        </div>
      </div>
    </main>
  );
}