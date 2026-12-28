import Link from "next/link";
import { SectionTitle } from "@/components/command/server-ui";

const LINKS = [
  { href: "/schedule", title: "Schedule", body: "Campaign windows and slot planner (18:00 / 22:00 IST)." },
  { href: "/queue", title: "Manual queue", body: "Bridge queue for submissions tracked by hand." },
  { href: "/manage", title: "Advanced manage", body: "Full campaign editor — schedules, sources, extension." },
  { href: "/agents", title: "Agents", body: "The 160-agent panel, kept for reference." },
];
export default function MorePage() {
  return (
    <div>
      <SectionTitle title="More" sub="Everything else, out of the daily path." />
      <div className="grid gap-3 sm:grid-cols-2">
        {LINKS.map((l) => (
          <Link key={l.href} href={l.href} className="card block p-5 transition hover:border-accent/60">
            <h2 className="font-bold">{l.title}</h2>
            <p className="mt-1 text-sm text-muted">{l.body}</p>
            <span className="mt-3 inline-block text-sm font-semibold text-accent">Open →</span>
          </Link>
        ))}
      </div>
      <div className="card mt-5 p-5 text-sm leading-relaxed text-muted">
        <h2 className="mb-2 font-bold text-foreground">Daily rhythm</h2>
        <p>12:00 buffer top-up · 16:30 health check · 18:00 campaign reel · 22:00 campaign reel + horror part · 10:00 insights · Mon 11:00 weekly report. All IST, all free-tier.</p>
      </div>
    </div>
  );
}
