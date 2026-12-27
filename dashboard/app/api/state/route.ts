import { NextResponse } from "next/server";

const GITHUB_OWNER = "vaishnavisinha400-tech";
const GITHUB_REPO = "dailybyte-clipper";
const GITHUB_PATH = "data/state.json";
const GITHUB_BRANCH = "main";
const GITHUB_CONTENTS_URL = `https://api.github.com/repos/${GITHUB_OWNER}/${GITHUB_REPO}/contents/${GITHUB_PATH}?ref=${GITHUB_BRANCH}`;
const RAW_STATE_URL = `https://raw.githubusercontent.com/${GITHUB_OWNER}/${GITHUB_REPO}/${GITHUB_BRANCH}/${GITHUB_PATH}`;

interface PipelineStatePayload {
  processed_sources: unknown[];
  posted_clips: unknown[];
  daily_post_counts: Record<string, unknown>;
}

function normalize(parsed: Partial<PipelineStatePayload>): PipelineStatePayload {
  return {
    processed_sources: Array.isArray(parsed.processed_sources)
      ? parsed.processed_sources
      : [],
    posted_clips: Array.isArray(parsed.posted_clips) ? parsed.posted_clips : [],
    daily_post_counts:
      parsed.daily_post_counts && typeof parsed.daily_post_counts === "object"
        ? parsed.daily_post_counts
        : {},
  };
}

/**
 * Reads data/state.json from the pipeline repo (not the dashboard bundle):
 * Vercel deployments do not contain ../data/state.json, so the old
 * filesystem read returned [] with HTTP 200 and hid the real state.
 */
async function fetchStateFromGitHub(token: string | undefined): Promise<PipelineStatePayload> {
  if (token) {
    const res = await fetch(GITHUB_CONTENTS_URL, {
      headers: {
        Authorization: `Bearer ${token}`,
        Accept: "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "dailybyte-clipper-dashboard",
      },
      cache: "no-store",
    });
    if (!res.ok) {
      throw new Error(`GitHub state GET failed (${res.status})`);
    }
    const ghFile = (await res.json()) as { content?: string };
    if (!ghFile.content) {
      throw new Error("GitHub state response missing file content");
    }
    const decoded = Buffer.from(ghFile.content, "base64").toString("utf8");
    return normalize(JSON.parse(decoded) as Partial<PipelineStatePayload>);
  }

  // Public repo: raw URL works without a token, so the dashboard still shows live state.
  const res = await fetch(RAW_STATE_URL, { cache: "no-store" });
  if (!res.ok) {
    throw new Error(`GitHub raw state GET failed (${res.status})`);
  }
  return normalize((await res.json()) as Partial<PipelineStatePayload>);
}

export async function GET() {
  try {
    const data = await fetchStateFromGitHub(process.env.GITHUB_TOKEN);
    return NextResponse.json(data, {
      headers: { "Cache-Control": "no-store" },
    });
  } catch (error) {
    const message = error instanceof Error ? error.message : "Failed to fetch state";
    console.error("GET /api/state failed:", message);
    // Surface the failure instead of pretending there are zero posts.
    return NextResponse.json(
      {
        error: message,
        processed_sources: [],
        posted_clips: [],
        daily_post_counts: {},
      },
      { status: 502, headers: { "Cache-Control": "no-store" } }
    );
  }
}
