import { io } from "next/cache";
import { loadCommandData } from "@/lib/server/github-data";
import { clipTitle, fmtMoney, fmtNum } from "@/lib/command-utils";
import { Sparkline } from "@/components/command/widgets";
import { Card, EmptyState, SectionTitle, Stat } from "@/components/command/server-ui";


export default async function EarningsPage() {
  await io();
  const data = await loadCommandData();
  const posted = data.state?.posted_clips ?? [];
  const viewsOf = (i: (typeof data.insights)[number]) => i.views ?? i.plays ?? 0;
  const totalViews = data.insights.reduce((s, i) => s + viewsOf(i), 0);
  const totalShares = data.insights.reduce((s, i) => s + (i.shares ?? 0), 0);
  const totalSaves = data.insights.reduce((s, i) => s + (i.saved ?? i.saves ?? 0), 0);
  const watch = data.insights.map((i) => i.avg_watch_sec).filter((v): v is number => typeof v === "number");
  const avgWatch = watch.length ? watch.reduce((a, b) => a + b, 0) / watch.length : null;

  const roi = data.campaigns.map((c) => {
    const clips = posted.filter((p) => p.campaign_id === c.id);
    const views = data.insights
      .filter((i) => i.campaign_id === c.id)
      .reduce((s, i) => s + viewsOf(i), 0);
    const rpm = c.rpm_usd ?? c.rate_per_1k_usd ?? null;
    return {
      ...c,
      posted: clips.length,
      submitted: clips.filter((p) => p.submitted).length,
      pending: clips.filter((p) => !p.submitted).length,
      views,
      credit: rpm !== null && views > 0 ? (views / 1000) * rpm : null,
    };
  });
  const trend = [...data.insights]
    .sort((a, b) => String(a.collected_at ?? a.date ?? "").localeCompare(String(b.collected_at ?? b.date ?? "")))
    .map(viewsOf);

  return (
    <div className="space-y-5">
      <SectionTitle title="Earnings" sub="Campaign credit and reel performance. Insights collect daily at 10:00 IST; weekly report lands Mondays 11:00 IST in reports/." />
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <Stat label="Tracked views" value={fmtNum(totalViews)} hint={data.insightsMissing ? "Insights start after first collection" : `${data.insights.length} reels measured`} />
        <Stat label="Shares" value={fmtNum(totalShares)} hint="Strongest distribution signal" />
        <Stat label="Saves" value={fmtNum(totalSaves)} hint="Intent to return" />
        <Stat label="Avg watch" value={avgWatch === null ? "—" : `${avgWatch.toFixed(1)}s`} hint="Across measured reels" />
      </div>

      <Card>
        <h2 className="mb-1 font-bold">Views trend</h2>
        <p className="mb-3 text-sm text-muted">Per measured reel, oldest to newest.</p>
        {data.insights.length === 0 ? (
          <EmptyState title="Insights are warming up" body="The collector runs daily at 10:00 IST and writes data/insights.json. Once the first run lands, trends, watch time and campaign credit appear here automatically." />
        ) : (
          <Sparkline values={trend} label={`Views trend across ${trend.length} reels`} />
        )}
      </Card>

      <Card className="overflow-x-auto p-0 sm:p-0">
        <h2 className="px-4 pt-4 font-bold sm:px-5">Campaign ROI</h2>
        <table className="mt-3 w-full min-w-[640px] text-left text-sm">
          <thead>
            <tr className="border-y border-border text-xs uppercase tracking-wide text-muted">
              <th className="px-4 py-2.5 font-semibold sm:px-5">Campaign</th>
              <th className="px-3 py-2.5 font-semibold">Posted</th>
              <th className="px-3 py-2.5 font-semibold">Submitted</th>
              <th className="px-3 py-2.5 font-semibold">Pending</th>
              <th className="px-3 py-2.5 font-semibold">Views</th>
              <th className="px-3 py-2.5 font-semibold">Est. credit</th>
            </tr>
          </thead>
          <tbody>
            {roi.map((r) => (
              <tr key={r.id} className="border-b border-border/60 last:border-0">
                <td className="px-4 py-3 sm:px-5">
                  <span className="font-semibold">{r.name}</span>
                  <span className={`ml-2 rounded-full px-2 py-0.5 text-xs font-semibold ${r.status === "active" ? "bg-success/15 text-success" : "bg-secondary text-muted"}`}>{r.status ?? "unknown"}</span>
                </td>
                <td className="tnum px-3 py-3">{r.posted}</td>
                <td className="tnum px-3 py-3">{r.submitted}</td>
                <td className={`tnum px-3 py-3 ${r.pending ? "text-warning" : ""}`}>{r.pending}</td>
                <td className="tnum px-3 py-3">{fmtNum(r.views)}</td>
                <td className="tnum px-3 py-3">{fmtMoney(r.credit)}</td>
              </tr>
            ))}
            {roi.length === 0 && (
              <tr><td colSpan={6} className="px-4 py-6 text-muted">No campaigns in data/campaigns.json yet.</td></tr>
            )}
          </tbody>
        </table>
        <p className="px-4 py-3 text-xs text-muted sm:px-5">
          Est. credit needs a per-campaign RPM in campaigns.json; until then views are the honest number. Latest measured: {data.insights[0] ? clipTitle(data.insights[0] as never) : "—"}.
        </p>
      </Card>
    </div>
  );
}
