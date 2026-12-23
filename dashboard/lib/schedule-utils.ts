/**
 * Schedule, timezone (IST -> UTC cron), and campaign normalization utilities.
 */
import type { Campaign, CampaignStatus, DayOfWeek } from "./types";

export const DAYS_OF_WEEK: DayOfWeek[] = [
  "Mon",
  "Tue",
  "Wed",
  "Thu",
  "Fri",
  "Sat",
  "Sun",
];

// Cron day-of-week index: 0 = Sun, 1 = Mon, ..., 6 = Sat
const DAY_TO_CRON_NUM: Record<DayOfWeek, number> = {
  Sun: 0,
  Mon: 1,
  Tue: 2,
  Wed: 3,
  Thu: 4,
  Fri: 5,
  Sat: 6,
};

const CRON_NUM_TO_DAY: Record<number, DayOfWeek> = {
  0: "Sun",
  1: "Mon",
  2: "Tue",
  3: "Wed",
  4: "Thu",
  5: "Fri",
  6: "Sat",
};

// Offset in minutes from UTC
export const TIMEZONE_OFFSETS_MIN: Record<string, number> = {
  IST: 330,
  "Asia/Kolkata": 330,
  UTC: 0,
  GMT: 0,
  EST: -300,
  EDT: -240,
  PST: -480,
  PDT: -420,
};

export interface UtcSlotConversion {
  localDay: DayOfWeek;
  localTime: string;
  utcDayNum: number;
  utcDay: DayOfWeek;
  utcHour: number;
  utcMinute: number;
  utcTime: string;
}

/**
 * Parses "HH:MM" (or legacy number hour like 18) into { hour, minute }.
 */
export function parseTimeSlot(slot: string | number): { hour: number; minute: number } {
  if (typeof slot === "number") {
    const h = Math.max(0, Math.min(23, Math.floor(slot)));
    return { hour: h, minute: 0 };
  }
  const match = String(slot).trim().match(/^(\d{1,2}):(\d{2})$/);
  if (!match) return { hour: 18, minute: 0 };
  const hour = Math.max(0, Math.min(23, Number(match[1])));
  const minute = Math.max(0, Math.min(59, Number(match[2])));
  return { hour, minute };
}

export function formatTimeSlot(slot: string | number): string {
  const { hour, minute } = parseTimeSlot(slot);
  return `${String(hour).padStart(2, "0")}:${String(minute).padStart(2, "0")}`;
}

/**
 * Converts a single (day, timeSlot) in the given timezone to UTC,
 * accurately handling half-hour offsets (IST = +05:30) and midnight day wrap-around.
 */
export function convertSlotToUtc(
  localDay: DayOfWeek,
  timeSlot: string,
  timezone = "IST"
): UtcSlotConversion {
  const offsetMin = TIMEZONE_OFFSETS_MIN[timezone] ?? 330;
  const { hour, minute } = parseTimeSlot(timeSlot);
  const localTotalMin = hour * 60 + minute;
  let utcTotalMin = localTotalMin - offsetMin;
  let dayShift = 0;

  while (utcTotalMin < 0) {
    utcTotalMin += 1440;
    dayShift -= 1;
  }
  while (utcTotalMin >= 1440) {
    utcTotalMin -= 1440;
    dayShift += 1;
  }

  const localDayNum = DAY_TO_CRON_NUM[localDay];
  const utcDayNum = ((localDayNum + dayShift) % 7 + 7) % 7;
  const utcHour = Math.floor(utcTotalMin / 60);
  const utcMinute = utcTotalMin % 60;

  return {
    localDay,
    localTime: formatTimeSlot(timeSlot),
    utcDayNum,
    utcDay: CRON_NUM_TO_DAY[utcDayNum],
    utcHour,
    utcMinute,
    utcTime: `${String(utcHour).padStart(2, "0")}:${String(utcMinute).padStart(2, "0")}`,
  };
}

/**
 * Converts selected days + time slots in a timezone into GitHub Actions UTC cron expressions.
 * Groups identical (utcHour, utcMinute) across days into compact cron strings.
 */
export function convertScheduleToUtcCrons(
  days: DayOfWeek[],
  timeSlots: string[],
  timezone = "IST"
): string[] {
  if (!days.length || !timeSlots.length) return [];

  const grouped = new Map<string, Set<number>>();

  for (const slot of timeSlots) {
    for (const day of days) {
      const conv = convertSlotToUtc(day, slot, timezone);
      const key = `${conv.utcMinute} ${conv.utcHour}`;
      if (!grouped.has(key)) {
        grouped.set(key, new Set<number>());
      }
      grouped.get(key)!.add(conv.utcDayNum);
    }
  }

  const crons: string[] = [];
  for (const [minHour, dayNums] of grouped.entries()) {
    const sorted = Array.from(dayNums).sort((a, b) => a - b);
    const dayExpr = sorted.length === 7 ? "*" : sorted.join(",");
    crons.push(`${minHour} * * ${dayExpr}`);
  }
  return crons;
}

/**
 * Generates N default HH:MM time slots spaced evenly from 10:00 IST.
 */
export function resizeTimeSlots(current: string[], count: number): string[] {
  const safeCount = Math.max(1, Math.min(10, count));
  const next: string[] = [];
  for (let i = 0; i < safeCount; i++) {
    if (current[i]) {
      next.push(formatTimeSlot(current[i]));
    } else {
      const defaultHour = (10 + i * 2) % 24;
      next.push(`${String(defaultHour).padStart(2, "0")}:00`);
    }
  }
  return next;
}

/**
 * Normalizes any campaign object (including legacy data/campaigns.json entries)
 * into the unified Campaign schema without any hardcoded campaign defaults.
 */
