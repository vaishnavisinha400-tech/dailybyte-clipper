# Schedule-spacing experiment (Phase 4.17)

Live schedule is unchanged: campaign clips 18:00 + 22:00 IST, horror 22:00 IST.
Campaign windows are tied to these slots, so spacing changes need data first.

## How to run the experiment

1. **Baseline (7 days):** keep 18:00/22:00. The weekly report's
   "By slot" table collects median watch %, shares/1k and saves/1k per slot.
2. **Variant (7 days):** change exactly one thing, e.g. second campaign clip
   22:00 → 20:00 IST (workflow cron `30 14 * * *` UTC) **or** horror
   22:00 → 21:00 IST. Only with Vishu's approval, and only if campaign
   briefs allow the new slot.
3. **Decide:** need >= 6 posts per variant; compare medians, not totals or
   best post. Keep the winner, revert the loser. One variable at a time.

The weekly report (Mondays 11:00 IST) prints this comparison automatically.
