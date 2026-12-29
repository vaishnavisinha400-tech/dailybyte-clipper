#!/usr/bin/env python3
"""Watchdog check for missed GitHub scheduled runs (see docs/WATCHDOG.md).

Usage (Muse-side cron, NOT GitHub cron):
  gh run list --limit 30 --json workflowName,createdAt,status,event,databaseId > runs.json
  gh api repos/OWNER/REPO/contents/data/state.json --jq .content | base64 -d > state.json
  python scripts/watchdog_check.py --runs runs.json --state state.json

Prints a JSON report; exit 2 when a dispatch is recommended, else 0.
This script never dispatches anything itself — the caller does, after
reading the decision (idempotency ledger + daily cap make it double-safe).
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cloud_clipper.watchdog import evaluate_watchdog


def _load_json(path: str | None, default):
    if not path:
        return default
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"warning: could not read {path} ({type(exc).__name__}); using default", file=sys.stderr)
        return default


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", help="JSON file: gh run list --json output")
    parser.add_argument("--state", help="JSON file: data/state.json")
    parser.add_argument("--now", help="ISO timestamp override (testing)")
    args = parser.parse_args()

    runs = _load_json(args.runs, [])
    if isinstance(runs, dict):
        runs = runs.get("runs") or []
    state = _load_json(args.state, {})
    now = None
    if args.now:
        now = datetime.fromisoformat(args.now.replace("Z", "+00:00"))
        if now.tzinfo is None:
            now = now.replace(tzinfo=timezone.utc)

    report = evaluate_watchdog(runs, state, now=now)
    print(json.dumps(report.to_dict(), indent=2))
    return 2 if report.dispatches else 0


if __name__ == "__main__":
    raise SystemExit(main())
