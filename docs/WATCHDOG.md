# DailyByte watchdog — missed GitHub schedule recovery

GitHub cron fired ~10 hours late on 2026-12-28/29 (16:30 health check and
18:00 clip slot). A watchdog on GitHub cron would inherit the same
unreliability, so the watchdog runs on **Muse's scheduler** and only uses
GitHub to read run history and (when justified) dispatch a workflow.

## How it works

1. Muse cron fires at **12:50, 17:20, 18:50 and 22:50 IST** daily
   (50/50/50/50 min after the 12:00 buffer, 16:30 health, 18:00 and
   22:00 clip slots; decision threshold is >45 min late).
2. It fetches:
   - `gh run list --limit 30 --json workflowName,createdAt,status,event,databaseId`
   - remote `data/state.json` (daily counts + slot ledger)
3. It runs `python scripts/watchdog_check.py --runs runs.json --state state.json`
   (pure logic in `cloud_clipper/watchdog.py`, unit-tested).
4. For each `missing_dispatch` decision it runs
   `gh workflow run <workflow>` **once**, then reports to Vishu what was
   missing and what was dispatched. Exit code 2 = dispatch recommended.

## Safety (why double-posting cannot happen)

- Dispatch only if: no run covers the slot, no same-workflow run is
  in progress/queued, the slot ledger has no `published` record for the
  slot, and the daily cap (2) is not reached.
- Even if the delayed GitHub schedule fires later, the pipeline's slot
  idempotency ledger + daily cap block a duplicate post.
- Misses older than 5 hours are never dispatched (no off-schedule posts
  next morning); they are reported only.
- A missed **12:00 buffer** slot is alert-only: manually dispatching
  `clip_and_post.yml` would post a clip instead of buffering one.
- A missed **16:30 health** slot dispatches `health_check.yml` (safe,
  idempotent, also runs CR keep-alive + IG token refresh).

## Muse cron setup (parent agent)

Create one daily cron per check time (Asia/Calcutta), owner = DailyByte
goal, instructions:

> Watchdog check for DailyByte. In ~/workspace/audit/dailybyte-clipper:
> fetch `gh run list --limit 30 --json workflowName,createdAt,status,event,databaseId`
> to runs.json and remote data/state.json (git show origin/main:data/state.json
> after fetch) to state.json. Run `python scripts/watchdog_check.py
> --runs runs.json --state state.json`. If exit code 2, dispatch each
> recommended workflow once via `gh workflow run <workflow> --repo
> vaishnavisinha400-tech/dailybyte-clipper`, verify the run appears, and
> report to Vishu: which slot was missing, what was dispatched. If no
> dispatch, stay silent unless a slot is missing_alert/blocked, then
> report that briefly. Never dispatch anything the script did not
> recommend; never post to Instagram directly.

Times: 12:50, 17:20, 18:50, 22:50 IST daily. The 22:50 check also covers
a 22:00 clip miss while the horror reel (Muse-scheduled) is unaffected.
