/**
 * Manual Bridge Queue view - shows pending submissions, submitted clips,
 * with Submitted checkbox and submitted_at toggle.
 * Flat minimalist styling, no gradients.
 */
"use client";

import { useState, useEffect } from "react";
import { fetchPublishedQueue, savePublishedQueue, exportPublishedQueueJson } from "@/lib/data-service";
import type { PublishedClip } from "@/lib/types";

export default function QueuePage() {
  const [queue, setQueue] = useState<PublishedClip[]>([]);

  useEffect(() => {
    async function loadQueue() {
      const data = await fetchPublishedQueue();
      setQueue(data);
    }
    loadQueue();
  }, []);

  const handleToggleSubmitted = async (reelUrl: string, submitted: boolean) => {
    const updated = queue.map((clip) =>
      clip.reel_url === reelUrl
        ? { ...clip, submitted, submitted_at: submitted ? new Date().toISOString() : null }
        : clip
    );
    await savePublishedQueue(updated);
    setQueue(updated);
  };

  return (
    <div className="max-w-7xl mx-auto p-4">
      <h1 className="text-2xl font-semibold mb-6">Manual Bridge Queue</h1>

      <div className="mt-6 mb-6">
        <span className="text-xs text-muted-foreground">Filter: All</span>
      </div>

      {queue.length === 0 && (
        <p className="text-muted-foreground text-sm mb-6">
          No clips in queue. Add submissions via the manual bridge workflow.
        </p>
      )}

      <div className="space-y-4">
        {queue.map((clip) => (
          <div
            key={clip.reel_url}
            className="rounded border border-border bg-card p-4 group-hover:border-primary/20 transition-colors"
          >
            <div className="flex items-center gap-3 mb-3">
              <span
                className={`text-base font-medium ${clip.submitted ? "text-success" : "text-foreground"} truncate max-w-xs`}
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

            <div className="grid grid-cols-2 gap-4 text-sm">
              <div>
                <label className="text-muted-foreground block mb-1">Reel URL</label>
                <a
                  href={clip.reel_url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="text-primary hover-underline focus-visible:text-primary"
                >
                  {clip.reel_url}
                </a>
              </div>
              <div>
                <label className="text-muted-foreground block mb-1">Posted At</label>
                <span className="font-mono text-muted-foreground">
                  {new Date(clip.posted_at).toLocaleString()}
                </span>
              </div>
            </div>

            {clip.submitted ? (
              <div>
                <label className="text-muted-foreground block mb-1">Submitted At</label>
                <span className="font-mono text-success">
                  {clip.submitted_at ? new Date(clip.submitted_at).toLocaleString() : "N/A"}
                </span>
              </div>
            ) : (
              <div>
                <label className="text-muted-foreground block mb-1">
                  <input
                    type="checkbox"
                    checked={false}
                    onChange={(e) =>
                      handleToggleSubmitted(clip.reel_url, e.target.checked)
                    }
                    className="rounded cursor-pointer accent-primary"
                  />
                  Mark as Submitted
                </label>
              </div>
            )}

            <p className="text-muted-foreground text-xs mt-2">
              {clip.notes || "No notes"}
            </p>
          </div>
        ))}
      </div>

      {/* Add New Submission Form */}
      <div className="mt-8 pt-8 border-t border-border">
        <h3 className="text-base font-medium mb-4">Add Submission</h3>
        <p className="text-sm text-muted-foreground mb-4">
          Manually add a reel URL to the publish queue for Content Rewards submission
        </p>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            const formData = new FormData(e.target as HTMLFormElement);
            const reelUrl = formData.get("reel_url") as string;
            const campaignName = formData.get("campaign_name") as string;
            const notes = formData.get("notes") as string || "";

            if (!reelUrl.trim()) return;

            const newClip: PublishedClip = {
              reel_url: reelUrl.trim(),
              campaign_id: "manual-bridge",
              campaign_name: campaignName.trim() || "Manual Bridge",
              posted_at: new Date().toISOString(),
              submitted: false,
              submitted_at: null,
              notes,
            };

            const updated = [newClip, ...queue];
            savePublishedQueue(updated).then(() => setQueue(updated));
            e.target.reset();
          }}
        >
          <div className="grid grid-cols-2 gap-3 mb-3">
            <input
              name="reel_url"
              type="url"
              placeholder="https://www.instagram.com/reel/..."
              className="rounded border border-border px-3 py-2 focus:ring-2 focus:ring-primary outline-none"
              required
            />
            <input
              name="campaign_name"
              type="text"
              placeholder="Campaign name"
              className="rounded border border-border px-3 py-2 focus:ring-2 focus:ring-primary outline-none"
            />
          </div>
          <textarea
            name="notes"
            placeholder="Notes about this submission..."
            className="rounded border border-border w-full px-3 py-2 focus:ring-2 focus:ring-primary outline-none resize-y"
          ></textarea>
          <button
            type="submit"
            className="w-full rounded border border-primary bg-primary text-primary-foreground py-2 px-4 hover:bg-primary/90 transition-colors"
          >
            Add to Queue
          </button>
        </form>
      </div>

      {/* JSON Export */}
      <div className="mt-6">
        <button
          onClick={() => {
            const json = exportPublishedQueueJson(queue);
            const blob = new Blob([json], { type: "application/json" });
            const url = URL.createObjectURL(blob);
            const a = document.createElement("a");
            a.href = url;
            a.download = "published_queue.json";
            a.click();
            URL.revokeObjectURL(url);
          }}
          className="rounded border border-secondary bg-secondary/10 text-secondary py-2 px-4 hover:bg-secondary/20 transition-colors"
        >
          Export published_queue.json
        </button>
      </div>
    </div>
  );
}