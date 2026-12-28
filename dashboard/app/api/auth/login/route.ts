import { NextResponse } from "next/server";
import {
  SESSION_COOKIE,
  authConfigured,
  createSessionToken,
  passwordMatches,
  sessionCookieOptions,
} from "@/lib/server/auth";

// Simple in-memory rate limit (per instance): 8 attempts / 10 min / IP.
const attempts = new Map<string, { count: number; resetAt: number }>();

export async function POST(req: Request) {
  if (!authConfigured()) {
    return NextResponse.json(
      { error: "DASHBOARD_PASSWORD is not set — dashboard is read-only." },
      { status: 403 }
    );
  }
  const ip =
    req.headers.get("x-forwarded-for")?.split(",")[0]?.trim() || "unknown";
  const now = Date.now();
  const rec = attempts.get(ip);
  if (rec && rec.resetAt > now && rec.count >= 8) {
    return NextResponse.json(
      { error: "Too many attempts. Try again in a few minutes." },
      { status: 429 }
    );
  }
  let password = "";
  try {
    password = String((await req.json())?.password ?? "");
  } catch {
    return NextResponse.json({ error: "Invalid request." }, { status: 400 });
  }
  if (!(await passwordMatches(password))) {
    const next =
      rec && rec.resetAt > now
        ? { count: rec.count + 1, resetAt: rec.resetAt }
        : { count: 1, resetAt: now + 10 * 60 * 1000 };
    attempts.set(ip, next);
    return NextResponse.json({ error: "Wrong password." }, { status: 401 });
  }
  attempts.delete(ip);
  const res = NextResponse.json({ ok: true });
  res.cookies.set(SESSION_COOKIE, await createSessionToken(), sessionCookieOptions());
  return res;
}
