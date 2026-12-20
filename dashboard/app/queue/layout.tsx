import type { Metadata } from "next"

export const metadata: Metadata = {
  title: "Manual Bridge Queue",
  description: "Manual Bridge Queue view for DailyByte Clipper Dashboard",
}

export default function QueueLayout({
  children,
}: { children: React.ReactNode }) {
  return <main className="min-h-screen bg-background p-6 antialiased">{children}</main>
}