import { io } from "next/cache";
import { loadCommandData } from "@/lib/server/github-data";
import { clipTitle, submissionCounts, submissionStatus } from "@/lib/command-utils";
import { ClipsList, type ClipRow } from "@/components/command/ClipsList";
import { SectionTitle } from "@/components/command/server-ui";


export default async function ClipsPage() {
  await io();
  const data = await loadCommandData();
  const viewsByPermalink = new Map(
    data.insights.map((i) => [i.permalink ?? i.reel_permalink ?? "", i.views ?? i.plays])
  );
  const rows: ClipRow[] = [...(data.state?.posted_clips ?? [])]
    .sort((a, b) => String(b.timestamp ?? b.date ?? "").localeCompare(String(a.timestamp ?? a.date ?? "")))
    .map((c) => ({
      title: clipTitle(c),
      campaign: c.campaign_title ?? c.campaign_id ?? "Campaign",
      campaignId: c.campaign_id ?? "unknown",
      date: c.date ?? "",
      permalink: c.reel_permalink,
      submitted: c.submitted,
      status: submissionStatus(c),
      attempts: c.submit_attempts,
      views: c.reel_permalink ? viewsByPermalink.get(c.reel_permalink) : undefined,
    }));
  return (
    <div>
      <SectionTitle title="Clips" sub={`Every posted reel, newest first. ${submissionCounts(data.state?.posted_clips ?? []).actionable} actionable (auto-retrying), ${submissionCounts(data.state?.posted_clips ?? []).manual} manual, ${submissionCounts(data.state?.posted_clips ?? []).expired} expired, ${submissionCounts(data.state?.posted_clips ?? []).submitted} submitted. Unsubmitted is not "awaiting crediting" — it was never accepted by Content Rewards yet.`} />
      <ClipsList rows={rows} />
    </div>
  );
}
