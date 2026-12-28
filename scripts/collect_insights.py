"""Daily IG insights collection (Phase 3.12). Runs inside GitHub Actions.

Reads IG_USER_ID/IG_ACCESS_TOKEN from env, refreshes data/insights.json.
Exits 0 with a log line when secrets are absent (never prints the token).
"""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cloud_clipper.insights import InsightsClient, collect_insights, load_insights, save_insights
from cloud_clipper.state import PipelineState

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("collect_insights")


def main() -> int:
    ig_user_id = os.environ.get("IG_USER_ID", "").strip()
    token = os.environ.get("IG_ACCESS_TOKEN", "").strip()
    if not ig_user_id or not token:
        logger.warning("IG secrets absent; skipping insights collection")
        return 0
    insights_path = os.environ.get("INSIGHTS_PATH", "data/insights.json")
    state = PipelineState.load(os.environ.get("STATE_PATH", "data/state.json"))
    client = InsightsClient(
        ig_user_id=ig_user_id,
        access_token=token,
        graph_version=os.environ.get("IG_GRAPH_VERSION", "v21.0"),
    )
    try:
        updated = collect_insights(
            client,
            state_posted_clips=state.posted_clips,
            existing=load_insights(insights_path),
        )
    except Exception as exc:  # noqa: BLE001 - report, don't crash the workflow hard
        logger.error("Insights collection failed: %s", type(exc).__name__)
        return 1
    save_insights(insights_path, updated)
    logger.info("Insights updated for %d reels", len(updated.get("reels", {})))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
