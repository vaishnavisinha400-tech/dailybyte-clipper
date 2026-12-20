/**
 * Campaign Control view - lists, adds, toggles, and drops campaigns.
 * Flat minimalist styling with oklch color variables.
 */
"use client";

import { useState, useEffect } from "react";
import { fetchCampaigns, saveCampaigns } from "@/lib/data-service";
import type { Campaign } from "@/lib/types";

export default function CampaignsPage() {
  const [campaigns, setCampaigns] = useState<Campaign[]>([]);
  const [newCampaignName, setNewCampaignName] = useState("");
  const [newBriefUrl, setNewBriefUrl] = useState("");
  const [newDriveUrl, setNewDriveUrl] = useState("");
  const [newSourceUrl, setNewSourceUrl] = useState("");
  const [newAssetPath, setNewAssetPath] = useState("");
  const [newClipsPerDay, setNewClipsPerDay] = useState("2");
  const [newClipsPerRun, setNewClipsPerRun] = useState("4");
  const [newCampaignDuration, setNewCampaignDuration] = useState("30");
  const [selectedDaysOfWeek, setSelectedDaysOfWeek] = useState<number[]>([1, 3, 5]);
  const [newTargetCampaignId, setNewTargetCampaignId] = useState<string>("");
  const [newTerminationDate, setNewTerminationDate] = useState<string | null>(null);
  const [showDropModal, setShowDropModal] = useState(false);
  const [dropCampaignId, setDropCampaignId] = useState<string | null>(null);

  useEffect(() => {
    async function loadCampaigns() {
      const data = await fetchCampaigns();
      setCampaigns(data as Campaign[]);
    }
    loadCampaigns();
  }, []);

  const handleSave = async () => {
    if (!newCampaignName.trim()) return;

    // Generate time slots based on clips_per_day: first slot at 10am, second at 2pm, etc.
    const clipsPerDay = Math.max(1, Number(newClipsPerDay) || 2);
    const timeSlots: number[] = [];
    for (let i = 0; i < clipsPerDay; i++) {
      timeSlots.push(10 + i * 4); // 10am, 2pm, 6pm, etc.
    }

    const newCampaign: Campaign = {
      id: crypto.randomUUID(),
      name: newCampaignName.trim(),
      status: "active" as const,
      pinned: false,
      rules: {
        max_duration_sec: 60,
        aspect_ratio: "9:16",
        banned_words: [],
        notes: "Campaign created via Web UI",
        brief_url: newBriefUrl.trim() || undefined,
        drive_url: newDriveUrl.trim() || undefined,
        assets_path: newAssetPath.trim() || undefined,
      },
      schedule: {
        enabled: true,
        cron: "0 10 * * *",
        timezone: "Asia/Kolkata",
        clips_per_day: clipsPerDay,
        clips_per_run: Math.max(1, Number(newClipsPerRun) || clipsPerDay * 2),
        days_of_week: selectedDaysOfWeek,
        time_slots: timeSlots,
        recurring: true,
        campaign_duration_days: Number(newCampaignDuration) || 30,
        target_campaign_id: newTargetCampaignId || undefined,
        termination_date: newTerminationDate || undefined,
      },
      sources: newSourceUrl.trim() ? [newSourceUrl.trim()] : [],
    };

    const updated: Campaign[] = [...campaigns, newCampaign];
    await saveCampaigns(updated);
    setCampaigns(updated);
    setNewCampaignName("");
    setNewBriefUrl("");
    setNewDriveUrl("");
    setNewSourceUrl("");
    setNewAssetPath("");
  };

  const handleToggle = async (campaignId: string, newStatus: "active" | "paused" | "closed") => {
    const updated = campaigns.map((c) =>
      c.id === campaignId ? { ...c, status: newStatus } : c
    );
    await saveCampaigns(updated);
    setCampaigns(updated as Campaign[]);
  };

  const handleDrop = async () => {
    if (!dropCampaignId) return;
    const updated = campaigns.filter((c) => c.id !== dropCampaignId);
    await saveCampaigns(updated);
    setCampaigns(updated);
    setShowDropModal(false);
    setDropCampaignId(null);
  };

  return (
    <div className="max-w-7xl mx-auto p-4">
      <h1 className="text-2xl font-semibold mb-6">Campaign Control</h1>

      {/* Add New Campaign Form */}
      <div className="rounded-xl border border-border bg-card p-4 mb-6">
        <h2 className="text-base font-medium mb-3">Add New Campaign & Resources</h2>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3 mb-3">
          <div>
            <label className="text-xs text-muted-foreground block mb-1">
              Campaign Name *
            </label>
            <input
              value={newCampaignName}
              onChange={(e) => setNewCampaignName(e.target.value)}
              placeholder="e.g. Reach Clipping - Read Campaign"
              className="w-full rounded border border-border px-3 py-2 text-sm focus:ring-2 focus:ring-primary outline-none bg-background"
            />
          </div>
          <div>
            <label className="text-xs text-muted-foreground block mb-1">
              Source Video URL (YouTube)
            </label>
            <input
              value={newSourceUrl}
              onChange={(e) => setNewSourceUrl(e.target.value)}
              placeholder="https://www.youtube.com/watch?v=..."
              className="w-full rounded border border-border px-3 py-2 text-sm focus:ring-2 focus:ring-primary outline-none bg-background"
            />
          </div>
          <div>
            <label className="text-xs text-muted-foreground block mb-1">
              Brief / Guidelines Link
            </label>
            <input
              value={newBriefUrl}
              onChange={(e) => setNewBriefUrl(e.target.value)}
              placeholder="https://reachclipping.whop.site/brief/..."
              className="w-full rounded border border-border px-3 py-2 text-sm focus:ring-2 focus:ring-primary outline-none bg-background"
            />
          </div>
          <div>
            <label className="text-xs text-muted-foreground block mb-1">
              Google Drive Assets Folder
            </label>
            <input
              value={newDriveUrl}
              onChange={(e) => setNewDriveUrl(e.target.value)}
              placeholder="https://drive.google.com/drive/folders/..."
              className="w-full rounded border border-border px-3 py-2 text-sm focus:ring-2 focus:ring-primary outline-none bg-background"
            />
          </div>
          <div className="md:col-span-2">
            <label className="text-xs text-muted-foreground block mb-1">
              Local Asset Path (Logos, Overlays, Wordmarks)
            </label>
            <input
              value={newAssetPath}
              onChange={(e) => setNewAssetPath(e.target.value)}
              placeholder="C:\Users\dell\Downloads\Read_Wordmark_Mono_white.png"
              className="w-full rounded border border-border px-3 py-2 text-sm focus:ring-2 focus:ring-primary outline-none bg-background"
            />
          </div>
        </div>

        {/* Schedule Configuration */}
        <div className="mt-4 rounded-xl border border-border bg-card p-4 mb-3">
          <h3 className="text-sm font-medium mb-3">Schedule Configuration</h3>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
            <div>
              <label className="text-muted-foreground block mb-1">Enabled</label>
              <div className="flex items-center gap-2">
                <input
                  type="checkbox"
                  checked={true}
                  onChange={() => {}}
                  className="rounded border border-border bg-background w-4 h-4"
                />
                <span className="text-foreground">Always active</span>
              </div>
            </div>
            <div>
              <label className="text-muted-foreground block mb-1">Clips per Day</label>
              <input
                type="number"
                value={newClipsPerDay}
                min={1}
                max={5}
                onChange={(e) => setNewClipsPerDay(e.target.value)}
                className="w-full rounded border border-border px-2 py-1 text-center focus:ring-2 focus:ring-primary outline-none bg-background"
              />
              <span className="text-muted-foreground text-[10px]">Max clips to produce each selected day</span>
            </div>
            <div>
              <label className="text-muted-foreground block mb-1">Clips per Run</label>
              <input
                type="number"
                value={newClipsPerRun}
                min={1}
                max={20}
                onChange={(e) => setNewClipsPerRun(e.target.value)}
                className="w-full rounded border border-border px-2 py-1 text-center focus:ring-2 focus:ring-primary outline-none bg-background"
              />
              <span className="text-muted-foreground text-[10px]">Clips to produce per scheduling run</span>
            </div>
            <div>
              <label className="text-muted-foreground block mb-1">Campaign Duration (days)</label>
              <input
                type="number"
                value={newCampaignDuration}
                min={1}
                max={365}
                onChange={(e) => setNewCampaignDuration(e.target.value)}
                className="w-full rounded border border-border px-2 py-1 text-center focus:ring-2 focus:ring-primary outline-none bg-background"
              />
              <span className="text-muted-foreground text-[10px]">Total days this campaign will run</span>
            </div>
          </div>

          {/* Target Campaign & Termination Date */}
          <div className="mt-3 p-3 rounded-xl border border-border bg-card">
            <h4 className="text-xs font-medium mb-2">Schedule Target</h4>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
              <div>
                <label className="text-muted-foreground block mb-1">Target Campaign</label>
                <select
                  value={newTargetCampaignId}
                  onChange={(e) => setNewTargetCampaignId(e.target.value)}
                  className="w-full rounded border border-border px-2 py-1 text-center focus:ring-2 focus:ring-primary outline-none bg-background"
                >
                  <option value="">None (this campaign)</option>
                  {campaigns.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="text-muted-foreground block mb-1">Termination Date</label>
                <input
                  type="date"
                  value={newTerminationDate || ""}
                  onChange={(e) => setNewTerminationDate(e.target.value)}
                  className="w-full rounded border border-border px-2 py-1 text-center focus:ring-2 focus:ring-primary outline-none bg-background"
                />
                <span className="text-xs text-muted-foreground">Schedule will stop on this date</span>
              </div>
            </div>
          </div>

          {/* Days of Week Selection */}
          <div className="mt-3 p-3 rounded-xl border border-border bg-card">
            <h4 className="text-xs font-medium mb-2">Days of Week</h4>
            <div className="flex gap-1 flex-wrap">
              {[0, 1, 2, 3, 4, 5, 6].map((d) => (
                <div
                  key={d}
                  className={`flex items-center gap-1 px-2 py-1 rounded ${
                    selectedDaysOfWeek.includes(d) ? "bg-primary/20 text-primary" : "text-muted-foreground/50"}
                  `}
                >
                  <input
                    type="checkbox"
                    value={d}
                    checked={selectedDaysOfWeek.includes(d)}
                    onChange={() => setSelectedDaysOfWeek(
                      selectedDaysOfWeek.includes(d)
                        ? selectedDaysOfWeek.filter(x => x !== d)
                        : [...selectedDaysOfWeek, d]
                    )}
                    className="rounded w-3 h-3 border border-primary bg-primary"
                  />
                  <span className="text-[10px]">{["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"][d]}</span>
                </div>
              ))}
            </div>
            <p className="text-xs text-muted-foreground mt-2">
              Selected days will post at the configured time slots
            </p>
          </div>

          {/* Time Slots Preview - show for the newly created campaign */}
          {newCampaignName.trim() && selectedDaysOfWeek.length > 0 && (
            <div className="mt-3 p-3 rounded-xl border border-border bg-card">
              <h4 className="text-xs font-medium mb-2">Time Slots</h4>
              <p className="text-xs text-muted-foreground">
                {/* Compute time slots based on clips_per_day: first slot at 10am, second at 2pm, etc. */}
                {(() => {
                  const clipsPerDay = Math.max(1, Number(newClipsPerDay) || 2);
                  const timeSlots = [];
                  for (let i = 0; i < clipsPerDay; i++) {
                    timeSlots.push(10 + i * 4);
                  }
                  return timeSlots.map((slot, i) => (
                    <span key={i} className="mr-2 bg-primary/20 text-primary px-2 py-1 rounded">
                      {slot}:00 {"↓" + (i + 1 < timeSlots.length ? ", " : "")}
                    </span>
                  ));
                })()}
              </p>
              <p className="text-xs text-muted-foreground">
                {newClipsPerDay} clip(s) will post at these times on selected days
              </p>
            </div>
          )}
        </div>

        <button
          onClick={handleSave}
          className="w-full rounded border border-primary bg-primary text-primary-foreground py-2 px-4 hover:bg-primary/90 transition-colors text-sm font-medium"
        >
          Create Campaign with Resources
        </button>
      </div>

      {/* Campaigns List */}
      <div className="mt-6 space-y-3">
        {campaigns.length === 0 && (
          <p className="text-muted-foreground text-sm">
            No campaigns found. Add one above to get started.
          </p>
        )}

        {campaigns.map((campaign) => (
          <div
            key={campaign.id}
            className="rounded border border-border bg-card p-4 group-hover:border-primary/20 transition-colors"
          >
            <div className="flex items-center justify-between mb-2">
              <div className="flex items-center gap-3">
                <span
                  className={`text-base font-medium ${campaign.status === "closed" ? "text-muted-foreground" : "text-foreground"}`}
                >
                  {campaign.name}
                </span>
                <span
                  className={`px-2 py-0.5 text-xs rounded ${
                    campaign.status === "closed"
                      ? "bg-muted/30 text-muted-foreground"
                      : campaign.status === "paused"
                        ? "bg-warning/10 text-warning"
                        : "bg-primary/10 text-primary"
                  }`}
                >
                  {campaign.status}
                </span>
              </div>
              <div className="flex items-center gap-2">
                {campaign.status !== "closed" && (
                  <button
                    onClick={() => handleToggle(campaign.id, campaign.status === "active" ? "paused" : "active")}
                    className="text-xs rounded border border-primary bg-primary/10 text-primary py-1 px-2 hover:bg-primary/20 transition-colors"
                    title={campaign.status === "active" ? "Pause campaign" : "Activate campaign"}
                  >
                    {campaign.status === "active" ? "Pause" : "Activate"}
                  </button>
                )}
                {campaign.status !== "closed" && (
                  <button
                    onClick={() => {
                      setDropCampaignId(campaign.id);
                      setShowDropModal(true);
                    }}
                    className="text-xs rounded border border-destructive bg-destructive/10 text-destructive py-1 px-2 hover:bg-destructive/20 transition-colors"
                    title="Drop campaign"
                  >
                    ⨉ Drop
                  </button>
                )}
              </div>
            </div>

            {/* Campaign Resources & Links */}
            <div className="text-xs text-muted-foreground space-y-2 mt-3 border-t border-border pt-3">
              <div className="flex flex-wrap gap-2 items-center">
                {campaign.rules?.brief_url && (
                  <a
                    href={campaign.rules.brief_url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md border border-primary/20 bg-primary/10 text-primary hover:bg-primary/20 transition-colors font-medium"
                  >
                    <span>📋 Brief / Guidelines</span>
                  </a>
                )}
                {campaign.rules?.drive_url && (
                  <a
                    href={campaign.rules.drive_url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md border border-border bg-muted/20 text-foreground hover:bg-muted/40 transition-colors font-medium"
                  >
                    <span>📁 Google Drive Assets</span>
                  </a>
                )}
                {campaign.sources && campaign.sources.length > 0 && (
                  campaign.sources.map((s, idx) => (
                    <a
                      key={idx}
                      href={s}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md border border-red-500/20 bg-red-500/10 text-red-600 dark:text-red-400 hover:bg-red-500/20 transition-colors font-medium"
                    >
                      <span>▶ YouTube Source</span>
                    </a>
                  ))
                )}
              </div>

              {campaign.rules?.assets_path && (
                <div className="flex items-center gap-1.5 text-muted-foreground font-mono text-[11px] bg-muted/10 p-1.5 rounded border border-border">
                  <span className="font-semibold text-foreground shrink-0">Local Asset:</span>
                  <span className="truncate">{campaign.rules.assets_path}</span>
                </div>
              )}

              {campaign.rules?.notes && (
                <div className="text-muted-foreground text-[11px]">
                  <span className="font-semibold text-foreground">Notes:</span> {campaign.rules.notes}
                </div>
              )}
            </div>
          </div>
        ))}
      </div>

      {/* Drop Confirmation Modal */}
      {showDropModal && (
        <div
          className="fixed inset-0 bg-black/50 backdrop-blur-sm z-50 flex items-center justify-center"
        >
          <div
            className="rounded-xl border border-border bg-card p-8 max-w-sm w-full border2"
            style={{ borderColor: "var(--border)" }}
          >
            <h3 className="text-xl font-semibold mb-4">Confirm Drop</h3>
            <p className="text-muted-foreground mb-6">
              Are you sure you want to drop campaign{" "}
              {dropCampaignId ?
                campaigns.find((c) => c.id === dropCampaignId)?.name || "this" : "this"}{" "}
              campaign?</p>
            <div className="flex gap-3 pt-4">
              <button
                onClick={() => setShowDropModal(false)}
                className="flex-1 rounded border border-border bg-white text-primary py-2 px-4 hover:bg-gray-100 transition-colors"
              >
                Cancel
              </button>
              <button
                onClick={handleDrop}
                className="rounded border border-destructive bg-destructive text-destructive-foreground py-2 px-4 hover:bg-destructive/90 transition-colors"
              >
                Drop Campaign
              </button>
            </div>
          </div>
        </div>
      )}

      {/* JSON Export Section */}
      <div className="mt-8 pt-8 border-t border-border">
        <h3 className="text-base font-medium mb-4">Export</h3>
        <div className="flex gap-3">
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
            className="rounded border border-secondary bg-secondary/10 text-secondary py-2 px-4 hover:bg-secondary/20 transition-colors"
          >
            Copy JSON
          </button>
        </div>
      </div>
    </div>
  );
}