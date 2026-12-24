import { NextResponse } from "next/server";
import fs from "fs";
import path from "path";

const GITHUB_OWNER = "vaishnavisinha400-tech";
const GITHUB_REPO = "dailybyte-clipper";
const GITHUB_PATH = "data/campaigns.json";
const GITHUB_BRANCH = "main";
const GITHUB_CONTENTS_URL = `https://api.github.com/repos/${GITHUB_OWNER}/${GITHUB_REPO}/contents/${GITHUB_PATH}`;

function githubHeaders(token: string): Record<string, string> {
  return {
    Authorization: `Bearer ${token}`,
    Accept: "application/vnd.github+json",
    "X-GitHub-Api-Version": "2022-11-28",
    "User-Agent": "dailybyte-clipper-dashboard",
  };
}

async function fetchFromGitHub(token: string): Promise<{
  sha?: string;
  data: Record<string, unknown> | unknown[];
}> {
  const res = await fetch(`${GITHUB_CONTENTS_URL}?ref=${GITHUB_BRANCH}`, {
    headers: githubHeaders(token),
    cache: "no-store",
  });

  if (!res.ok) {
    const errBody = await res.text();
    throw new Error(
      `GitHub GET failed (${res.status}): ${errBody || res.statusText}`
    );
  }

  const ghFile = (await res.json()) as { content?: string; sha?: string };
  if (!ghFile.content) {
    throw new Error("GitHub response missing file content");
  }

  const decoded = Buffer.from(ghFile.content, "base64").toString("utf8");
  return {
    sha: ghFile.sha,
    data: JSON.parse(decoded),
  };
}

export async function GET() {
  const token = process.env.GITHUB_TOKEN;

  if (token) {
    try {
      const { data } = await fetchFromGitHub(token);
      return NextResponse.json(
        Array.isArray(data) ? { campaigns: data } : data,
        { headers: { "Cache-Control": "no-store" } }
      );
    } catch (error) {
      const message =
        error instanceof Error ? error.message : "Failed to fetch from GitHub";
      return NextResponse.json({ error: message }, { status: 502 });
    }
  }

  const publicFallback = path.join(process.cwd(), "public", "campaigns.json");
  if (fs.existsSync(publicFallback)) {
    const raw = JSON.parse(fs.readFileSync(publicFallback, "utf8"));
    return NextResponse.json(Array.isArray(raw) ? { campaigns: raw } : raw, {
      headers: { "Cache-Control": "no-store" },
    });
  }
  return NextResponse.json(
    { campaigns: [] },
    { headers: { "Cache-Control": "no-store" } }
  );
}

async function upsertCampaigns(req: Request) {
  let body: { campaigns?: unknown };
  try {
    body = await req.json();
  } catch {
    return NextResponse.json(
      { error: "Invalid JSON request body" },
      { status: 400 }
    );
  }

  if (!body || !Array.isArray(body.campaigns)) {
    return NextResponse.json(
      { error: "Invalid payload: expected { campaigns: [...] }" },
      { status: 400 }
    );
  }

  const token = process.env.GITHUB_TOKEN;
  if (!token) {
    return NextResponse.json(
      { error: "GITHUB_TOKEN is not configured in environment" },
      { status: 500 }
    );
  }

  try {
    let sha: string | undefined;
    let existingVersion = "1.0.0";

    const getRes = await fetch(`${GITHUB_CONTENTS_URL}?ref=${GITHUB_BRANCH}`, {
      headers: githubHeaders(token),
      cache: "no-store",
    });

    if (getRes.ok) {
      const ghFile = (await getRes.json()) as {
        sha?: string;
        content?: string;
      };
      sha = ghFile.sha;
      if (ghFile.content) {
        try {
          const decoded = Buffer.from(ghFile.content, "base64").toString("utf8");
          const parsed = JSON.parse(decoded) as { version?: string };
          if (typeof parsed.version === "string" && parsed.version) {
            existingVersion = parsed.version;
          }
        } catch {
          // Ignore parse error on existing metadata
        }
      }
    } else if (getRes.status !== 404) {
      const errBody = await getRes.text();
      return NextResponse.json(
        {
          error: `Failed to fetch current file SHA from GitHub (${getRes.status}): ${errBody || getRes.statusText}`,
        },
        { status: getRes.status }
      );
    }

    const updatedPayload = {
      generated: new Date().toISOString(),
      version: existingVersion,
      campaigns: body.campaigns,
    };

    const encodedContent = Buffer.from(
      JSON.stringify(updatedPayload, null, 2) + "\n",
      "utf8"
    ).toString("base64");

    const putRes = await fetch(GITHUB_CONTENTS_URL, {
      method: "PUT",
      headers: {
        ...githubHeaders(token),
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        message: "chore(dashboard): update data/campaigns.json",
        content: encodedContent,
        branch: GITHUB_BRANCH,
        ...(sha ? { sha } : {}),
      }),
      cache: "no-store",
    });

    if (!putRes.ok) {
      const errBody = await putRes.text();
      return NextResponse.json(
        {
          error: `GitHub commit failed (${putRes.status}): ${errBody || putRes.statusText}`,
        },
        { status: putRes.status }
      );
    }

    return NextResponse.json({ ok: true, campaigns: body.campaigns });
  } catch (error) {
    const message =
      error instanceof Error ? error.message : "Failed to persist campaigns";
    return NextResponse.json({ error: message }, { status: 500 });
  }
}

export async function POST(req: Request) {
  return upsertCampaigns(req);
}

export async function PUT(req: Request) {
  return upsertCampaigns(req);
}
