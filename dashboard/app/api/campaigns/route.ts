import { NextResponse } from "next/server";
import fs from "fs";
import path from "path";

export async function GET() {
  for (const p of [
    path.join(process.cwd(), "public", "campaigns.json"),
    path.join(process.cwd(), "..", "data", "campaigns.json"),
    path.join(process.cwd(), "data", "campaigns.json"),
  ]) {
    if (fs.existsSync(p)) {
      const raw = JSON.parse(fs.readFileSync(p, "utf8"));
      return NextResponse.json(Array.isArray(raw) ? { campaigns: raw } : raw);
    }
  }
  return NextResponse.json({ campaigns: [] });
}
