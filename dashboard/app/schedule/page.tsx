/**
 * Schedule Manager view - configure detailed schedule for selected campaign.
 * Flat minimalist styling, no gradients. Allows picking entered campaigns
 * and entering schedule details: clips a day, time slots, days to pick from
 * the week, total days the campaign shall last.
 */
"use client";

import Link from "next/link";
import { useState, useEffect } from "react";
import { fetchCampaigns, saveCampaigns } from "@/lib/data-service";
import type { Campaign } from "@/lib/types";

export default function SchedulePage() {
  const [campaigns, setCampaigns] = useState<Campaign[]>([]);
  const [selectedCampaignId, setSelectedCampaignId] = useState<string | null>(null);
  const [selectedCampaign, setSelectedCampaign] = useState<Campaign | null>(null);

  // Schedule form state
  const [clipsPerDay, setClipsPerDay] = useState(2);
  const [clipsPerRun, setClipsPerRun] = useState(4);
  const [campaignDurationDays, setCampaignDurationDays] = useState(30);
  const [targetCampaignId, setTargetCampaignId] = useState<string | undefined>(undefined);
  const [terminationDate, setTerminationDate] = useState<string | null>(null);
  const [daysOfWeek, setDaysOfWeek] = useState<number[]>([1, 3, 5]); // Mon, Wed, Fri

  useEffect(() => {
    async function loadCampaigns() {
      const data = await fetchCampaigns();
      setCampaigns(data);
      // If a previously selected campaign still exists, keep it selected
      if (selectedCampaignId && data.some((c) => c.id === selectedCampaignId)) {
        setSelectedCampaignId(selectedCampaignId);
      }
    }
    loadCampaigns();
  }, [selectedCampaignId]);

  useEffect(() => {
    // Sync selected campaign when campaigns change
    if (selectedCampaignId) {
      const campaign = campaigns.find((c) => c.id === selectedCampaignId);
      setSelectedCampaign(campaign);
      if (campaign) {
        setClipsPerDay(campaign.schedule.clips_per_day || 2);
        setClipsPerRun(campaign.schedule.clips_per_run || 4);
        setCampaignDurationDays(campaign.schedule.campaign_duration_days || 30);
        setTargetCampaignId(campaign.schedule.target_campaign_id);
        setTerminationDate(campaign.schedule.termination_date || null);
        setDaysOfWeek(campaign.schedule.days_of_week || [1, 3, 5]);
      }
    }
  }, [campaigns, selectedCampaignId]);

  // Compute time slots based on clips per day
  const timeSlots: number[] = [];
  for (let i = 0; i < clipsPerDay; i++) {
    timeSlots.push(10 + i * 4); // 10am, 2pm, 6pm, etc.
  }

  const handleSaveSchedule = async () => {
    if (!selectedCampaignId) return;

    // Find the selected campaign and update its schedule
    const campaignIndex = campaigns.findIndex((c) => c.id === selectedCampaignId);
    if (campaignIndex === -1) return;

    const timeSlots: number[] = [];
    for (let i = 0; i < clipsPerDay; i++) {
      timeSlots.push(10 + i * 4);
    }

    const updatedSchedule = {
      enabled: enabled,
      cron: "0 10 * * *",
      timezone: "Asia/Kolkata",
      clips_per_day: clipsPerDay,
      clips_per_run: Math.max(1, Number(clipsPerRun) || clipsPerDay * 2),
      days_of_week: daysOfWeek,
      time_slots: timeSlots,
      recurring: true,
      campaign_duration_days: Number(campaignDurationDays) || 30,
      target_campaign_id: targetCampaignId || undefined,
      termination_date: terminationDate || undefined,
    };

    const updated = campaigns.map((c) =>
      c.id === selectedCampaignId ? { ...c, schedule: updatedSchedule } : c
    );
    await saveCampaigns(updated);
    setCampaigns(updated);
    setSelectedCampaign(updated[campaignIndex] || null);
  };

  // Compute days of week labels
  const dayLabels = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

  return (
    <div className="max-w-7xl mx-auto p-4">
      <h1 className="text-2xl font-semibold mb-6">Schedule Manager</h1>

      {/* Campaign Selector */}
      <div className="rounded-xl border border-border bg-card p-4 mb-6">
        <h2 className="text-base font-medium mb-3">Select Campaign to Schedule</h2>
        <select
          value={selectedCampaignId || ""}
          onChange={(e) => setSelectedCampaignId(e.target.length > 0 ? e.target.value : null)}
          className="w-full rounded border border-border px-3 py-2 focus:ring-2 focus:ring-primary outline-none"
        >
          <option value="">Select campaign to schedule</option>
          {campaigns.map((campaign) => (
            <option key={campaign.id} value={campaign.id}>
              {campaign.name}
            </option>
          ))}
        </select>
        {selectedCampaignId && (
          <p className="text-xs text-muted-foreground mt-2">
            Editing: {selectedCampaign?.name || "Loading..."}
          </p>
        )}
      </div>

      {/* Schedule Form */}
      {selectedCampaignId && selectedCampaign ? (
        <div className="mt-6 space-y-6">
          <div className="rounded-xl border border-border bg-card p-6 group-hover:border-primary/20 transition-colors">
            <h2 className="text-base font-medium mb-4">Schedule Configuration</h2>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-3 mb-3">
              <div>
                <label className="text-sm text-foreground mb-1">Enabled</label>
                <div className="flex items-center gap-2">
                  <input
                    type="checkbox"
                    checked={enabled}
                    onChange={(e) => setEnabled(e.target.checked)}
                    className="rounded border border-background w-4 h-4"
                  />
                  <span className="text-foreground">Always active</span>
                </div>
              </div>
              <div>
                <label className="text-sm text-foreground mb-1">Clips per Day</label>
                <input
                  type="number"
                  value={clipsPerDay}
                  min={1}
                  max={5}
                  onChange={(e) => setClipsPerDay(Number(e.target.value) || clipsPerDay)}
                  className="w-full rounded border border-border px-3 py-2 text-center focus:ring-2 focus:ring-primary outline-none bg-background"
                />
                <span className="text-muted-foreground text-[10px]">Max clips to produce each selected day</span>
              </div>
              <div>
                <label className="text-sm text-foreground mb-1">Clips per Run</label>
                <input
                  type="number"
                  value={clipsPerRun}
                  min={1}
                  max={20}
                  onChange={(e) => setClipsPerRun(Number(e.target.value) || clipsPerRun)}
                  className="w-full rounded border border-border px-3 py-2 text-center focus:ring-2 focus:ring-primary outline-none bg-background"
                />
                <span className="text-muted-foreground text-[10px]">Clips to produce per scheduling run</span>
              </div>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-3 mb-3">
              <div>
                <label className="text-sm text-foreground mb-1">Campaign Duration (days)</label>
                <input
                  type="number"
                  value={campaignDurationDays}
                  min={1}
                  max={365}
                  onChange={(e) => setCampaignDurationDays(Number(e.target.value) || campaignDurationDays)}
                  className="w-full rounded border border-border px-3 py-2 text-center focus:ring-2 focus:ring-primary outline-none bg-background"
                />
                <span className="text-muted-foreground text-[10px]">Total days this campaign will run</span>
              </div>
              <div>
                <label className="text-sm text-foreground mb-1">Target Campaign</label>
                <select
                  defaultValue={targetCampaignId || ""}
                  onChange={(e) => setTargetCampaignId(e.target.value || undefined)}
                  className="w-full rounded border border-border px-3 py-2 focus:ring-2 focus:ring-primary outline-none bg-background"
                >
                  <option value="">None (this campaign)</option>
                  {campaigns.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-3 mb-3">
              <div>
                <label className="text-sm text-foreground mb-1">Termination Date</label>
                <input
                  type="date"
                  value={terminationDate || ""}
                  onChange={(e) => setTerminationDate(e.target.value || null)}
                  className="w-full rounded border border-border px-3 py-2 focus:ring-2 focus:ring-primary outline-none bg-background"
                />
                <span className="text-xs text-muted-foreground">Schedule will stop on this date</span>
              </div>
              <div>
                <label className="text-sm text-foreground mb-1">Days of Week</label>
                <div className="flex gap-1 flex-wrap">
                  {[0, 1, 2, 3, 4, 5, 6].map((d) => (
                    <div
                      key={d}
                      className={`flex items-center gap-1 px-2 py-1 rounded ${
                        daysOfWeek.includes(d)
                          ? "bg-primary/20 text-primary"
                          : "text-muted-foreground/50"}
                        `}
                    >
                      <input
                        type="checkbox"
                        value={d}
                        checked={daysOfWeek.includes(d)}
                        onChange={() =>
                          setDaysOfWeek(
                            daysOfWeek.includes(d)
                              ? daysOfWeek.filter((x) => x !== d)
                              : [...daysOfWeek, d]
                          )
                        }
                        className="rounded w-3 h-3 border border-primary bg-primary"
                        />
                      <span className="text-[10px]">{dayLabels[d]}</span>
                    </div>
                  ))}
                </div>
                <p className="text-xs text-muted-foreground mt-2">
                  Selected days will post at the configured time slots
                </p>
              </div>
            </div>

            {/* Time Slots Preview */}
            {selectedCampaignId && (
              <div className="mt-3 p-3 rounded-xl border border-border bg-card">
                <h4 className="text-xs font-medium mb-2">Time Slots</h4>
                <p className="text-xs text-muted-foreground">
                  {clipsPerDay} clip(s) will post at these times on selected days:
                </p>
                <p className="text-xs font-mono text-primary">
                  {timeSlots
                    .map(
                      (slot, i) =>
                        `${slot}:00${i + 1 < timeSlots.length ? ", " : ""}`
                    )
                    .join(" ")}
                </p>
              </div>
            )}

            <button
              onClick={handleSaveSchedule}
              className="w-full rounded border border-primary bg-primary text-primary-foreground py-2 px-4 hover:bg-primary/90 transition-colors text-sm font-medium"
            >
              Save Schedule
            </button>
          </div>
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
      ) : (
        // Show instructions when no campaign selected
        <div className="mt-6 p-6 rounded-xl border border-border bg-card text-center">
          <h2 className="text-xl font-semibold mb-4">Select a Campaign</h2>
          <p className="text-muted-foreground mb-4">
            Choose a campaign from the dropdown above to configure its schedule.
            Schedule settings include clips per day, days of the week, time slots,
            campaign duration, target campaigns, and termination dates.
          </p>
          <p className="text-sm text-muted-foreground">
            <a href="/campaigns" className="text-primary hover:text-foreground">
              Go to Campaigns
            </a> to create or manage campaigns.
          </p>
        </div>
      )}
    </div>
  );
}