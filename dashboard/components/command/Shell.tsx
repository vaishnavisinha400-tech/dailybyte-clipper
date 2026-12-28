"use client";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";

const NAV = [
  { href: "/", label: "Home", icon: "M3 11l9-8 9 8v9a1 1 0 0 1-1 1h-5v-6h-6v6H4a1 1 0 0 1-1-1z" },
  { href: "/earnings", label: "Earnings", icon: "M4 20V10m6 10V4m6 16v-8m4 8H2" },
  { href: "/clips", label: "Clips", icon: "M5 4h14v16H5zM5 9h14M5 15h14M9 4v16M15 4v16" },
  { href: "/campaigns", label: "Campaigns", icon: "M4 5h16M4 12h16M4 19h10" },
  { href: "/more", label: "More", icon: "M5 12h.01M12 12h.01M19 12h.01" },
];
function Icon({ d }: { d: string }) {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d={d} />
    </svg>
  );
}
export function Shell({
  children,
  readOnly,
  authed,
}: {
  children: React.ReactNode;
  readOnly: boolean;
  authed: boolean;
}) {
  const pathname = usePathname();
  const router = useRouter();
  if (pathname === "/login") return <>{children}</>;
  const active = (href: string) =>
    href === "/" ? pathname === "/" : pathname.startsWith(href);
  return (
    <div className="min-h-screen">
      <header className="sticky top-0 z-40 border-b border-border bg-background/95 backdrop-blur">
        <div className="mx-auto flex max-w-6xl items-center gap-3 px-4 py-3">
          <span className="grid h-9 w-9 place-items-center rounded-lg bg-primary text-primary-foreground" aria-hidden="true">
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round"><path d="M13 2 4 14h6l-1 8 9-12h-6z" /></svg>
          </span>
          <div className="min-w-0">
            <p className="truncate text-[15px] font-bold leading-tight">DailyByte Command Center</p>
            <p className="text-xs text-muted">@thedailybyte__ · 18:00 &amp; 22:00 IST</p>
          </div>
          <nav aria-label="Primary" className="ml-auto hidden items-center gap-1 md:flex">
            {NAV.map((n) => (
              <Link key={n.href} href={n.href} aria-current={active(n.href) ? "page" : undefined}
                className={`rounded-lg px-3 py-2 text-sm font-medium ${active(n.href) ? "bg-secondary text-foreground" : "text-muted hover:text-foreground"}`}>
                {n.label}
              </Link>
            ))}
          </nav>
          {authed && (
            <button
              className="ml-auto rounded-lg border border-border px-3 py-2 text-xs font-medium text-muted hover:text-foreground md:ml-2"
              onClick={async () => {
                await fetch("/api/auth/logout", { method: "POST" });
                router.push("/login");
                router.refresh();
              }}
            >
              Log out
            </button>
          )}
        </div>
        {readOnly && (
          <div role="status" className="border-t border-border bg-secondary px-4 py-2 text-center text-xs text-warning">
            Read-only mode — set <span className="font-mono font-semibold">DASHBOARD_PASSWORD</span> in Vercel to enable controls.
          </div>
        )}
      </header>
      <main className="mx-auto max-w-6xl px-4 pb-28 pt-5 md:pb-10">{children}</main>
      <nav aria-label="Primary mobile" className="fixed inset-x-0 bottom-0 z-40 border-t border-border bg-background/97 pb-[env(safe-area-inset-bottom)] backdrop-blur md:hidden">
        <div className="grid grid-cols-5">
          {NAV.map((n) => (
            <Link key={n.href} href={n.href} aria-current={active(n.href) ? "page" : undefined}
              className={`flex flex-col items-center gap-1 py-2.5 text-[11px] font-medium ${active(n.href) ? "text-accent" : "text-muted"}`}>
              <Icon d={n.icon} />
              {n.label}
            </Link>
          ))}
        </div>
      </nav>
    </div>
  );
}
