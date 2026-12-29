"use client";
import { useMemo, useState } from "react";
import { fmtNum } from "@/lib/command-utils";
import { SubmittedBadge } from "./server-ui";

export interface ClipRow {
  title: string;
  campaign: string;
  campaignId: string;
  date: string;
  permalink?: string;
  submitted?: boolean;
  status?: string;
  attempts?: number;
  views?: number;
}
export function ClipsList({ rows }: { rows: ClipRow[] }) {
  const [q, setQ] = useState("");
  const [campaign, setCampaign] = useState("all");
  const [status, setStatus] = useState("all");
  const campaigns = useMemo(
    () => [...new Map(rows.map((r) => [r.campaignId, r.campaign])).entries()],
    [rows]
  );
  const filtered = rows.filter(
    (r) =>
      (campaign === "all" || r.campaignId === campaign) &&
      (status === "all" || r.status === status) &&
      (q === "" || `${r.title} ${r.campaign}`.toLowerCase().includes(q.toLowerCase()))
  );
  const selectCls = "rounded-xl border border-border bg-card px-3 py-2.5 text-sm";
  return (
    <div>
      <div className="mb-4 flex flex-wrap gap-2">
        <input
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder="Search hook or campaign…"
          aria-label="Search clips"
          className="min-w-[200px] flex-1 rounded-xl border border-border bg-card px-4 py-2.5 text-sm outline-none focus:border-accent"
        />
        <select value={campaign} onChange={(e) => setCampaign(e.target.value)} aria-label="Filter by campaign" className={selectCls}>
          <option value="all">All campaigns</option>
          {campaigns.map(([id, name]) => (
            <option key={id} value={id}>{name}</option>
          ))}
        </select>
        <select value={status} onChange={(e) => setStatus(e.target.value)} aria-label="Filter by submission status" className={selectCls}>
          <option value="all">All statuses</option>
          <option value="submitted">Submitted</option>
          <option value="actionable">Actionable</option>
          <option value="manual">Manual</option>
          <option value="expired">Expired</option>
        </select>
      </div>
      <p className="mb-3 text-xs text-muted" role="status">{filtered.length} of {rows.length} clips</p>
      <div className="space-y-2.5">
        {filtered.map((r, i) => (
          <article key={`${r.permalink ?? r.title}-${i}`} className="card flex items-center gap-3 p-4">
            <div className="min-w-0 flex-1">
              <h3 className="truncate font-semibold">{r.title}</h3>
              <p className="mt-0.5 truncate text-sm text-muted">{r.campaign} · {r.date}{r.attempts ? ` · ${r.attempts} submit attempt${r.attempts === 1 ? "" : "s"}` : ""}{r.views !== undefined ? ` · ${fmtNum(r.views)} views` : ""}</p>
            </div>
            <SubmittedBadge submitted={r.submitted} status={r.status} />
            {r.permalink && (
              <a href={r.permalink} target="_blank" rel="noopener noreferrer" aria-label={`Open ${r.title} on Instagram`}
                className="shrink-0 rounded-lg border border-border px-3 py-2 text-sm font-semibold text-accent hover:border-accent">
                Open
              </a>
            )}
          </article>
        ))}
        {filtered.length === 0 && (
          <div className="rounded-xl border border-dashed border-border px-4 py-10 text-center">
            <p className="font-semibold">No clips match</p>
            <p className="mt-1 text-sm text-muted">Try clearing the search or filters.</p>
          </div>
        )}
      </div>
    </div>
  );
}
