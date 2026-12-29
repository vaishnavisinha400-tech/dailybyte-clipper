/**
 * Server-side data layer: reads pipeline JSON from the GitHub repo.
 * Public repo -> raw URL works token-free; GITHUB_TOKEN (server env only)
 * is used when present for fresher reads. Missing files (404) resolve to
 * null so pages render designed empty states instead of crashing.
 */
import { cacheLife } from "next/cache";

const OWNER = "vaishnavisinha400-tech";
const REPO = "dailybyte-clipper";
const BRANCH = "main";

export interface RepoFile<T> {
  data: T | null;
  fetchedAt: string;
  missing: boolean;
}

export async function fetchRepoJson<T>(path: string): Promise<RepoFile<T>> {
  "use cache";
  cacheLife("minutes");
  const fetchedAt = new Date().toISOString();
  const token = process.env.GITHUB_TOKEN;
  try {
    const res = token
      ? await fetch(
          `https://api.github.com/repos/${OWNER}/${REPO}/contents/${path}?ref=${BRANCH}`,
          {
            headers: {
              Authorization: `Bearer ${token}`,
              Accept: "application/vnd.github.raw+json",
              "X-GitHub-Api-Version": "2022-11-28",
              "User-Agent": "dailybyte-command-center",
            },
          }
        )
      : await fetch(
          `https://raw.githubusercontent.com/${OWNER}/${REPO}/${BRANCH}/${path}`,
        );
    if (res.status === 404) return { data: null, fetchedAt, missing: true };
    if (!res.ok) return { data: null, fetchedAt, missing: false };
    return { data: (await res.json()) as T, fetchedAt, missing: false };
  } catch {
    return { data: null, fetchedAt, missing: false };
  }
}

export interface PostedClip {
  date?: string;
  timestamp?: string;
  campaign_id?: string;
  campaign_title?: string;
  reel_permalink?: string;
  submitted?: boolean;
  submission_status?: string;
  cr_campaign_id?: string;
  submit_attempts?: number;
  last_submit_error?: string;
  last_submit_attempt_at?: string;
  hook_title?: string;
  title?: string;
  slot?: string;
  [k: string]: unknown;
}
export interface PipelineStateFile {
  posted_clips?: PostedClip[];
  daily_post_counts?: Record<string, number>;
  pending_submissions?: unknown[];
  slot_ledger?: Record<string, unknown>;
  [k: string]: unknown;
}
export interface CampaignFile {
  generated?: string;
  campaigns?: CampaignRecord[];
}
export interface CampaignRecord {
  id: string;
  name: string;
  status?: string;
  brief_url?: string;
  rpm_usd?: number;
  rate_per_1k_usd?: number;
  budget_usd?: number;
  schedule?: {
    days?: string[];
    time_slots?: string[];
    total_clips?: number;
    uploads_per_day?: number;
    enabled?: boolean;
  };
  rules?: { notes?: string; brief_url?: string };
  [k: string]: unknown;
}
export interface InsightRecord {
  permalink?: string;
  reel_permalink?: string;
  media_id?: string;
  campaign_id?: string;
  views?: number;
  plays?: number;
  reach?: number;
  likes?: number;
  comments?: number;
  shares?: number;
  saved?: number;
  saves?: number;
  avg_watch_sec?: number;
  watch_time_sec?: number;
  collected_at?: string;
  date?: string;
  [k: string]: unknown;
}
export type InsightsFile =
  | InsightRecord[]
  | { reels?: InsightRecord[]; insights?: InsightRecord[]; [k: string]: unknown };
export interface BufferFile {
  clips?: BufferClip[];
  queue?: BufferClip[];
  [k: string]: unknown;
}
export interface BufferClip {
  title?: string;
  hook_title?: string;
  campaign_id?: string;
  campaign_title?: string;
  created_at?: string;
  expires_at?: string;
  [k: string]: unknown;
}
export interface IgTokenState {
  expires_at?: string;
  last_refresh_at?: string;
  refreshed_at?: string;
  [k: string]: unknown;
}

export function normalizeInsights(f: InsightsFile | null): InsightRecord[] {
  if (!f) return [];
  if (Array.isArray(f)) return f;
  if (Array.isArray(f.reels)) return f.reels;
  if (Array.isArray(f.insights)) return f.insights;
  return Object.values(f).filter(
    (v): v is InsightRecord =>
      typeof v === "object" && v !== null && !Array.isArray(v)
  );
}
export function normalizeBuffer(
  f: BufferFile | BufferClip[] | null
): BufferClip[] {
  if (!f) return [];
  if (Array.isArray(f)) return f;
  return f.clips ?? f.queue ?? [];
}

export async function loadCommandData() {
  const [state, campaigns, insights, buffer, igToken] = await Promise.all([
    fetchRepoJson<PipelineStateFile>("data/state.json"),
    fetchRepoJson<CampaignFile>("data/campaigns.json"),
    fetchRepoJson<InsightsFile>("data/insights.json"),
    fetchRepoJson<BufferFile | BufferClip[]>("data/buffer_queue.json"),
    fetchRepoJson<IgTokenState>("data/ig_token_state.json"),
  ]);
  return {
    state: state.data,
    campaigns: campaigns.data?.campaigns ?? [],
    campaignsGenerated: campaigns.data?.generated ?? null,
    insights: normalizeInsights(insights.data),
    insightsMissing: insights.missing,
    buffer: normalizeBuffer(buffer.data),
    bufferMissing: buffer.missing,
    igToken: igToken.data,
    fetchedAt: state.fetchedAt,
  };
}
export type CommandData = Awaited<ReturnType<typeof loadCommandData>>;
