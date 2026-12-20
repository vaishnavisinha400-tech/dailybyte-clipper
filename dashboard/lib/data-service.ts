/**
 * Data service for reading/writing campaign and queue state.
 *
 * Reads from ../data/ relative to the project root.
 * Persists to localStorage in browser, and provides JSON export for Vercel deployments.
 */
import { Campaign } from "./types";

const PROJECT_ROOT = "/d/clip";

// Campaign data operations
export async function fetchCampaigns(): Promise<Campaign[]> {
  try {
    // Try to read from local state first
    const response = await fetch(`${PROJECT_ROOT}/data/campaigns.json`);
    if (!response.ok) throw new Error("Failed to fetch campaigns");
    const data = await response.json();
    return data.campaigns || data || [];
  } catch (error) {
    console.error("Failed to fetch campaigns:", error);
    // Return default state
    return [
      {
        id: "a2730f07-3202-4e24-8b92-9d7a34e29383",
        name: "TJR $100,000 Clipping Campaign",
        status: "closed",
        pinned: false,
        rules: {
          max_duration_sec: 60,
          aspect_ratio: "9:16",
          banned_words: [],
          notes: "Campaign closed — blocked from rendering and posting.",
        },
        schedule: {
          enabled: false,
          cron: "0 10 * * *",
          timezone: "Asia/Kolkata",
          max_clips_per_run: 1,
        },
        sources: [],
      },
    ];
  }
}

export async function saveCampaigns(campaigns: Campaign[]): Promise<void> {
  try {
    // Write to local project state
    const payload = { campaigns };
    await fetch(`${PROJECT_ROOT}/data/campaigns.json`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
  } catch (error) {
    console.error("Failed to save campaigns:", error);
    // Fallback to localStorage
    if (typeof window !== "undefined") {
      localStorage.setItem("dailybyte-campaigns", JSON.stringify(campaigns));
    }
  }
}

// Published queue data operations
export interface PublishedClip {
  reel_url: string;
  campaign_id: string;
  campaign_name: string;
  posted_at: string;
  submitted: boolean;
  submitted_at: string | null;
  notes: string;
}

export async function fetchPublishedQueue(): Promise<PublishedClip[]> {
  try {
    const response = await fetch(`${PROJECT_ROOT}/data/published_queue.json`);
    if (!response.ok) throw new Error("Failed to fetch published queue");
    const data = await response.json();
    return data || [];
  } catch (error) {
    console.error("Failed to fetch published queue:", error);
    return [];
  }
}

export async function savePublishedQueue(queue: PublishedClip[]): Promise<void> {
  try {
    await fetch(`${PROJECT_ROOT}/data/published_queue.json`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(queue),
    });
  } catch (error) {
    console.error("Failed to save published queue:", error);
    // Fallback to localStorage
    if (typeof window !== "undefined") {
      localStorage.setItem("dailybyte-published-queue", JSON.stringify(queue));
    }
  }
}

// LocalStorage sync for stateless Vercel deployments
export function syncFromLocalStorage(): void {
  if (typeof window === "undefined") return;

  const storedCampaigns = localStorage.getItem("dailybyte-campaigns");
  if (storedCampaigns) {
    try {
      // Merge: project state takes precedence, but localStorage provides backup
      JSON.parse(storedCampaigns);
      // We'll handle merge on read in fetchCampaigns
    } catch (e) {
      console.error("Failed to parse stored campaigns:", e);
    }
  }

  const storedQueue = localStorage.getItem("dailybyte-published-queue");
  if (storedQueue) {
    try {
      JSON.parse(storedQueue);
      // Queue will be merged on read
    } catch (e) {
      console.error("Failed to parse stored queue:", e);
    }
  }
}

// JSON export for Vercel (stateless persistence)
export function exportCampaignsJson(): string {
  // In production, this would be handled by the API route
  // For now, return the campaigns structure
  return JSON.stringify({
    generated: new Date().toISOString(),
    version: "1.0.0",
    campaigns: [],
  });
}

export function exportPublishedQueueJson(queue: PublishedClip[]): string {
  return JSON.stringify({
    generated: new Date().toISOString(),
    version: "1.0.0",
    queue,
  });
}