export const SLOTS = ["18:00", "22:00"] as const;

export function istNow(now = new Date()): Date {
  return new Date(now.toLocaleString("en-US", { timeZone: "Asia/Calcutta" }));
}
export function istDateKey(now = new Date()): string {
  const d = istNow(now);
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
}
/** Next 18:00/22:00 IST slot as a real instant. */
export function nextSlot(now = new Date()): { label: string; at: Date } {
  const ist = istNow(now);
  for (const label of SLOTS) {
    const [h, m] = label.split(":").map(Number);
    const cand = new Date(ist);
    cand.setHours(h, m, 0, 0);
    if (cand.getTime() > ist.getTime())
      return { label, at: new Date(now.getTime() + (cand.getTime() - ist.getTime())) };
  }
  const [h, m] = SLOTS[0].split(":").map(Number);
  const cand = new Date(ist);
  cand.setDate(cand.getDate() + 1);
  cand.setHours(h, m, 0, 0);
  return {
    label: `${SLOTS[0]} tomorrow`,
    at: new Date(now.getTime() + (cand.getTime() - ist.getTime())),
  };
}
export function fmtNum(n: number | undefined | null): string {
  if (n === undefined || n === null || Number.isNaN(n)) return "—";
  return new Intl.NumberFormat("en-IN", { notation: n >= 10000 ? "compact" : "standard", maximumFractionDigits: 1 }).format(n);
}
export function fmtMoney(n: number | undefined | null): string {
  if (n === undefined || n === null || Number.isNaN(n)) return "—";
  return `$${n.toFixed(2)}`;
}
export function timeAgo(iso: string | undefined | null): string {
  if (!iso) return "unknown";
  const ms = Date.now() - new Date(iso).getTime();
  if (Number.isNaN(ms)) return "unknown";
  const min = Math.round(ms / 60000);
  if (min < 1) return "just now";
  if (min < 60) return `${min}m ago`;
  const h = Math.round(min / 60);
  if (h < 48) return `${h}h ago`;
  return `${Math.round(h / 24)}d ago`;
}
export function daysFrom(iso: string, refIso: string): number {
  return Math.floor((new Date(iso).getTime() - new Date(refIso).getTime()) / 86400000);
}
export function clipTitle(c: { hook_title?: string; title?: string; campaign_title?: string; campaign_id?: string }): string {
  return c.hook_title || c.title || c.campaign_title || c.campaign_id || "Untitled clip";
}

/**
 * Derived Content Rewards submission state — mirrors
 * cloud_clipper/state.py::submission_status exactly.
 * "actionable" is the only auto-retry bucket (real CR UUID, <=7 days,
 * attempts <5). "manual" needs a human; "expired" is dead backlog.
 * Neither counts as actionable pending.
 */
export type SubmissionStatus = "submitted" | "actionable" | "manual" | "expired";

export interface SubmissionClip {
  submitted?: boolean;
  submission_status?: string;
  reel_permalink?: string;
  timestamp?: string;
  campaign_id?: string;
  cr_campaign_id?: string;
  submit_attempts?: number;
}

const CR_UUID_RE =
  /^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$/;

export function submissionStatus(
  clip: SubmissionClip,
  now: Date = new Date()
): SubmissionStatus {
  const explicit = (clip.submission_status ?? "").trim().toLowerCase();
  if (clip.submitted || explicit === "submitted" || explicit === "manual_submitted")
    return "submitted";
  if (explicit === "manual" || explicit === "expired") return explicit;
  if (!clip.reel_permalink) return "manual";
  const ts = clip.timestamp ? new Date(clip.timestamp).getTime() : NaN;
  if (Number.isNaN(ts)) return "manual";
  if (ts < now.getTime() - 7 * 86400000) return "expired";
  const crId = clip.cr_campaign_id || clip.campaign_id || "";
  if (!CR_UUID_RE.test(crId)) return "manual";
  if ((clip.submit_attempts ?? 0) >= 5) return "manual";
  return "actionable";
}

export function submissionCounts(
  clips: SubmissionClip[],
  now: Date = new Date()
): Record<SubmissionStatus, number> {
  const counts: Record<SubmissionStatus, number> = {
    submitted: 0,
    actionable: 0,
    manual: 0,
    expired: 0,
  };
  for (const clip of clips) counts[submissionStatus(clip, now)] += 1;
  return counts;
}

export const SUBMISSION_LABELS: Record<SubmissionStatus, string> = {
  submitted: "Submitted",
  actionable: "Actionable",
  manual: "Manual",
  expired: "Expired",
};

export const SUBMISSION_HINTS: Record<SubmissionStatus, string> = {
  submitted: "Accepted by Content Rewards",
  actionable: "Auto-retrying newest-first each slot",
  manual: "Needs manual submission in Content Rewards",
  expired: "Older than 7 days — dead backlog, not auto-retried",
};
