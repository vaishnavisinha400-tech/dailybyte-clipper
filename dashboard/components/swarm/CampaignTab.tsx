"use client";

import { useState } from "react";
import type { Campaign, EditorialMode, VideoSourceMode } from "@/lib/types";
import { convertScheduleToUtcCrons } from "@/lib/schedule-utils";

interface CampaignTabProps {
  campaigns: Campaign[];
  onSaveCampaigns: (updated: Campaign[]) => Promise<{ persistedToFile: boolean }>;
  onCampaignCreated: (campaign: Campaign) => void;
}

export function CampaignTab({
  campaigns,
  onSaveCampaigns,
  onCampaignCreated,
}: CampaignTabProps) {
  const [name, setName] = useState("");
  const [driveUrls, setDriveUrls] = useState<string[]>([""]);
  const [briefUrl, setBriefUrl] = useState("");
  const [ytChannelUrl, setYtChannelUrl] = useState("");
  const [videoSourceMode, setVideoSourceMode] = useState<VideoSourceMode>("yt_url");
  const [ytVideoInput, setYtVideoInput] = useState("");
  const [driveFolderAdded, setDriveFolderAdded] = useState(false);

  // Optional editorial fields compatible with data/state.json
  const [format, setFormat] = useState("");
  const [hookScore, setHookScore] = useState("");
  const [mode, setMode] = useState<EditorialMode>("explore");

  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [feedback, setFeedback] = useState<string | null>(null);

  const handleDriveUrlChange = (index: number, value: string) => {
    setDriveUrls((prev) => prev.map((u, i) => (i === index ? value : u)));
  };

  const handleAddDriveUrl = () => {
    setDriveUrls((prev) => [...prev, ""]);
  };

  const handleRemoveDriveUrl = (index: number) => {
    setDriveUrls((prev) => (prev.length > 1 ? prev.filter((_, i) => i !== index) : prev));
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setFeedback(null);

    const trimmedName = name.trim();
    if (!trimmedName) {
      setError("Campaign Name is required.");
      return;
    }

    const cleanedDriveUrls = driveUrls.map((u) => u.trim()).filter(Boolean);
    if (cleanedDriveUrls.length === 0) {
      setError("At least one Resource / Drive URL is required.");
      return;
    }

    const parsedYtUrls =
      videoSourceMode === "yt_url"
        ? ytVideoInput
            .split(/[\n,]+/)
            .map((u) => u.trim())
            .filter(Boolean)
        : [];

    if (videoSourceMode === "yt_url" && parsedYtUrls.length === 0) {
      setError("Enter at least one YouTube Video URL or switch to Drive Folder mode.");
      return;
    }

    const defaultDays = ["Mon", "Wed", "Fri"] as const;
    const defaultSlots = ["18:00"];
    const utcCrons = convertScheduleToUtcCrons([...defaultDays], defaultSlots, "IST");

    const parsedHook = hookScore.trim() ? Number(hookScore) : undefined;

    const newCampaign: Campaign = {
      id: crypto.randomUUID(),
      name: trimmedName,
      drive_urls: cleanedDriveUrls,
      brief_url: briefUrl.trim() || undefined,
      yt_channel_url: ytChannelUrl.trim() || undefined,
      video_source_mode: videoSourceMode,
      yt_video_urls: parsedYtUrls,
      drive_folder_added: videoSourceMode === "drive_folder" ? driveFolderAdded : false,
      schedule: {
        total_clips: 12,
        days: [...defaultDays],
        uploads_per_day: 1,
        time_slots: defaultSlots,
        timezone: "IST",
        utc_crons: utcCrons,
        enabled: true,
        cron: utcCrons[0] || "30 12 * * 1,3,5",
        days_of_week: [1, 3, 5],
        clips_per_day: 1,
        clips_per_run: 1,
        recurring: true,
      },
      status: "active",
      format: format.trim() || undefined,
      hook_score:
        parsedHook !== undefined && !Number.isNaN(parsedHook)
          ? parsedHook
          : undefined,
      mode,
      metrics: {
        views: null,
        shares: null,
        saves: null,
        avg_watch_sec: null,
      },
    };

    setSaving(true);
    const updated = [...campaigns, newCampaign];
    const result = await onSaveCampaigns(updated);
    setSaving(false);

    setName("");
    setDriveUrls([""]);
    setBriefUrl("");
    setYtChannelUrl("");
    setYtVideoInput("");
    setDriveFolderAdded(false);
    setFormat("");
    setHookScore("");
    setMode("explore");

    setFeedback(
      result.persistedToFile
        ? `Added "${newCampaign.name}" to campaigns.json & localStorage.`
        : `Added "${newCampaign.name}" to localStorage.`
    );
    onCampaignCreated(newCampaign);
  };

  return (
    <form onSubmit={handleSubmit} className="space-y-4">
      <div className="flex items-center justify-between border-b border-border pb-3">
        <div>
          <h2 className="text-base font-semibold text-foreground">New Campaign</h2>
          <p className="text-xs text-muted-foreground">
            Register campaign resources, brief, and video source mode.
          </p>
        </div>
      </div>

      {error && (
        <div className="rounded border border-destructive/40 bg-destructive/10 px-3 py-2 text-xs text-destructive">
          {error}
        </div>
      )}
      {feedback && (
        <div className="rounded border border-success/40 bg-success/10 px-3 py-2 text-xs text-success">
          {feedback}
        </div>
      )}

      {/* Campaign Name */}
      <div>
        <label className="block text-xs font-medium text-foreground mb-1">
          Campaign Name <span className="text-destructive">*</span>
        </label>
        <input
          type="text"
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder="e.g. Creator Clipping Wave"
          required
          className="w-full rounded border border-border bg-background px-3 py-2 text-sm text-foreground placeholder:text-muted-foreground focus:border-primary outline-none"
        />
      </div>

      {/* Resources / Drive URLs (dynamic multi-URL list, 1+) */}
      <div>
        <div className="flex items-center justify-between mb-1">
          <label className="text-xs font-medium text-foreground">
            Resources / Drive URLs <span className="text-destructive">*</span>
          </label>
          <button
            type="button"
            onClick={handleAddDriveUrl}
            className="rounded border border-primary/40 bg-primary/10 px-2 py-0.5 text-xs font-medium text-primary hover:bg-primary/20 transition-colors"
          >
            + Add
          </button>
        </div>
        <div className="space-y-2">
          {driveUrls.map((url, idx) => (
            <div key={idx} className="flex items-center gap-2">
              <input
                type="url"
                value={url}
                onChange={(e) => handleDriveUrlChange(idx, e.target.value)}
                placeholder={`https://drive.google.com/drive/folders/... (URL ${idx + 1})`}
                className="flex-1 rounded border border-border bg-background px-3 py-1.5 text-sm text-foreground placeholder:text-muted-foreground focus:border-primary outline-none"
              />
              {driveUrls.length > 1 && (
                <button
                  type="button"
                  onClick={() => handleRemoveDriveUrl(idx)}
                  className="rounded border border-border px-2.5 py-1.5 text-xs text-muted-foreground hover:border-destructive hover:text-destructive transition-colors"
                  title="Remove URL"
                >
                  Remove
                </button>
              )}
            </div>
          ))}
        </div>
      </div>

      {/* Brief & YT Channel URLs */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
        <div>
          <label className="block text-xs font-medium text-foreground mb-1">
            Brief / Page URL <span className="text-muted-foreground">(optional)</span>
          </label>
          <input
            type="url"
            value={briefUrl}
            onChange={(e) => setBriefUrl(e.target.value)}
            placeholder="https://..."
            className="w-full rounded border border-border bg-background px-3 py-1.5 text-sm text-foreground placeholder:text-muted-foreground focus:border-primary outline-none"
          />
        </div>
        <div>
          <label className="block text-xs font-medium text-foreground mb-1">
            YT Channel URL <span className="text-muted-foreground">(optional)</span>
          </label>
          <input
            type="url"
            value={ytChannelUrl}
            onChange={(e) => setYtChannelUrl(e.target.value)}
            placeholder="https://www.youtube.com/@..."
            className="w-full rounded border border-border bg-background px-3 py-1.5 text-sm text-foreground placeholder:text-muted-foreground focus:border-primary outline-none"
          />
        </div>
      </div>

      {/* YT Videos Source Toggle */}
      <div className="rounded-lg border border-border bg-background/50 p-3 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="text-xs font-medium text-foreground">YT Videos Source</span>
          <div className="inline-flex rounded border border-border bg-card p-0.5">
            <button
              type="button"
              onClick={() => setVideoSourceMode("yt_url")}
              className={`rounded px-2.5 py-1 text-xs font-medium transition-colors ${
                videoSourceMode === "yt_url"
                  ? "bg-primary text-primary-foreground"
                  : "text-muted-foreground hover:text-foreground"
              }`}
            >
              yt_url (Video URLs)
            </button>
            <button
              type="button"
              onClick={() => setVideoSourceMode("drive_folder")}
              className={`rounded px-2.5 py-1 text-xs font-medium transition-colors ${
                videoSourceMode === "drive_folder"
                  ? "bg-primary text-primary-foreground"
                  : "text-muted-foreground hover:text-foreground"
              }`}
            >
              drive_folder (Drive Folder)
            </button>
          </div>
        </div>

        {videoSourceMode === "yt_url" ? (
          <div>
            <label className="block text-xs text-muted-foreground mb-1">
              YouTube Video URLs (one per line or comma-separated)
            </label>
            <textarea
              rows={3}
              value={ytVideoInput}
              onChange={(e) => setYtVideoInput(e.target.value)}
              placeholder={"https://www.youtube.com/watch?v=...\nhttps://www.youtube.com/watch?v=..."}
              className="w-full rounded border border-border bg-background px-3 py-2 text-xs font-mono text-foreground placeholder:text-muted-foreground focus:border-primary outline-none"
            />
          </div>
        ) : (
          <label className="flex items-center gap-2.5 cursor-pointer select-none py-1">
            <input
              type="checkbox"
              checked={driveFolderAdded}
              onChange={(e) => setDriveFolderAdded(e.target.checked)}
              className="h-4 w-4 rounded border border-border bg-background accent-primary"
            />
            <span className="text-xs text-foreground">
              Added to Drive Folder (source videos placed in Drive folder above)
            </span>
          </label>
        )}
      </div>

      {/* Optional Editorial Fields (compatible with data/state.json) */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 rounded-lg border border-border bg-background/40 p-3">
        <div>
          <label className="block text-xs text-muted-foreground mb-1">
            Format <span className="opacity-70">(optional)</span>
          </label>
          <input
            type="text"
            value={format}
            onChange={(e) => setFormat(e.target.value)}
            placeholder="e.g. hot_take"
            className="w-full rounded border border-border bg-background px-2.5 py-1.5 text-xs text-foreground placeholder:text-muted-foreground focus:border-primary outline-none"
          />
        </div>
        <div>
          <label className="block text-xs text-muted-foreground mb-1">
            Hook Score <span className="opacity-70">(1-10)</span>
          </label>
          <input
            type="number"
            min={1}
            max={10}
            value={hookScore}
            onChange={(e) => setHookScore(e.target.value)}
            placeholder="8"
            className="w-full rounded border border-border bg-background px-2.5 py-1.5 text-xs text-foreground placeholder:text-muted-foreground focus:border-primary outline-none"
          />
        </div>
        <div>
          <label className="block text-xs text-muted-foreground mb-1">Mode</label>
          <select
            value={mode}
            onChange={(e) => setMode(e.target.value as EditorialMode)}
            className="w-full rounded border border-border bg-background px-2.5 py-1.5 text-xs text-foreground focus:border-primary outline-none"
          >
            <option value="explore">explore</option>
            <option value="exploit">exploit</option>
          </select>
        </div>
      </div>

      <button
        type="submit"
        disabled={saving}
        className="w-full rounded border border-primary bg-primary py-2 px-4 text-sm font-medium text-primary-foreground hover:bg-primary/90 disabled:opacity-60 transition-colors"
      >
        {saving ? "Saving Campaign..." : "Add Campaign"}
      </button>
    </form>
  );
}
