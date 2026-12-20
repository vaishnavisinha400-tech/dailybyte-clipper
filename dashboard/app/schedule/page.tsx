/**
 * Schedule Manager view - configure cron schedule and IST timing.
 * Flat minimalist styling, no gradients.
 */
"use client";

import Link from "next/link";
import { useState, useEffect } from "react";
import { fetchCampaigns, saveCampaigns } from "@/lib/data-service";
import type { Campaign } from "@/lib/types";

export default function SchedulePage() {
  const [campaigns, setCampaigns] = useState<Campaign[]>([]);

  useEffect(() => {
    async function loadCampaigns() {
      const data = await fetchCampaigns();
      setCampaigns(data);
    }
    loadCampaigns();
  }, []);

  const handleSaveSchedule = async (campaignId: string, cron: string, enabled: boolean) => {
    const updated = campaigns.map((c) =>
      c.id === campaignId ? { ...c, schedule: { ...c.schedule, cron, enabled } } : c
    );
    await saveCampaigns(updated);
    setCampaigns(updated);
  };

  return (
    <div className="max-w-7xl mx-auto p-4">
      <h1 className="text-2xl font-semibold mb-6">Schedule Manager</h1>

      <div className="mt-6 space-y-6">
        {campaigns.map((campaign) => (
          <div
            key={campaign.id}
            className="rounded-xl border border-border bg-card p-6 group-hover:border-primary/20 transition-colors"
          >
            <div className="flex items-center justify-between mb-4">
              <h2 className="text-base font-medium">
                {campaign.name} Schedule
              </h2>
              <div className="flex items-center gap-2">
                <label
                  className={`flex items-center gap-2 px-3 py-1 rounded ${
                    campaign.schedule.enabled
                      ? "bg-primary/10 text-primary"
                      : "bg-muted/30 text-muted-foreground"
                  }`}
                >
                  <input
                    type="checkbox"
                    checked={campaign.schedule.enabled}
                    onChange={(e) =>
                      handleSaveSchedule(campaign.id, campaign.schedule.cron, e.target.checked)
                    }
                    className="rounded cursor-pointer"
                  />
                  <span className="text-sm">
                    {campaign.schedule.enabled ? "Enabled" : "Disabled"}
                  </span>
                </label>
                <Link
                  href="/campaigns"
                  className="text-xs text-primary hover:text-foreground transition-colors"
                  title="Back to campaigns"
                >
                  ← Back
                </Link>
              </div>
            </div>

            <div className="space-y-4">
              <div>
                <label className="text-sm text-foreground mb-2">Cron Schedule</label>
                <input
                  value={campaign.schedule.cron}
                  onChange={(e) =>
                    handleSaveSchedule(campaign.id, e.target.value, campaign.schedule.enabled)
                  }
                  placeholder="0 10 * * *"
                  className="w-full rounded border border-border px-3 py-2 focus:ring-2 focus:ring-primary outline-none"
                />
                <p className="text-xs text-muted-foreground mt-1">
                  Runs at {new Date().toLocaleTimeString("en-US", {
                    hour12: false,
                    timeZone: "Asia/Kolkata",
                  })} IST
                </p>
              </div>

              <div>
                <label className="text-sm text-foreground mb-2">Timezone</label>
                <select
                  defaultValue={campaign.schedule.timezone}
                  onChange={(e) =>
                    handleSaveSchedule(campaign.id, campaign.schedule.cron, campaign.schedule.enabled)}
                  className="w-full rounded border border-border px-3 py-2 focus:ring-2 focus:ring-primary outline-none"
                >
                  <option value="Asia/Kolkata">Asia/Kolkata (IST)</option>
                  <option value="UTC">UTC</option>
                  <option value="America/New_York">America/New_York</option>
                </select>
              </div>

              <div>
                <label className="text-sm text-foreground mb-2">Max Clips Per Run</label>
                <input
                  value={String(campaign.schedule.max_clips_per_run)}
                  onChange={(e) =>
                    handleSaveSchedule(
                      campaign.id,
                      campaign.schedule.cron,
                      campaign.schedule.enabled
                    )
                  }
                  min="1"
                  max="20"
                  step="1"
                  className="w-full rounded border border-border px-3 py-2 focus:ring-2 focus:ring-primary outline-none"
                />
              </div>
            </div>
          </div>
        ))}
      </div>

      {/* JSON Export */}
      <div className="mt-8 pt-8 border-t border-border">
        <h3 className="text-base font-medium mb-4">Export</h3>
        <p className="text-sm text-muted-foreground mb-4">
          Export updated campaigns.json to commit changes back to main
        </p>
        <button
          onClick={() => {
            const json = JSON.stringify(campaigns, null, 2);
            const blob = new Blob([json], { type: "application/json" });
            const url = URL.createObjectURL(blob);
            const a = document.createElement("a");
            a.href = url;
            a.download = "campaigns.json";
            a.click();
            URL.revokeObjectURL(url);
          }}
          className="rounded border border-primary bg-primary/10 text-primary py-2 px-4 hover:bg-primary/20 transition-colors"
        >
          Export campaigns.json
        </button>
      </div>
    </div>
  );
}