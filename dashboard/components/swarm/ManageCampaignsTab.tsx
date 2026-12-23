"use client";

import { useMemo, useState } from "react";
import type { Campaign, CampaignStatus, DayOfWeek, PipelineState } from "@/lib/types";
import {
  DAYS_OF_WEEK,
  convertScheduleToUtcCrons,
  resizeTimeSlots,
} from "@/lib/schedule-utils";

interface ManageCampaignsTabProps {
  campaigns: Campaign[];
  pipelineState: PipelineState;
  onSaveCampaigns: (updated: Campaign[]) => Promise<{ persistedToFile: boolean }>;
  onOpenSchedule: (campaignId: string) => void;
}

export function ManageCampaignsTab({
  campaigns,
  pipelineState,
  onSaveCampaigns,
  onOpenSchedule,
}: ManageCampaignsTabProps) {
  const [statusFilter, setStatusFilter] = useState<"all" | CampaignStatus>("all");
  const [detailsCampaignId, setDetailsCampaignId] = useState<string | null>(null);
  const [extendCampaignId, setExtendCampaignId] = useState<string | null>(null);
  const [removeCampaignId, setRemoveCampaignId] = useState<string | null>(null);

  // Extend Schedule editor state
  const [extendTotalClips, setExtendTotalClips] = useState(12);
  const [extendDays, setExtendDays] = useState<DayOfWeek[]>([]);
  const [extendUploadsPerDay, setExtendUploadsPerDay] = useState(1);
  const [extendTimeSlots, setExtendTimeSlots] = useState<string[]>(["18:00"]);

  const postedCountMap = useMemo(() => {
    const counts = new Map<string, number>();
    for (const clip of pipelineState.posted_clips) {
      if (clip.campaign_id) {
        counts.set(clip.campaign_id, (counts.get(clip.campaign_id) || 0) + 1);
      }
    }
    return counts;
  }, [pipelineState.posted_clips]);

  const filteredCampaigns = useMemo(() => {
    if (statusFilter === "all") return campaigns;
    return campaigns.filter((c) => c.status === statusFilter);
  }, [campaigns, statusFilter]);

  const detailsCampaign = useMemo(
    () => campaigns.find((c) => c.id === detailsCampaignId) || null,
    [campaigns, detailsCampaignId]
  );

  const removeCampaign = useMemo(
    () => campaigns.find((c) => c.id === removeCampaignId) || null,
    [campaigns, removeCampaignId]
  );

  const openExtendModal = (campaign: Campaign) => {
    const count = Math.max(1, Math.min(10, campaign.schedule.uploads_per_day || 1));
    setExtendCampaignId(campaign.id);
    setExtendTotalClips(campaign.schedule.total_clips || 12);
    setExtendDays(campaign.schedule.days || []);
    setExtendUploadsPerDay(count);
    setExtendTimeSlots(resizeTimeSlots(campaign.schedule.time_slots || ["18:00"], count));
  };

  const handleToggleStatus = async (campaign: Campaign) => {
    const nextStatus: CampaignStatus =
      campaign.status === "active" ? "paused" : "active";
    const updated = campaigns.map((c) =>
      c.id === campaign.id
        ? {
            ...c,
            status: nextStatus,
            schedule: { ...c.schedule, enabled: nextStatus === "active" },
          }
        : c
    );
    await onSaveCampaigns(updated);
  };

  const handleSaveExtend = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!extendCampaignId) return;
    const target = campaigns.find((c) => c.id === extendCampaignId);
    if (!target) return;

    const tz = target.schedule.timezone || "IST";
    const utcCrons = convertScheduleToUtcCrons(extendDays, extendTimeSlots, tz);
    const dayToNum: Record<DayOfWeek, number> = {
      Sun: 0,
      Mon: 1,
      Tue: 2,
      Wed: 3,
      Thu: 4,
      Fri: 5,
      Sat: 6,
    };

    const updated = campaigns.map((c) =>
      c.id === extendCampaignId
        ? {
            ...c,
            schedule: {
              ...c.schedule,
              total_clips: Math.max(1, extendTotalClips),
              days: extendDays,
              uploads_per_day: extendUploadsPerDay,
              time_slots: extendTimeSlots,
              utc_crons: utcCrons,
              cron: utcCrons[0] || c.schedule.cron,
              days_of_week: extendDays.map((d) => dayToNum[d]),
              clips_per_day: extendUploadsPerDay,
            },
          }
        : c
    );
    await onSaveCampaigns(updated);
    setExtendCampaignId(null);
  };

  const handleMarkRemoved = async () => {
    if (!removeCampaignId) return;
    const updated = campaigns.map((c) =>
      c.id === removeCampaignId
        ? {
            ...c,
            status: "removed" as const,
            schedule: { ...c.schedule, enabled: false },
          }
        : c
    );
    await onSaveCampaigns(updated);
    setRemoveCampaignId(null);
  };

  const handleDeletePermanently = async () => {
    if (!removeCampaignId) return;
    const updated = campaigns.filter((c) => c.id !== removeCampaignId);
    await onSaveCampaigns(updated);
    setRemoveCampaignId(null);
  };

  const statusBadgeClass = (status: CampaignStatus) => {
    if (status === "active") return "bg-success/15 text-success border-success/30";
    if (status === "paused") return "bg-warning/15 text-warning border-warning/30";
    return "bg-muted/20 text-muted-foreground border-border";
  };

  return (
    <div className="space-y-4">
      {/* Header + Filter Pills */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border pb-3">
        <div>
          <h2 className="text-base font-semibold text-foreground">Manage Campaigns</h2>
          <p className="text-xs text-muted-foreground">
            Inspect details, extend schedules, pause/resume, or remove campaigns.
          </p>
        </div>
        <div className="flex flex-wrap gap-1.5">
          {(["all", "active", "paused", "removed"] as const).map((f) => {
            const count =
              f === "all"
                ? campaigns.length
                : campaigns.filter((c) => c.status === f).length;
            return (
              <button
                key={f}
                type="button"
                onClick={() => setStatusFilter(f)}
                className={`rounded-full border px-2.5 py-0.5 text-xs capitalize transition-colors ${
                  statusFilter === f
                    ? "border-primary bg-primary text-primary-foreground"
                    : "border-border bg-background text-muted-foreground hover:text-foreground"
                }`}
              >
                {f} ({count})
              </button>
            );
          })}
        </div>
      </div>

      {/* Campaign List */}
      {filteredCampaigns.length === 0 ? (
        <div className="rounded-lg border border-border bg-background/40 p-6 text-center text-sm text-muted-foreground">
          No campaigns match the &ldquo;{statusFilter}&rdquo; filter.
        </div>
      ) : (
        <div className="space-y-2.5">
          {filteredCampaigns.map((c) => {
            const sourceSummary =
              c.video_source_mode === "yt_url"
                ? `yt_url (${c.yt_video_urls.length})`
                : `drive_folder (${c.drive_urls.length})`;
            const postedCount = postedCountMap.get(c.id) || 0;

            return (
              <div
                key={c.id}
                className="rounded-lg border border-border bg-background/50 p-3.5 transition-colors hover:border-primary/30"
              >
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span
                        className={`text-sm font-semibold ${
                          c.status === "removed"
                            ? "text-muted-foreground line-through"
                            : "text-foreground"
                        }`}
                      >
                        {c.name}
                      </span>
                      <span
                        className={`rounded border px-2 py-0.5 text-[11px] font-medium capitalize ${statusBadgeClass(
                          c.status
                        )}`}
                      >
                        {c.status}
                      </span>
                    </div>

                    <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted-foreground">
                      <span>Source: {sourceSummary}</span>
                      <span>
                        Clips: {postedCount}/{c.schedule.total_clips}
                      </span>
                      <span>Daily: {c.schedule.uploads_per_day}/day</span>
                      <span>
                        Days:{" "}
                        {c.schedule.days.length > 0
                          ? c.schedule.days.join(", ")
                          : "None"}
                      </span>
                    </div>
                  </div>

                  {/* Action Buttons */}
                  <div className="flex flex-wrap items-center gap-1.5">
                    <button
                      type="button"
                      onClick={() =>
                        setDetailsCampaignId(
                          detailsCampaignId === c.id ? null : c.id
                        )
                      }
                      className="rounded border border-border bg-card px-2.5 py-1 text-xs text-foreground hover:border-primary/50 transition-colors"
                    >
                      {detailsCampaignId === c.id ? "Hide Details" : "View Details"}
                    </button>
                    {c.status !== "removed" && (
                      <>
                        <button
                          type="button"
                          onClick={() => openExtendModal(c)}
                          className="rounded border border-primary/40 bg-primary/10 px-2.5 py-1 text-xs text-primary hover:bg-primary/20 transition-colors"
                        >
                          Extend Schedule
                        </button>
                        <button
                          type="button"
                          onClick={() => handleToggleStatus(c)}
                          className="rounded border border-border bg-card px-2.5 py-1 text-xs text-muted-foreground hover:text-foreground transition-colors"
                        >
                          {c.status === "active" ? "Pause" : "Resume"}
                        </button>
                      </>
                    )}
                    <button
                      type="button"
                      onClick={() => setRemoveCampaignId(c.id)}
                      className="rounded border border-destructive/40 bg-destructive/10 px-2.5 py-1 text-xs text-destructive hover:bg-destructive/20 transition-colors"
                    >
                      Remove Campaign
                    </button>
                  </div>
                </div>

                {/* Expandable Details Drawer */}
                {detailsCampaign && detailsCampaign.id === c.id && (
                  <div className="mt-3 border-t border-border pt-3 text-xs space-y-2">
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
                      <div>
                        <span className="text-muted-foreground">Campaign ID: </span>
                        <code className="font-mono text-foreground">{c.id}</code>
                      </div>
                      <div>
                        <span className="text-muted-foreground">Posted Count: </span>
                        <span className="font-mono text-foreground">
                          {postedCount} / {c.schedule.total_clips}
                        </span>
                      </div>
                      <div>
                        <span className="text-muted-foreground">Brief URL: </span>
                        {c.brief_url ? (
                          <a
                            href={c.brief_url}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="text-primary hover:underline break-all"
                          >
                            {c.brief_url}
                          </a>
                        ) : (
                          <span className="text-muted-foreground">—</span>
                        )}
                      </div>
                      <div>
                        <span className="text-muted-foreground">YT Channel: </span>
                        {c.yt_channel_url ? (
                          <a
                            href={c.yt_channel_url}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="text-primary hover:underline break-all"
                          >
                            {c.yt_channel_url}
                          </a>
                        ) : (
                          <span className="text-muted-foreground">—</span>
                        )}
                      </div>
                    </div>

                    <div>
                      <span className="text-muted-foreground block mb-1">
                        Drive / Resource URLs ({c.drive_urls.length}):
                      </span>
                      {c.drive_urls.length > 0 ? (
                        <ul className="space-y-1 pl-3 list-disc">
                          {c.drive_urls.map((u, i) => (
                            <li key={i}>
                              <a
                                href={u}
                                target="_blank"
                                rel="noopener noreferrer"
                                className="text-primary hover:underline break-all"
                              >
                                {u}
                              </a>
                            </li>
                          ))}
                        </ul>
                      ) : (
                        <span className="text-muted-foreground">None</span>
                      )}
                    </div>

                    {c.video_source_mode === "yt_url" ? (
                      <div>
                        <span className="text-muted-foreground block mb-1">
                          YT Video URLs ({c.yt_video_urls.length}):
                        </span>
                        {c.yt_video_urls.length > 0 ? (
                          <ul className="space-y-1 pl-3 list-disc">
                            {c.yt_video_urls.map((u, i) => (
                              <li key={i}>
                                <a
                                  href={u}
                                  target="_blank"
                                  rel="noopener noreferrer"
                                  className="text-primary hover:underline break-all"
                                >
                                  {u}
                                </a>
                              </li>
                            ))}
                          </ul>
                        ) : (
                          <span className="text-muted-foreground">None</span>
                        )}
                      </div>
                    ) : (
                      <div>
                        <span className="text-muted-foreground">
                          Drive Folder Added:{" "}
                        </span>
                        <span className="text-foreground">
                          {c.drive_folder_added ? "Yes" : "No"}
                        </span>
                      </div>
                    )}

                    <div className="flex flex-wrap items-center gap-3 pt-1">
                      <span>
                        <span className="text-muted-foreground">Time Slots ({c.schedule.timezone}): </span>
                        <span className="font-mono text-foreground">
                          {c.schedule.time_slots.join(", ")}
                        </span>
                      </span>
                      {c.schedule.utc_crons && c.schedule.utc_crons.length > 0 && (
                        <span>
                          <span className="text-muted-foreground">UTC Crons: </span>
                          <code className="font-mono text-primary">
                            {c.schedule.utc_crons.join(" | ")}
                          </code>
                        </span>
                      )}
                      {c.status !== "removed" && (
                        <button
                          type="button"
                          onClick={() => onOpenSchedule(c.id)}
                          className="ml-auto text-xs text-primary hover:underline"
                        >
                          Open in Schedule Tab →
                        </button>
                      )}
                    </div>

                    {(c.format || c.hook_score !== undefined || c.mode) && (
                      <div className="flex flex-wrap gap-3 text-[11px] text-muted-foreground pt-1 border-t border-border/60">
                        {c.format && <span>Format: {c.format}</span>}
                        {c.hook_score !== undefined && (
                          <span>Hook Score: {c.hook_score}</span>
                        )}
                        {c.mode && <span>Mode: {c.mode}</span>}
                      </div>
                    )}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}

      {/* Extend Schedule Modal */}
      {extendCampaignId && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4">
          <form
            onSubmit={handleSaveExtend}
            className="w-full max-w-md rounded-xl border border-border bg-card p-5 space-y-4"
          >
            <h3 className="text-base font-semibold text-foreground">
              Extend Schedule
            </h3>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-xs text-muted-foreground mb-1">
                  Total Clips
                </label>
                <input
                  type="number"
                  min={1}
                  value={extendTotalClips}
                  onChange={(e) =>
                    setExtendTotalClips(Math.max(1, Number(e.target.value) || 1))
                  }
                  className="w-full rounded border border-border bg-background px-3 py-1.5 text-sm text-foreground outline-none"
                />
              </div>
              <div>
                <label className="block text-xs text-muted-foreground mb-1">
                  Uploads / Day (1-10)
                </label>
                <input
                  type="number"
                  min={1}
                  max={10}
                  value={extendUploadsPerDay}
                  onChange={(e) => {
                    const n = Math.max(
                      1,
                      Math.min(10, Number(e.target.value) || 1)
                    );
                    setExtendUploadsPerDay(n);
                    setExtendTimeSlots((prev) => resizeTimeSlots(prev, n));
                  }}
                  className="w-full rounded border border-border bg-background px-3 py-1.5 text-sm text-foreground outline-none"
                />
              </div>
            </div>

            <div>
              <label className="block text-xs text-muted-foreground mb-1.5">
                Days of Week
              </label>
              <div className="flex flex-wrap gap-1.5">
                {DAYS_OF_WEEK.map((day) => {
                  const active = extendDays.includes(day);
                  return (
                    <button
                      key={day}
                      type="button"
                      onClick={() =>
                        setExtendDays((prev) =>
                          prev.includes(day)
                            ? prev.filter((d) => d !== day)
                            : [...prev, day]
                        )
                      }
                      className={`rounded-full border px-2.5 py-0.5 text-xs ${
                        active
                          ? "border-primary bg-primary text-primary-foreground"
                          : "border-border bg-background text-muted-foreground"
                      }`}
                    >
                      {day}
                    </button>
                  );
                })}
              </div>
            </div>

            <div>
              <label className="block text-xs text-muted-foreground mb-1.5">
                Time Slots
              </label>
              <div className="grid grid-cols-2 gap-2">
                {extendTimeSlots.map((slot, idx) => (
                  <div
                    key={idx}
                    className="flex items-center justify-between rounded border border-border bg-background px-2.5 py-1 text-xs"
                  >
                    <span className="text-muted-foreground">Slot {idx + 1}</span>
                    <input
                      type="time"
                      value={slot}
                      onChange={(e) =>
                        setExtendTimeSlots((prev) =>
                          prev.map((t, i) => (i === idx ? e.target.value : t))
                        )
                      }
                      className="bg-transparent font-mono text-foreground outline-none"
                    />
                  </div>
                ))}
              </div>
            </div>

            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setExtendCampaignId(null)}
                className="rounded border border-border px-3 py-1.5 text-xs text-muted-foreground hover:text-foreground"
              >
                Cancel
              </button>
              <button
                type="submit"
                className="rounded border border-primary bg-primary px-3 py-1.5 text-xs font-medium text-primary-foreground hover:bg-primary/90"
              >
                Save Changes
              </button>
            </div>
          </form>
        </div>
      )}

      {/* Remove Campaign Confirmation Modal */}
      {removeCampaign && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4">
          <div className="w-full max-w-sm rounded-xl border border-border bg-card p-5 space-y-4">
            <h3 className="text-base font-semibold text-foreground">
              Confirm Remove Campaign
            </h3>
            <p className="text-xs text-muted-foreground">
              Choose how to remove{" "}
              <span className="font-semibold text-foreground">
                {removeCampaign.name}
              </span>
              . Marking as removed preserves history; deleting removes it from{" "}
              <code className="font-mono">campaigns.json</code>.
            </p>
            <div className="flex flex-wrap justify-end gap-2 pt-1">
              <button
                type="button"
                onClick={() => setRemoveCampaignId(null)}
                className="rounded border border-border px-3 py-1.5 text-xs text-muted-foreground hover:text-foreground"
              >
                Cancel
              </button>
              {removeCampaign.status !== "removed" && (
                <button
                  type="button"
                  onClick={handleMarkRemoved}
                  className="rounded border border-warning/40 bg-warning/15 px-3 py-1.5 text-xs font-medium text-warning hover:bg-warning/25"
                >
                  Set Status: Removed
                </button>
              )}
              <button
                type="button"
                onClick={handleDeletePermanently}
                className="rounded border border-destructive bg-destructive px-3 py-1.5 text-xs font-medium text-destructive-foreground hover:bg-destructive/90"
              >
                Delete Permanently
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
