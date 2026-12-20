import type { Metadata } from "next"

export const metadata: Metadata = {
  title: "15-Agent CrewAI Status Panel",
  description: "15-Agent CrewAI Status Panel view for DailyByte Clipper Dashboard",
}

export default function AgentsLayout({
  children,
}: { children: React.ReactNode }) {
  return <main className="min-h-screen bg-background p-6 antialiased">{children}</main>
}