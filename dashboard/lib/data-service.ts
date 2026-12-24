/**
 * Data service for reading/writing campaign, pipeline state, and queue state.
 *
 * Uses Next.js API routes (/api/campaigns, /api/state) backed by ../data/
 * with localStorage persistence fallback for stateless environments.
 * Zero hardcoded campaign defaults.
 */
import {
  API_ROUTES,
  LOCAL_STORAGE_KEYS,
  type Campaign,
  type PipelineState,
  type PublishedClip,
} from "./types";
import { normalizeCampaign } from "./schedule-utils";

export async function fetchCampaigns(): Promise<Campaign[]> {
  try {
    const response = await fetch(API_ROUTES.CAMPAIGNS, { cache: "no-store" });
    if (response.ok) {
      const data = await response.json();
      const rawList = Array.isArray(data.campaigns)
        ? data.campaigns
        : Array.isArray(data)
          ? data
          : [];
      const normalized = rawList.map((item: Record<string, unknown>) =>
        normalizeCampaign(item)
      );
      if (typeof window !== "undefined") {
        localStorage.setItem(
          LOCAL_STORAGE_KEYS.CAMPAIGNS,
          JSON.stringify(normalized)
        );
      }
      return normalized;
    }
    const errBody = await response.text().catch(() => "");
    console.error(
      `Failed to fetch campaigns from API (${response.status}):`,
      errBody
    );
  } catch (error) {
    console.error("Failed to fetch campaigns from API:", error);
  }

  if (typeof window !== "undefined") {
    const stored = localStorage.getItem(LOCAL_STORAGE_KEYS.CAMPAIGNS);
    if (stored) {
      try {
        const parsed = JSON.parse(stored);
        if (Array.isArray(parsed)) {
          return parsed.map((item: Record<string, unknown>) =>
            normalizeCampaign(item)
          );
        }
      } catch (e) {
        console.error("Failed to parse stored campaigns:", e);
      }
    }
  }

  return [];
}

export async function saveCampaigns(
  campaigns: Campaign[]
): Promise<{ persistedToFile: boolean }> {
  const response = await fetch(API_ROUTES.CAMPAIGNS, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ campaigns }),
    cache: "no-store",
  });

  if (!response.ok) {
    let errorMessage = `Failed to save campaigns (HTTP ${response.status})`;
    try {
      const errData = (await response.json()) as {
        error?: string;
        message?: string;
      };
      if (errData?.error) errorMessage = errData.error;
      else if (errData?.message) errorMessage = errData.message;
    } catch {
      // Ignore JSON parse error on error response
    }
    throw new Error(errorMessage);
  }

  if (typeof window !== "undefined") {
    localStorage.setItem(
      LOCAL_STORAGE_KEYS.CAMPAIGNS,
      JSON.stringify(campaigns)
    );
  }

  return { persistedToFile: true };
}

export async function fetchPipelineState(): Promise<PipelineState> {
  try {
    const response = await fetch(API_ROUTES.STATE, { cache: "no-store" });
    if (response.ok) {
      const data = await response.json();
      return {
        processed_sources: Array.isArray(data.processed_sources)
          ? data.processed_sources
          : [],
        posted_clips: Array.isArray(data.posted_clips)
          ? data.posted_clips
          : [],
        daily_post_counts:
          data.daily_post_counts && typeof data.daily_post_counts === "object"
            ? data.daily_post_counts
            : {},
      };
    }
  } catch (error) {
    console.error("Failed to fetch pipeline state:", error);
  }

  return {
    processed_sources: [],
    posted_clips: [],
    daily_post_counts: {},
  };
}

export async function fetchPublishedQueue(): Promise<PublishedClip[]> {
  if (typeof window !== "undefined") {
    const stored = localStorage.getItem(LOCAL_STORAGE_KEYS.PUBLISHED_QUEUE);
    if (stored) {
      try {
        const parsed = JSON.parse(stored);
        if (Array.isArray(parsed)) return parsed;
      } catch (e) {
        console.error("Failed to parse stored published queue:", e);
      }
    }
  }
  return [];
}

export async function savePublishedQueue(queue: PublishedClip[]): Promise<void> {
  if (typeof window !== "undefined") {
    localStorage.setItem(
      LOCAL_STORAGE_KEYS.PUBLISHED_QUEUE,
      JSON.stringify(queue)
    );
  }
}

export function exportPublishedQueueJson(queue: PublishedClip[]): string {
  return JSON.stringify(
    {
      generated: new Date().toISOString(),
      version: "1.0.0",
      queue,
    },
    null,
    2
  );
}
