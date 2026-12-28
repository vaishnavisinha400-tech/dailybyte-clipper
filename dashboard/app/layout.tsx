import "./globals.css";
import type { Metadata, Viewport } from "next";
import { Suspense } from "react";
import { io } from "next/cache";
import { cookies } from "next/headers";
import { Shell } from "@/components/command/Shell";
import { SESSION_COOKIE, authConfigured, verifySessionToken } from "@/lib/server/auth";

export const metadata: Metadata = {
  title: "DailyByte Command Center",
  description: "Pipeline, earnings and clips for @thedailybyte__",
};
export const viewport: Viewport = { width: "device-width", initialScale: 1 };

async function AuthShell({ children }: { children: React.ReactNode }) {
  await io();
  const configured = authConfigured();
  const authed = configured
    ? await verifySessionToken((await cookies()).get(SESSION_COOKIE)?.value)
    : false;
  return (
    <Shell readOnly={!configured} authed={authed}>
      {children}
    </Shell>
  );
}

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className="dark">
      <body className="min-h-screen bg-background text-foreground antialiased">
        <Suspense fallback={<Shell readOnly={false} authed={false}>{children}</Shell>}>
          <AuthShell>{children}</AuthShell>
        </Suspense>
      </body>
    </html>
  );
}
