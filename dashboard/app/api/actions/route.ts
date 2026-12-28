import { NextResponse } from "next/server";
import { cookies } from "next/headers";
import { SESSION_COOKIE, authConfigured, verifySessionToken } from "@/lib/server/auth";

const WORKFLOWS: Record<string, { file: string; inputs?: Record<string, string> }> = {
  dry_run: { file: "clip_and_post.yml", inputs: { dry_run: "true" } },
  real_run: { file: "clip_and_post.yml", inputs: { dry_run: "false" } },
  health_check: { file: "health_check.yml" },
  collect_insights: { file: "insights.yml" },
};

export async function POST(req: Request) {
  // Defense in depth: proxy already gates mutations; re-check here.
  if (!authConfigured()) {
    return NextResponse.json(
      { error: "Read-only mode: set DASHBOARD_PASSWORD in Vercel to enable controls." },
      { status: 403 }
    );
  }
  const authed = await verifySessionToken(
    (await cookies()).get(SESSION_COOKIE)?.value
  );
  if (!authed) return NextResponse.json({ error: "Login required." }, { status: 403 });

  let body: { action?: string; confirm?: string };
  try {
    body = await req.json();
  } catch {
    return NextResponse.json({ error: "Invalid request." }, { status: 400 });
  }
  const spec = body.action ? WORKFLOWS[body.action] : undefined;
  if (!spec) return NextResponse.json({ error: "Unknown action." }, { status: 400 });
  if (body.action === "real_run" && body.confirm !== "POST_NOW") {
    return NextResponse.json(
      { error: "Real run requires explicit confirmation." },
      { status: 400 }
    );
  }
  const token = process.env.GITHUB_TOKEN;
  if (!token) {
    return NextResponse.json(
      { error: "GITHUB_TOKEN is not configured in Vercel (needs Actions write on the repo)." },
      { status: 503 }
    );
  }
  const res = await fetch(
    `https://api.github.com/repos/vaishnavisinha400-tech/dailybyte-clipper/actions/workflows/${spec.file}/dispatches`,
    {
      method: "POST",
      headers: {
        Authorization: `Bearer ${token}`,
        Accept: "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "dailybyte-command-center",
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ ref: "main", inputs: spec.inputs ?? {} }),
    }
  );
  if (!res.ok) {
    return NextResponse.json(
      { error: `GitHub dispatch failed (${res.status}). Check GITHUB_TOKEN scopes.` },
      { status: 502 }
    );
  }
  return NextResponse.json({ ok: true, action: body.action });
}
