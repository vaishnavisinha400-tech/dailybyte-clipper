"""Weekly DailyByte report (Phase 3.13/3.14): writes reports/weekly-*.md
and posts a summary to Discord when DISCORD_WEBHOOK_URL is set."""

from __future__ import annotations

import json
import logging
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cloud_clipper.insights import load_insights
from cloud_clipper.notifier import DiscordNotifier
from cloud_clipper.state import PipelineState
from cloud_clipper.weekly_report import build_weekly_report

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("weekly_report")


def _campaign_rates(path: str = "data/campaigns.json") -> dict[str, float]:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    rates: dict[str, float] = {}
    for item in data.get("campaigns", []) if isinstance(data, dict) else []:
        rpm = item.get("rpm", item.get("rate_per_1k", item.get("rpm_usd", 0))) or 0
        if item.get("id") and float(rpm) > 0:
            rates[str(item["id"])] = float(rpm)
    return rates


def main() -> int:
    ist = datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)
    generated_on = ist.strftime("%Y-%m-%d")
    insights = load_insights(os.environ.get("INSIGHTS_PATH", "data/insights.json"))
    state = PipelineState.load(os.environ.get("STATE_PATH", "data/state.json"))
    report = build_weekly_report(
        insights, state.posted_clips, _campaign_rates(), generated_on=generated_on
    )
    out = Path("reports") / f"weekly-{generated_on}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(report, encoding="utf-8")
    logger.info("Wrote %s (%d chars)", out, len(report))
    webhook = os.environ.get("DISCORD_WEBHOOK_URL", "").strip()
    if webhook:
        summary = "\n".join(report.splitlines()[:12])[:1900]
        DiscordNotifier(webhook).send(
            title=f"DailyByte weekly report {generated_on}",
            description=summary + f"\n\nFull report: `{out}` in the repo.",
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
