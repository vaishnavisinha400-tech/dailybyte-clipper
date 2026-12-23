import { NextResponse } from "next/server";
import fs from "fs/promises";
import path from "path";

async function resolveStateFile(): Promise<string> {
  const candidates = [
    path.resolve(process.cwd(), "..", "data", "state.json"),
    path.resolve(process.cwd(), "data", "state.json"),
  ];
  for (const p of candidates) {
    try {
      await fs.access(p);
      return p;
    } catch {
      // try next candidate
    }
  }
  return candidates[0];
}

export async function GET() {
  try {
    const filePath = await resolveStateFile();
    const raw = await fs.readFile(filePath, "utf-8");
    const parsed = JSON.parse(raw);
    return NextResponse.json({
      processed_sources: Array.isArray(parsed.processed_sources)
        ? parsed.processed_sources
        : [],
      posted_clips: Array.isArray(parsed.posted_clips)
        ? parsed.posted_clips
        : [],
      daily_post_counts:
        parsed.daily_post_counts && typeof parsed.daily_post_counts === "object"
          ? parsed.daily_post_counts
          : {},
    });
  } catch (error) {
    console.error("GET /api/state failed:", error);
    return NextResponse.json(
      { processed_sources: [], posted_clips: [], daily_post_counts: {} },
      { status: 200 }
    );
  }
}
