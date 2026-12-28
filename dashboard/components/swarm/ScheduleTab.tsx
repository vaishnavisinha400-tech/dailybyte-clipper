"use client";

import { useEffect, useMemo, useState } from "react";
import type { Campaign, DayOfWeek } from "@/lib/types";
import {
  DAYS_OF_WEEK,
  convertScheduleToUtcCrons,
  convertSlotToUtc,
  resizeTimeSlots,
} from "@/lib/schedule-utils";

interface ScheduleTabProps {
  campaigns: Campaign[];
  selectedCampaignId: string | null;
  onSelectCampaign: (id: string | null) => void;
  onSaveCampaigns: (updated: Campaign[]) => Promise<{ persistedToFile: boolean }>;
}

const TIMEZONE_OPTIONS = ["IST", "UTC", "EST", "PST"];

export function ScheduleTab({
  campaigns,
  selectedCampaignId,
  onSelectCampaign,
  onSaveCampaigns,
}: ScheduleTabProps) {
  const selectableCampaigns = useMemo(
    () => campaigns.filter((c) => c.status !== "removed"),
    [campaigns]
  );

  const activeCampaign = useMemo(
    () => selectableCampaigns.find((c) => c.id === selectedCampaignId) || null,
    [selectableCampaigns, selectedCampaignId]
  );

  const [totalClips, setTotalClips] = useState(12);
  const [days, setDays] = useState<DayOfWeek[]>(["Mon", "Wed", "Fri"]);
  const [uploadsPerDay, setUploadsPerDay] = useState(1);
  const [timeSlots, setTimeSlots] = useState<string[]>(["18:00"]);
  const [timezone, setTimezone] = useState("IST");

  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);

  useEffect(() => {
    if (!selectedCampaignId && selectableCampaigns.length > 0) {
      onSelectCampaign(selectableCampaigns[0].id);
    }
  }, [selectedCampaignId, selectableCampaigns, onSelectCampaign]);

  // Editor state intentionally re-syncs when the selected campaign changes.
  useEffect(() => {
    if (!activeCampaign) return;
    const s = activeCampaign.schedule;
    const count = Math.max(1, Math.min(10, s.uploads_per_day || 1));
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setTotalClips(Math.max(1, s.total_clips || 1));
    setDays(s.days?.length ? s.days : ["Mon", "Wed", "Fri"]);
    setUploadsPerDay(count);
    setTimeSlots(resizeTimeSlots(s.time_slots || ["18:00"], count));
    setTimezone(s.timezone || "IST");
    setError(null);
    setFeedback(null);
  }, [activeCampaign]);

  const handleUploadsPerDayChange = (val: number) => {
    const clamped = Math.max(1, Math.min(10, Math.floor(val) || 1));
    setUploadsPerDay(clamped);
    setTimeSlots((prev) => resizeTimeSlots(prev, clamped));
  };

  const handleToggleDay = (day: DayOfWeek) => {
    setDays((prev) =>
      prev.includes(day) ? prev.filter((d) => d !== day) : [...prev, day]
    );
  };

  const handleTimeSlotChange = (index: number, value: string) => {
    setTimeSlots((prev) => prev.map((t, i) => (i === index ? value : t)));
  };

  const utcCrons = useMemo(
    () => convertScheduleToUtcCrons(days, timeSlots, timezone),
    [days, timeSlots, timezone]
  );

  const slotConversions = useMemo(() => {
    if (!days.length) return [];
    return timeSlots.map((slot) => {
      const sample = convertSlotToUtc(days[0], slot, timezone);
      return {
        local: slot,
        utcTime: sample.utcTime,
        dayShifted: sample.utcDay !== days[0],
        utcDaySample: sample.utcDay,
        localDaySample: days[0],
      };
    });
  }, [days, timeSlots, timezone]);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setFeedback(null);

    if (!activeCampaign) {
      setError("Select a campaign to save its schedule.");
      return;
    }
    if (totalClips < 1) {
      setError("Total Clips to Post must be at least 1.");
      return;
    }
    if (days.length === 0) {
      setError("Select at least one day of the week.");
      return;
    }
    if (uploadsPerDay < 1 || uploadsPerDay > 10) {
      setError("Total Uploads / Day must be between 1 and 10.");
      return;
    }

    const dayToNum: Record<DayOfWeek, number> = {
      Sun: 0,
      Mon: 1,
      Tue: 2,
      Wed: 3,
      Thu: 4,
      Fri: 5,
      Sat: 6,
    };

    const updated = campaigns.map((c) => {
      if (c.id !== activeCampaign.id) return c;
      return {
        ...c,
        schedule: {
          ...c.schedule,
          total_clips: totalClips,
          days,
          uploads_per_day: uploadsPerDay,
          time_slots: timeSlots,
          timezone,
          utc_crons: utcCrons,
          cron: utcCrons[0] || c.schedule.cron,
          days_of_week: days.map((d) => dayToNum[d]),
          clips_per_day: uploadsPerDay,
          enabled: c.status === "active",
        },
      };
    });

    setSaving(true);
    const result = await onSaveCampaigns(updated);
    setSaving(false);

    setFeedback(
      result.persistedToFile
        ? `Saved schedule for "${activeCampaign.name}" (${utcCrons.join(" | ")} UTC).`
        : `Saved schedule for "${activeCampaign.name}" to localStorage.`
    );
  };

  if (selectableCampaigns.length === 0) {
    return (
      <div className="rounded-lg border border-border bg-background/40 p-6 text-center text-sm text-muted-foreground">
        No active or paused campaigns found. Create one in the Campaign tab first.
      </div>
    );
  }

  return (
    <form onSubmit={handleSave} className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border pb-3">
        <div>
          <h2 className="text-base font-semibold text-foreground">Schedule</h2>
          <p className="text-xs text-muted-foreground">
            Configure total clips, upload days, daily slots, and UTC cron conversion.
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

      {/* Campaign Selector */}
      <div>
        <label className="block text-xs font-medium text-foreground mb-1">
          Active / Selected Campaign
        </label>
        <select
          value={selectedCampaignId || ""}
          onChange={(e) => onSelectCampaign(e.target.value || null)}
          className="w-full rounded border border-border bg-background px-3 py-2 text-sm text-foreground focus:border-primary outline-none"
        >
          {selectableCampaigns.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name} ({c.status})
            </option>
          ))}
        </select>
      </div>

      {/* Numeric Controls */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
        <div>
          <label className="block text-xs font-medium text-foreground mb-1">
            Total Clips to Post
          </label>
          <input
            type="number"
            min={1}
            value={totalClips}
            onChange={(e) => setTotalClips(Math.max(1, Number(e.target.value) || 1))}
            className="w-full rounded border border-border bg-background px-3 py-1.5 text-sm text-foreground focus:border-primary outline-none"
          />
        </div>
        <div>
          <label className="block text-xs font-medium text-foreground mb-1">
            Total Uploads / Day <span className="text-muted-foreground">(1-10)</span>
          </label>
          <input
            type="number"
            min={1}
            max={10}
            value={uploadsPerDay}
            onChange={(e) => handleUploadsPerDayChange(Number(e.target.value))}
            className="w-full rounded border border-border bg-background px-3 py-1.5 text-sm text-foreground focus:border-primary outline-none"
          />
        </div>
        <div>
          <label className="block text-xs font-medium text-foreground mb-1">
            Timezone
          </label>
          <select
            value={timezone}
            onChange={(e) => setTimezone(e.target.value)}
            className="w-full rounded border border-border bg-background px-3 py-1.5 text-sm text-foreground focus:border-primary outline-none"
          >
            {TIMEZONE_OPTIONS.map((tz) => (
              <option key={tz} value={tz}>
                {tz} {tz === "IST" ? "(UTC+05:30)" : ""}
              </option>
            ))}
          </select>
        </div>
      </div>

      {/* Days of Week Multi-Select Pills */}
      <div>
        <label className="block text-xs font-medium text-foreground mb-1.5">
          Days of Week / Days to Upload
        </label>
        <div className="flex flex-wrap gap-1.5">
          {DAYS_OF_WEEK.map((day) => {
            const active = days.includes(day);
            return (
              <button
                key={day}
                type="button"
                onClick={() => handleToggleDay(day)}
                className={`rounded-full border px-3 py-1 text-xs font-medium transition-colors ${
                  active
                    ? "border-primary bg-primary text-primary-foreground"
                    : "border-border bg-background text-muted-foreground hover:text-foreground"
                }`}
              >
                {day}
              </button>
            );
          })}
        </div>
      </div>

      {/* Dynamic Time Slots */}
      <div>
        <label className="block text-xs font-medium text-foreground mb-1.5">
          Time Slots ({timezone})
        </label>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5">
          {timeSlots.map((slot, idx) => (
            <div
              key={idx}
              className="flex items-center justify-between gap-2 rounded border border-border bg-background px-3 py-1.5"
            >
              <span className="text-xs text-muted-foreground shrink-0">
                Time slot {idx + 1}
              </span>
              <input
                type="time"
                value={slot}
                onChange={(e) => handleTimeSlotChange(idx, e.target.value)}
                className="bg-transparent text-sm font-mono text-foreground outline-none"
              />
            </div>
          ))}
        </div>
      </div>

      {/* Live GitHub Actions UTC Cron Preview */}
      <div className="rounded-lg border border-border bg-background/60 p-3 space-y-2">
        <div className="flex items-center justify-between">
          <span className="text-xs font-medium text-foreground">
            GitHub Actions UTC Cron Preview
          </span>
          <span className="text-[11px] text-muted-foreground">
            {timezone} → UTC
          </span>
        </div>
        {slotConversions.length > 0 && (
          <div className="flex flex-wrap gap-2 text-xs font-mono text-muted-foreground">
            {slotConversions.map((conv, i) => (
              <span
                key={i}
                className="rounded border border-border bg-card px-2 py-0.5"
              >
                {conv.local} {timezone} → {conv.utcTime} UTC
                {conv.dayShifted
                  ? ` (${conv.localDaySample}→${conv.utcDaySample})`
                  : ""}
              </span>
            ))}
          </div>
        )}
        <div className="flex flex-wrap gap-2 pt-1">
          {utcCrons.length > 0 ? (
            utcCrons.map((cron, i) => (
              <code
                key={i}
                className="rounded bg-primary/15 px-2 py-0.5 text-xs font-mono text-primary"
              >
                {cron}
              </code>
            ))
          ) : (
            <span className="text-xs text-muted-foreground">
              Select at least one day to generate cron expressions.
            </span>
          )}
        </div>
      </div>

      <button
        type="submit"
        disabled={saving || !activeCampaign}
        className="w-full rounded border border-primary bg-primary py-2 px-4 text-sm font-medium text-primary-foreground hover:bg-primary/90 disabled:opacity-60 transition-colors"
      >
        {saving ? "Saving Schedule..." : "Save Schedule"}
      </button>
    </form>
  );
}
