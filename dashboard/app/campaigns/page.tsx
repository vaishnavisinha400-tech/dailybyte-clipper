import { io } from "next/cache";
import { cookies } from "next/headers";
import { loadCommandData } from "@/lib/server/github-data";
import { SESSION_COOKIE, authConfigured, verifySessionToken } from "@/lib/server/auth";
import { CampaignCards } from "@/components/command/CampaignCards";
import { EmptyState, SectionTitle } from "@/components/command/server-ui";


export default async function CampaignsPage() {
  await io();
  const data = await loadCommandData();
  const authed =
    authConfigured() &&
    (await verifySessionToken((await cookies()).get(SESSION_COOKIE)?.value));
  const postedCounts: Record<string, number> = {};
  for (const c of data.state?.posted_clips ?? []) {
    if (c.campaign_id) postedCounts[c.campaign_id] = (postedCounts[c.campaign_id] ?? 0) + 1;
  }
  return (
    <div>
      <SectionTitle title="Campaigns" sub="Active briefs, their IST windows and progress. Pause or resume with confirmation — changes commit to GitHub." />
      {data.campaigns.length === 0 ? (
        <EmptyState title="No campaigns found" body="data/campaigns.json is empty or unreachable. The health check at 16:30 IST will flag stale campaign data." />
      ) : (
        <CampaignCards initial={data.campaigns} postedCounts={postedCounts} enabled={authed} />
      )}
    </div>
  );
}
