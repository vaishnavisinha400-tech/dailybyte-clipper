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

    const notesParts = [];
    if (newBriefUrl.trim()) notesParts.push(`Brief: ${newBriefUrl.trim()}`);
    if (newDriveUrl.trim()) notesParts.push(`Drive: ${newDriveUrl.trim()}`);
    if (newAssetPath.trim()) notesParts.push(`Logo/Asset: ${newAssetPath.trim()}`);

    const newCampaign: Campaign = {
      id: crypto.randomUUID(),
      name: newCampaignName.trim(),
      status: "active" as const,
      pinned: false,
      rules: {
        max_duration_sec: 60,
        aspect_ratio: "9:16",
        banned_words: [],
        notes: notesParts.join(" | "),
      },
      schedule: {
        enabled: true,
        cron: "0 10 * * *",
        timezone: "Asia/Kolkata",
        max_clips_per_run: 1,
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

            {/* Campaign Resources & Rules */}
            <div className="text-xs text-muted-foreground space-y-1 mt-2 border-t border-border pt-2">
              {campaign.sources && campaign.sources.length > 0 && (
                <div>
                  <span className="font-semibold text-foreground">Source Video:</span>{" "}
                  {campaign.sources.map((s, idx) => (
                    <a key={idx} href={s} target="_blank" rel="noopener noreferrer" className="text-primary hover:underline ml-1">
                      {s}
                    </a>
                  ))}
                </div>
              )}
              {campaign.rules?.notes && (
                <div>
                  <span className="font-semibold text-foreground">Resources / Notes:</span>{" "}
                  <span className="text-foreground/80">{campaign.rules.notes}</span>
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