import Link from "next/link";
import { io } from "next/cache";
import { cookies } from "next/headers";
import { loadCommandData } from "@/lib/server/github-data";
import { SESSION_COOKIE, authConfigured, verifySessionToken } from "@/lib/server/auth";
import { SLOTS, clipTitle, daysFrom, istDateKey, istNow, submissionCounts, submissionStatus, timeAgo } from "@/lib/command-utils";
import { Countdown, QuickActions } from "@/components/command/widgets";
import { Card, Stat, SubmittedBadge } from "@/components/command/server-ui";


export default async function HomePage() {
  await io();
  const data = await loadCommandData();
  const authed =
    authConfigured() &&
    (await verifySessionToken((await cookies()).get(SESSION_COOKIE)?.value));
  const today = istDateKey();
  const ist = istNow();
  const posted = [...(data.state?.posted_clips ?? [])].sort((a, b) =>
    String(b.timestamp ?? b.date ?? "").localeCompare(String(a.timestamp ?? a.date ?? ""))
  );
  const todayClips = posted.filter((c) => c.date === today);
  const subCounts = submissionCounts(posted);
  const deadBacklog = subCounts.manual + subCounts.expired;
  const latest = posted[0];
  const tokenDays = data.igToken?.expires_at
    ? daysFrom(data.igToken.expires_at, data.fetchedAt)
    : null;
  const campaignsAge = data.campaignsGenerated
    ? -daysFrom(data.campaignsGenerated, data.fetchedAt)
    : null;

  const slotStatus = SLOTS.map((slot, i) => {
    const [h, m] = slot.split(":").map(Number);
    const passed = ist.getHours() * 60 + ist.getMinutes() >= h * 60 + m;
    const done = passed && todayClips.length > i;
    return { slot, state: done ? "Posted" : passed ? "Due / checking" : "Scheduled", done, passed };
  });

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="micro">{ist.toLocaleDateString("en-IN", { weekday: "long", day: "numeric", month: "long" })} · IST</p>
          <h1 className="mt-1 text-3xl font-bold tracking-tight">Today at a glance</h1>
        </div>
        <p className="text-xs text-muted">Data from GitHub · fetched {timeAgo(data.fetchedAt)}</p>
      </div>

      <div className="grid gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-1">
          <Countdown />
          <div className="mt-5 space-y-2">
            {slotStatus.map((s) => (
              <div key={s.slot} className="flex items-center justify-between rounded-lg bg-secondary px-3 py-2.5">
                <span className="tnum font-semibold">{s.slot} IST</span>
                <span className={`inline-flex items-center gap-2 text-sm font-medium ${s.done ? "text-success" : s.passed ? "text-warning" : "text-muted"}`}>
                  <span className={`h-2 w-2 rounded-full ${s.done ? "bg-success" : s.passed ? "bg-warning live-dot" : "bg-muted"}`} aria-hidden="true" />
                  {s.state}
                </span>
              </div>
            ))}
            <p className="pt-1 text-xs leading-relaxed text-muted">
              Horror series part posts daily at 22:00 IST alongside the campaign slot.
            </p>
          </div>
        </Card>

        <div className="grid grid-cols-2 gap-4 lg:col-span-2">
          <Stat label="Posted today" value={`${todayClips.length} / 2`} hint={`${posted.length} reels tracked in state`} tone={todayClips.length >= 2 ? "ok" : undefined} />
          <Stat label="Buffer ready" value={data.bufferMissing ? "—" : String(data.buffer.length)} hint={data.bufferMissing ? "Buffer file appears after first 12:00 top-up" : data.buffer[0] ? clipTitle(data.buffer[0]) : "Empty — next top-up 12:00 IST"} tone={data.buffer.length > 0 ? "ok" : "warn"} />
          <Stat label="Actionable submissions" value={String(subCounts.actionable)} hint={`Auto-retrying newest-first · ${subCounts.manual} manual · ${subCounts.expired} expired · ${subCounts.submitted} submitted`} tone={subCounts.actionable ? "warn" : deadBacklog ? undefined : "ok"} />
          <Stat label="IG token" value={tokenDays === null ? "—" : `${tokenDays}d left`} hint={tokenDays === null ? "Expiry tracking starts at first health check" : tokenDays < 14 ? "Auto-refresh will trigger" : "Healthy"} tone={tokenDays === null ? undefined : tokenDays < 7 ? "bad" : tokenDays < 14 ? "warn" : "ok"} />
        </div>
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <div className="mb-3 flex items-center justify-between">
            <h2 className="font-bold">Latest reel</h2>
            <Link href="/clips" className="text-sm font-medium text-accent">All clips →</Link>
          </div>
          {latest ? (
            <div>
              <p className="text-lg font-semibold leading-snug">{clipTitle(latest)}</p>
              <p className="mt-1 text-sm text-muted">
                {latest.campaign_title ?? latest.campaign_id ?? "Campaign"} · {latest.date ?? ""} · {timeAgo(latest.timestamp)}
              </p>
              <div className="mt-3 flex flex-wrap items-center gap-3">
                <SubmittedBadge submitted={latest.submitted} status={submissionStatus(latest)} />
                {latest.reel_permalink && (
                  <a href={latest.reel_permalink} target="_blank" rel="noopener noreferrer" className="rounded-lg bg-primary px-3 py-2 text-sm font-semibold text-primary-foreground">
                    Open on Instagram
                  </a>
                )}
              </div>
            </div>
          ) : (
            <p className="text-sm text-muted">No reels in state yet. The next slot will appear here.</p>
          )}
          <div className="mt-5 border-t border-border pt-4 text-sm text-muted">
            Campaign data {campaignsAge === null ? "freshness unknown" : campaignsAge === 0 ? "updated today" : `updated ${campaignsAge}d ago`}
            {campaignsAge !== null && campaignsAge > 7 ? " — health check will flag this." : "."}
          </div>
        </Card>

        <Card>
          <h2 className="mb-1 font-bold">Quick actions</h2>
          <p className="mb-4 text-sm text-muted">Server-side GitHub workflow dispatch. “Post now” is the only one that publishes.</p>
          <QuickActions enabled={authed} />
        </Card>
      </div>
    </div>
  );
}
