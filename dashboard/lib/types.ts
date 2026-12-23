/**
 * Type definitions for the DailyByte Clipper Dashboard.
 *
 * All data structures mirror those in ../data/ and localStorage keys.
 * Zero hardcoded campaign defaults.
 */

export type CampaignStatus = "active" | "paused" | "removed";
export type VideoSourceMode = "yt_url" | "drive_folder";
export type DayOfWeek = "Mon" | "Tue" | "Wed" | "Thu" | "Fri" | "Sat" | "Sun";
export type EditorialMode = "explore" | "exploit";

export interface CampaignMetrics {
  views: number | null;
  shares: number | null;
  saves: number | null;
  avg_watch_sec: number | null;
}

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
  total_clips: number;
  days: DayOfWeek[];
  uploads_per_day: number;
  time_slots: string[]; // HH:MM in 24h format, length === uploads_per_day
  timezone: string; // e.g. "IST", "UTC"
  utc_crons?: string[]; // GitHub Actions UTC cron expressions
  // Legacy compatibility fields for existing scripts/workflows
  enabled?: boolean;
  cron?: string;
  days_of_week?: number[];
  clips_per_day?: number;
  clips_per_run?: number;
  recurring?: boolean;
  campaign_duration_days?: number;
  target_campaign_id?: string;
  termination_date?: string;
}

export interface Campaign {
  id: string;
  name: string;
  drive_urls: string[];
  brief_url?: string;
  yt_channel_url?: string;
  video_source_mode: VideoSourceMode;
  yt_video_urls: string[];
  drive_folder_added?: boolean;
  schedule: ScheduleConfig;
  status: CampaignStatus;
  // Optional editorial fields compatible with data/state.json
  format?: string;
  hook_score?: number;
  mode?: EditorialMode;
  metrics?: CampaignMetrics;
  // Legacy compatibility fields
  pinned?: boolean;
  rules?: CampaignRule;
  sources?: string[];
}

export interface PostedClipState {
  date: string;
  timestamp: string;
  source_id: string;
  campaign_id: string;
  campaign_title?: string;
  reel_permalink: string;
  submitted: boolean;
  format?: string;
  hook_score?: number;
  mode?: EditorialMode;
  metrics?: CampaignMetrics;
}

export interface PipelineState {
  processed_sources: string[];
  posted_clips: PostedClipState[];
  daily_post_counts: Record<string, number>;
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

// localStorage keys
export const LOCAL_STORAGE_KEYS = {
  CAMPAIGNS: "dailybyte-campaigns",
  PUBLISHED_QUEUE: "dailybyte-published-queue",
} as const;

// API routes
export const API_ROUTES = {
  CAMPAIGNS: "/api/campaigns",
  STATE: "/api/state",
  PUBLISHED_QUEUE: "/api/published-queue",
} as const;
