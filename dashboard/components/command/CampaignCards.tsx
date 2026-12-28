"use client";
import { useState } from "react";
import type { CampaignRecord } from "@/lib/server/github-data";

export function CampaignCards({
  initial,
  postedCounts,
  enabled,
}: {
  initial: CampaignRecord[];
  postedCounts: Record<string, number>;
  enabled: boolean;
}) {
  const [campaigns, setCampaigns] = useState(initial);
  const [busy, setBusy] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);

  async function toggle(c: CampaignRecord) {
    const next = c.status === "active" ? "paused" : "active";
    if (!window.confirm(`${next === "paused" ? "Pause" : "Resume"} “${c.name}”? This commits to data/campaigns.json on GitHub.`)) return;
    const updated = campaigns.map((x) =>
      x.id === c.id
        ? { ...x, status: next, schedule: { ...x.schedule, enabled: next === "active" } }
        : x
    );
    setBusy(c.id);
    setMsg(null);
    try {
      const res = await fetch("/api/campaigns", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ campaigns: updated }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.error || `Save failed (${res.status})`);
      setCampaigns(updated);
      setMsg(`${c.name} is now ${next}.`);
    } catch (e) {
      setMsg(e instanceof Error ? e.message : "Save failed.");
    } finally {
      setBusy(null);
    }
  }

  return (
    <div>
      {msg && <p role="status" className="mb-4 rounded-lg border border-border bg-secondary px-3 py-2 text-sm">{msg}</p>}
      <div className="grid gap-4 md:grid-cols-2">
        {campaigns.map((c) => (
          <article key={c.id} className="card p-5">
            <div className="flex items-start justify-between gap-3">
              <h3 className="font-bold leading-snug">{c.name}</h3>
              <span className={`shrink-0 rounded-full px-2 py-0.5 text-xs font-semibold ${c.status === "active" ? "bg-success/15 text-success" : "bg-secondary text-muted"}`}>
                {c.status ?? "unknown"}
              </span>
            </div>
            <dl className="mt-4 grid grid-cols-3 gap-3 text-sm">
              <div><dt className="micro">Days</dt><dd className="mt-1 font-medium">{c.schedule?.days?.join(" · ") || "—"}</dd></div>
              <div><dt className="micro">Slots IST</dt><dd className="tnum mt-1 font-medium">{c.schedule?.time_slots?.join(" · ") || "—"}</dd></div>
              <div><dt className="micro">Posted</dt><dd className="tnum mt-1 font-medium">{postedCounts[c.id] ?? 0}{c.schedule?.total_clips ? ` / ${c.schedule.total_clips}` : ""}</dd></div>
            </dl>
            {c.rules?.notes && <p className="mt-3 text-sm leading-relaxed text-muted">{c.rules.notes}</p>}
            <div className="mt-4 flex flex-wrap gap-2">
              <button
                disabled={!enabled || busy !== null}
                onClick={() => toggle(c)}
                className="rounded-lg border border-border px-3 py-2 text-sm font-semibold hover:border-accent disabled:cursor-not-allowed disabled:opacity-45"
              >
                {busy === c.id ? "Saving…" : c.status === "active" ? "Pause campaign" : "Resume campaign"}
              </button>
              {(c.brief_url || c.rules?.brief_url) && (
                <a href={c.brief_url || c.rules?.brief_url} target="_blank" rel="noopener noreferrer" className="rounded-lg px-3 py-2 text-sm font-semibold text-accent">
                  View brief →
                </a>
              )}
            </div>
          </article>
        ))}
      </div>
      {!enabled && <p className="mt-4 text-xs text-muted">Pause/resume unlocks after login. Advanced editing stays in More → Manage.</p>}
    </div>
  );
}
