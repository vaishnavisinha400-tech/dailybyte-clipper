import "./globals.css"
import type { Metadata } from "next"

export const metadata: Metadata = {
  title: "Daily Byte Clipping Dashboard",
  description: "Dashboard for @thedailybyte__ clipping pipeline",
}

export default function DashboardLayout({
  children,
}: { children: React.ReactNode }) {
  return <main className="min-h-screen bg-background p-6 antialiased">{children}</main>
}