/**
 * Root layout for the DailyByte Clipper Dashboard.
 * Flat minimalist styling with oklch color variables, no gradients.
 */
import "./globals.css";
import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "DailyByte Clipper Dashboard",
  description: "Dashboard for managing clip campaigns and manual bridge queue",
  viewport: "width=device-width, initial-scale=1",
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en" className="dark">
      <body className="min-h-screen bg-background text-foreground antialiased">
        {children}
      </body>
    </html>
  );
}
