import { NextResponse } from "next/server";
import fs from "fs/promises";
import path from "path";

async function resolveDataFile(filename: string): Promise<string> {
  const candidates = [
    path.resolve(process.cwd(), "..", "data", filename),
    path.resolve(process.cwd(), "data", filename),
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
    const filePath = await resolveDataFile("campaigns.json");
    const raw = await fs.readFile(filePath, "utf-8");
    const parsed = JSON.parse(raw);
    return NextResponse.json({
      generated: parsed.generated || new Date().toISOString(),
      version: parsed.version || "1.0.0",
      campaigns: Array.isArray(parsed.campaigns) ? parsed.campaigns : [],
    });
  } catch (error) {
    console.error("GET /api/campaigns failed:", error);
    return NextResponse.json({ campaigns: [] }, { status: 200 });
  }
}

export async function POST(request: Request) {
  try {
    const body = await request.json();
    const campaigns = Array.isArray(body) ? body : body.campaigns;
    if (!Array.isArray(campaigns)) {
      return NextResponse.json(
        { error: "Invalid payload: campaigns array required" },
        { status: 400 }
      );
    }

    const filePath = await resolveDataFile("campaigns.json");
    const payload = {
      generated: new Date().toISOString(),
      version: "1.0.0",
      campaigns,
    };
    await fs.writeFile(filePath, JSON.stringify(payload, null, 2), "utf-8");
    return NextResponse.json({ ok: true, count: campaigns.length });
  } catch (error) {
    console.error("POST /api/campaigns failed:", error);
    return NextResponse.json(
      { ok: false, error: "Failed to persist campaigns.json" },
      { status: 500 }
    );
  }
}
