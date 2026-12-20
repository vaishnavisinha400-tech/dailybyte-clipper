/**
 * Type definitions for the DailyByte Clipper Dashboard.
 *
 * All data structures mirror those in ../data/ and localStorage keys.
 * Zero Content Rewards API connectivity - manual bridge only.
 */

// Campaign types
export interface CampaignRule {
  max_duration_sec: number;
  aspect_ratio: string;
  banned_words: string[];
  notes: string;
  brief_url?: string;
  drive_url?: string;
  assets_path?: string;
}

export interface ScheduleConfig {
  enabled: boolean;
  // Basic scheduling
  cron: string;
  timezone: string;
  // How many clips to produce per day
  clips_per_day: number;
  // How many clips per run (batch size)
  clips_per_run: number;
  // Advanced scheduling
  // Select which active campaign to schedule (empty = this campaign itself)
  target_campaign_id?: string;
  // Day-of-week selection (0=Sunday, 1=Monday, ..., 6=Saturday)
  days_of_week: number[];
  // Time slots for posting (hours in 24h format, count = clips_per_day)
  time_slots: number[];
  // Termination date (optional, ISO string; when set, scheduling stops after this date)
  termination_date?: string;
  // If true, schedule repeats indefinitely; if false, stops after termination_date
  recurring: boolean;
  // Total campaign duration in days (optional)
  campaign_duration_days?: number;
}

export interface Campaign {
  id: string;
  name: string;
  status: "active" | "paused" | "closed";
  pinned: boolean;
  rules: CampaignRule;
  schedule: ScheduleConfig;
  sources: string[];
}

// Published queue types
export interface PublishedClip {
  reel_url: string;
  campaign_id: string;
  campaign_name: string;
  posted_at: string;
  submitted: boolean;
  submitted_at: string | null;
  notes: string;
}

// UI State types
export interface DashboardState {
  campaigns: Campaign[];
  publishedQueue: PublishedClip[];
  filters: {
    campaignFilter: string | null;
    submittedFilter: "all" | "pending" | "submitted";
  };
}

// Action types for localStorage persistence
export type CampaignAction =
  | { type: "set_campaigns"; payload: Campaign[] }
  | { type: "update_campaign"; payload: { id: string; updates: Partial<Campaign> } }
  | { type: "toggle_submitted"; payload: { reel_url: string; submitted: boolean } };

export type QueueAction =
  | { type: "set_queue"; payload: PublishedClip[] }
  | { type: "update_clip"; payload: { reel_url: string; updates: Partial<PublishedClip> } };

// localStorage keys
export const LOCAL_STORAGE_KEYS = {
  CAMPAGNS: "dailybyte-campaigns",
  PUBLISHED_QUEUE: "dailybyte-published-queue",
} as const;

// API routes for Vercel deployment
export const API_ROUTES = {
  CAMPAIGNS: "/api/campaigns",
  PUBLISHED_QUEUE: "/api/published-queue",
  EXPORT_CAMPAIGNS: "/api/export/campaigns",
  EXPORT_QUEUE: "/api/export/published-queue",
} as const;