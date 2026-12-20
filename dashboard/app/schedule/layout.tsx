import type { Metadata } from "next"

export const metadata: Metadata = {
  title: "Schedule Manager",
  description: "Schedule Manager view for DailyByte Clipper Dashboard",
}

export default function ScheduleLayout({
  children,
}: { children: React.ReactNode }) {
  return <main className="min-h-screen bg-background p-6 antialiased">{children}</main>
}