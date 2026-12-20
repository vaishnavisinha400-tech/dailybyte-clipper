import type { Metadata } from "next"

export const metadata: Metadata = {
  title: "Campaign Control",
  description: "Campaign Control view for DailyByte Clipper Dashboard",
}

export default function CampaignsLayout({
  children,
}: { children: React.ReactNode }) {
  return <main className="min-h-screen bg-background p-6 antialiased">{children}</main>
}