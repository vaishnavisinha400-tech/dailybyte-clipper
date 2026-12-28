"use client";
import { useEffect, useState } from "react";
import { nextSlot } from "@/lib/command-utils";

export function Countdown() {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, []);
  const slot = nextSlot(new Date(now));
  const ms = Math.max(0, slot.at.getTime() - now);
  const h = Math.floor(ms / 3600000);
  const m = Math.floor((ms % 3600000) / 60000);
  const s = Math.floor((ms % 60000) / 1000);
  const p = (n: number) => String(n).padStart(2, "0");
  return (
    <div>
      <p className="micro">Next slot · {slot.label} IST</p>
      <p className="tnum mt-1 text-4xl font-bold tracking-tight" aria-label={`Next post in ${h} hours ${m} minutes`}>
        {p(h)}:{p(m)}:{p(s)}
      </p>
    </div>
  );
}

export function Sparkline({ values, label }: { values: number[]; label: string }) {
  if (values.length < 2)
    return <p className="text-sm text-muted">Not enough data yet for a trend.</p>;
  const max = Math.max(...values, 1);
  const min = Math.min(...values, 0);
  const w = 560;
  const h = 120;
  const pts = values.map((v, i) => [
    (i / (values.length - 1)) * (w - 16) + 8,
    h - 12 - ((v - min) / Math.max(1, max - min)) * (h - 28),
  ]);
  const line = pts.map((p) => p.join(",")).join(" ");
  const area = `8,${h - 4} ${line} ${w - 8},${h - 4}`;
  return (
    <svg viewBox={`0 0 ${w} ${h}`} className="w-full" role="img" aria-label={label}>
      <polygon points={area} fill="var(--accent)" opacity="0.14" />
      <polyline points={line} fill="none" stroke="var(--accent)" strokeWidth="2.5" strokeLinejoin="round" strokeLinecap="round" />
      {pts.map(([x, y], i) => (
        <circle key={i} cx={x} cy={y} r="3.5" fill="var(--background)" stroke="var(--accent)" strokeWidth="2" />
      ))}
    </svg>
  );
}

type ActionId = "dry_run" | "real_run" | "health_check" | "collect_insights";
const ACTIONS: { id: ActionId; label: string; hint: string; danger?: boolean }[] = [
  { id: "dry_run", label: "Dry run", hint: "Resolve campaign + source, post nothing" },
  { id: "health_check", label: "Health check", hint: "IG token, CR session, campaigns" },
  { id: "collect_insights", label: "Collect insights", hint: "Pull latest reel metrics" },
  { id: "real_run", label: "Post now", hint: "Real pipeline run — publishes a reel", danger: true },
];

export function QuickActions({ enabled }: { enabled: boolean }) {
  const [busy, setBusy] = useState<ActionId | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  async function run(a: (typeof ACTIONS)[number]) {
    if (a.danger && !window.confirm("Post now? This runs the real pipeline and publishes a reel to @thedailybyte__.")) return;
    if (!a.danger && !window.confirm(`${a.label}? ${a.hint}.`)) return;
    setBusy(a.id);
    setMsg(null);
    try {
      const res = await fetch("/api/actions", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action: a.id, confirm: a.danger ? "POST_NOW" : undefined }),
      });
      const data = await res.json().catch(() => ({}));
      setMsg(res.ok ? `${a.label} started on GitHub Actions.` : data.error || `Failed (${res.status}).`);
    } catch {
      setMsg("Network error — action not started.");
    } finally {
      setBusy(null);
    }
  }
  return (
    <div>
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
        {ACTIONS.map((a) => (
          <button key={a.id} disabled={!enabled || busy !== null} onClick={() => run(a)}
            aria-label={`${a.label}: ${a.hint}`}
            className={`rounded-xl border px-3 py-3 text-left transition disabled:cursor-not-allowed disabled:opacity-45 ${
              a.danger
                ? "border-destructive/50 bg-destructive/10 hover:bg-destructive/20"
                : "border-border bg-secondary hover:border-accent/60"
            }`}>
            <span className={`block text-sm font-semibold ${a.danger ? "text-destructive" : ""}`}>
              {busy === a.id ? "Starting…" : a.label}
            </span>
            <span className="mt-0.5 block text-xs leading-snug text-muted">{a.hint}</span>
          </button>
        ))}
      </div>
      {!enabled && <p className="mt-3 text-xs text-muted">Controls unlock after login with DASHBOARD_PASSWORD set in Vercel.</p>}
      {msg && <p role="status" className="mt-3 rounded-lg border border-border bg-secondary px-3 py-2 text-sm">{msg}</p>}
    </div>
  );
}
