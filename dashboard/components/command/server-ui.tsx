export function SectionTitle({ title, sub }: { title: string; sub?: string }) {
  return (
    <div className="mb-4">
      <h1 className="text-2xl font-bold tracking-tight">{title}</h1>
      {sub && <p className="mt-1 text-sm text-muted">{sub}</p>}
    </div>
  );
}
export function Card({ children, className = "" }: { children: React.ReactNode; className?: string }) {
  return <section className={`card p-4 sm:p-5 ${className}`}>{children}</section>;
}
export function Stat({ label, value, hint, tone }: { label: string; value: string; hint?: string; tone?: "ok" | "warn" | "bad" }) {
  const dot = tone === "ok" ? "bg-success" : tone === "warn" ? "bg-warning" : tone === "bad" ? "bg-destructive" : "bg-accent";
  return (
    <div className="card p-4">
      <p className="micro flex items-center gap-2">
        <span className={`h-2 w-2 rounded-full ${dot}`} aria-hidden="true" />
        {label}
      </p>
      <p className="tnum mt-2 text-2xl font-bold tracking-tight">{value}</p>
      {hint && <p className="mt-1 text-xs leading-snug text-muted">{hint}</p>}
    </div>
  );
}
export function EmptyState({ title, body }: { title: string; body: string }) {
  return (
    <div className="rounded-xl border border-dashed border-border px-4 py-8 text-center">
      <p className="font-semibold">{title}</p>
      <p className="mx-auto mt-1 max-w-md text-sm text-muted">{body}</p>
    </div>
  );
}
export function SubmittedBadge({ submitted, status }: { submitted?: boolean; status?: string }) {
  const s = (status || "").toLowerCase();
  const label =
    s === "rejected" ? "Rejected"
    : submitted || s === "submitted" ? "Submitted"
    : s === "actionable" ? "Actionable"
    : s === "manual" ? "Manual"
    : s === "expired" ? "Expired"
    : "Unsubmitted";
  const cls =
    label === "Submitted"
      ? "bg-success/15 text-success"
      : label === "Rejected"
        ? "bg-destructive/15 text-destructive"
        : label === "Actionable"
          ? "bg-warning/15 text-warning"
          : "bg-secondary text-muted";
  const title =
    label === "Actionable" ? "Auto-retrying newest-first each slot"
    : label === "Manual" ? "Needs manual submission in Content Rewards"
    : label === "Expired" ? "Older than 7 days — dead backlog, not auto-retried"
    : undefined;
  return <span title={title} className={`inline-flex shrink-0 items-center gap-1 rounded-full px-2 py-0.5 text-xs font-semibold ${cls}`}>{label === "Submitted" ? "✓ " : ""}{label}</span>;
}