export function normalizeCampaign(raw: Record<string, unknown>): Campaign {
  const rawStatus = String(raw.status || "active");
  const status: CampaignStatus =
    rawStatus === "paused"
      ? "paused"
      : rawStatus === "removed" || rawStatus === "closed"
        ? "removed"
        : "active";

  const rules = (raw.rules as Record<string, unknown> | undefined) || {};
  const legacySources = Array.isArray(raw.sources)
    ? (raw.sources as string[]).filter(Boolean)
    : [];

  // Extract drive_urls
  let driveUrls: string[] = Array.isArray(raw.drive_urls)
    ? (raw.drive_urls as string[]).filter(Boolean)
    : [];
  if (driveUrls.length === 0) {
    const fromSources = legacySources.filter((u) =>
      u.includes("drive.google.com") || u.includes("docs.google.com")
    );
    if (typeof rules.drive_url === "string" && rules.drive_url) {
      driveUrls = Array.from(new Set([rules.drive_url, ...fromSources]));
    } else {
      driveUrls = fromSources;
    }
  }

  // Extract yt_video_urls
  let ytVideoUrls: string[] = Array.isArray(raw.yt_video_urls)
    ? (raw.yt_video_urls as string[]).filter(Boolean)
    : [];
  if (ytVideoUrls.length === 0) {
    ytVideoUrls = legacySources.filter(
      (u) => u.includes("youtube.com") || u.includes("youtu.be")
    );
  }

  const ytChannelUrl =
    typeof raw.yt_channel_url === "string"
      ? raw.yt_channel_url
      : ytVideoUrls.find((u) => u.includes("/@") || u.includes("/channel/")) || "";

  const videoSourceMode =
    raw.video_source_mode === "drive_folder" || raw.video_source_mode === "yt_url"
      ? raw.video_source_mode
      : ytVideoUrls.length > 0
        ? "yt_url"
        : "drive_folder";

  const briefUrl =
    typeof raw.brief_url === "string"
      ? raw.brief_url
      : typeof rules.brief_url === "string"
        ? rules.brief_url
        : "";

  // Normalize schedule
  const rawSched = (raw.schedule as Record<string, unknown> | undefined) || {};
  let days: DayOfWeek[] = Array.isArray(rawSched.days)
    ? (rawSched.days as DayOfWeek[])
    : [];
  if (days.length === 0 && Array.isArray(rawSched.days_of_week)) {
    days = (rawSched.days_of_week as number[])
      .map((n) => CRON_NUM_TO_DAY[n])
      .filter(Boolean);
  }

  const rawSlots = Array.isArray(rawSched.time_slots)
    ? (rawSched.time_slots as Array<string | number>).map(formatTimeSlot)
    : [];
  const uploadsPerDay = Math.max(
    1,
    Math.min(
      10,
      Number(rawSched.uploads_per_day ?? rawSched.clips_per_day ?? rawSlots.length) || 1
    )
  );
  const timeSlots = resizeTimeSlots(
    rawSlots.length > 0 ? rawSlots : ["18:00"],
    uploadsPerDay
  );
  const timezone =
    rawSched.timezone === "Asia/Kolkata"
      ? "IST"
      : String(rawSched.timezone || "IST");
  const totalClips = Math.max(
    1,
    Number(
      rawSched.total_clips ??
        (Number(rawSched.clips_per_day || 1) * Number(rawSched.campaign_duration_days || 12))
    ) || 12
  );

  const utcCrons =
    Array.isArray(rawSched.utc_crons) && rawSched.utc_crons.length > 0
      ? (rawSched.utc_crons as string[])
      : convertScheduleToUtcCrons(days, timeSlots, timezone);

  const rawMetrics = raw.metrics as Record<string, unknown> | undefined;

  return {
    id: String(raw.id || ""),
    name: String(raw.name || "Untitled Campaign"),
    drive_urls: driveUrls,
    brief_url: briefUrl || undefined,
    yt_channel_url: ytChannelUrl || undefined,
    video_source_mode: videoSourceMode,
    yt_video_urls: ytVideoUrls,
    drive_folder_added:
      typeof raw.drive_folder_added === "boolean"
        ? raw.drive_folder_added
        : videoSourceMode === "drive_folder",
    schedule: {
      total_clips: totalClips,
      days,
      uploads_per_day: uploadsPerDay,
      time_slots: timeSlots,
      timezone,
      utc_crons: utcCrons,
      enabled: status === "active",
      cron: utcCrons[0] || String(rawSched.cron || "30 12 * * 1,2,3"),
      days_of_week: days.map((d) => DAY_TO_CRON_NUM[d]),
      clips_per_day: uploadsPerDay,
      clips_per_run: Number(rawSched.clips_per_run || uploadsPerDay),
      recurring: Boolean(rawSched.recurring ?? true),
      campaign_duration_days: Number(rawSched.campaign_duration_days || 30),
    },
    status,
    format: typeof raw.format === "string" ? raw.format : undefined,
    hook_score: typeof raw.hook_score === "number" ? raw.hook_score : undefined,
    mode:
      raw.mode === "explore" || raw.mode === "exploit" ? raw.mode : undefined,
    metrics: rawMetrics
      ? {
          views: typeof rawMetrics.views === "number" ? rawMetrics.views : null,
          shares: typeof rawMetrics.shares === "number" ? rawMetrics.shares : null,
          saves: typeof rawMetrics.saves === "number" ? rawMetrics.saves : null,
          avg_watch_sec:
            typeof rawMetrics.avg_watch_sec === "number"
              ? rawMetrics.avg_watch_sec
              : null,
        }
      : undefined,
    pinned: Boolean(raw.pinned),
    rules: raw.rules as Campaign["rules"],
    sources: legacySources,
  };
}
