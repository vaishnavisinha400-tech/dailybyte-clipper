import { io } from "next/cache";
import { loadCommandData } from "@/lib/server/github-data";
import { clipTitle } from "@/lib/command-utils";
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
      status: c.submission_status,
      views: c.reel_permalink ? viewsByPermalink.get(c.reel_permalink) : undefined,
    }));
  return (
    <div>
      <SectionTitle title="Clips" sub="Every posted reel, newest first. Pending means posted but not yet credited to its campaign." />
      <ClipsList rows={rows} />
    </div>
  );
}
