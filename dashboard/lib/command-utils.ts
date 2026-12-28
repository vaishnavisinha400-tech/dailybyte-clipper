export const SLOTS = ["18:00", "22:00"] as const;

export function istNow(now = new Date()): Date {
  return new Date(now.toLocaleString("en-US", { timeZone: "Asia/Calcutta" }));
}
export function istDateKey(now = new Date()): string {
  const d = istNow(now);
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
}
/** Next 18:00/22:00 IST slot as a real instant. */
export function nextSlot(now = new Date()): { label: string; at: Date } {
  const ist = istNow(now);
  for (const label of SLOTS) {
    const [h, m] = label.split(":").map(Number);
    const cand = new Date(ist);
    cand.setHours(h, m, 0, 0);
    if (cand.getTime() > ist.getTime())
      return { label, at: new Date(now.getTime() + (cand.getTime() - ist.getTime())) };
  }
  const [h, m] = SLOTS[0].split(":").map(Number);
  const cand = new Date(ist);
  cand.setDate(cand.getDate() + 1);
  cand.setHours(h, m, 0, 0);
  return {
    label: `${SLOTS[0]} tomorrow`,
    at: new Date(now.getTime() + (cand.getTime() - ist.getTime())),
  };
}
export function fmtNum(n: number | undefined | null): string {
  if (n === undefined || n === null || Number.isNaN(n)) return "—";
  return new Intl.NumberFormat("en-IN", { notation: n >= 10000 ? "compact" : "standard", maximumFractionDigits: 1 }).format(n);
}
export function fmtMoney(n: number | undefined | null): string {
  if (n === undefined || n === null || Number.isNaN(n)) return "—";
  return `$${n.toFixed(2)}`;
}
export function timeAgo(iso: string | undefined | null): string {
  if (!iso) return "unknown";
  const ms = Date.now() - new Date(iso).getTime();
  if (Number.isNaN(ms)) return "unknown";
  const min = Math.round(ms / 60000);
  if (min < 1) return "just now";
  if (min < 60) return `${min}m ago`;
  const h = Math.round(min / 60);
  if (h < 48) return `${h}h ago`;
  return `${Math.round(h / 24)}d ago`;
}
export function daysFrom(iso: string, refIso: string): number {
  return Math.floor((new Date(iso).getTime() - new Date(refIso).getTime()) / 86400000);
}
export function clipTitle(c: { hook_title?: string; title?: string; campaign_title?: string; campaign_id?: string }): string {
  return c.hook_title || c.title || c.campaign_title || c.campaign_id || "Untitled clip";
}
