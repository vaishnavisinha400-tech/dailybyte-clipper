"""Pre-slot health checks: IG token, Content Rewards session, campaign data.

Pure logic with injectable dependencies so it is unit-testable with mocks and
never prints secret values. Severity: "ok" | "warn" | "critical".
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from cloud_clipper.ig_token import check_token_valid, days_until_expiry, load_token_state


@dataclass
class CheckResult:
    name: str
    severity: str  # ok | warn | critical
    message: str


def check_ig(
    access_token: str,
    *,
    token_state_path: str | Path,
    graph_version: str = "v21.0",
    now: datetime | None = None,
    get: Callable[..., Any] | None = None,
) -> list[CheckResult]:
    kwargs: dict[str, Any] = {"graph_version": graph_version}
    if get is not None:
        kwargs["get"] = get
    ok, message = check_token_valid(access_token, **kwargs)
    results = [CheckResult("instagram_token", "ok" if ok else "critical", message)]
    remaining = days_until_expiry(load_token_state(token_state_path), now)
    if remaining is None:
        results.append(
            CheckResult(
                "instagram_token_expiry",
                "warn",
                "IG token expiry unknown (no refresh recorded yet); refresh job will establish it",
            )
        )
    elif remaining < 3:
        results.append(
            CheckResult("instagram_token_expiry", "critical", f"IG token expires in {remaining:.1f} days")
        )
    elif remaining < 14:
        results.append(
            CheckResult("instagram_token_expiry", "warn", f"IG token expires in {remaining:.1f} days; refresh due")
        )
    else:
        results.append(
            CheckResult("instagram_token_expiry", "ok", f"IG token valid for {remaining:.0f} more days")
        )
    return results


def check_content_rewards(
    *,
    has_credentials: bool,
    fetch_campaigns: Callable[[], list[Any]] | None,
) -> list[CheckResult]:
    if not has_credentials:
        return [
            CheckResult(
                "content_rewards",
                "critical",
                "No Content Rewards cookie/bearer configured; submissions will fail",
            )
        ]
    if fetch_campaigns is None:
        return [CheckResult("content_rewards", "warn", "Content Rewards session not probed")]
    try:
        campaigns = fetch_campaigns()
    except Exception as exc:  # noqa: BLE001
        return [
            CheckResult(
                "content_rewards",
                "critical",
                f"Content Rewards session check failed ({type(exc).__name__}); refresh cookie/session",
            )
        ]
    active = [c for c in campaigns if getattr(c, "status", "active") == "active"]
    funded = [c for c in active if getattr(c, "remaining_budget_usd", 0) > 0]
    if not active:
        return [CheckResult("content_rewards", "critical", "Content Rewards returned no active campaigns")]
    if not funded:
        return [
            CheckResult(
                "content_rewards",
                "warn",
                f"{len(active)} active campaign(s) but none with remaining budget reported",
            )
        ]
    return [
        CheckResult(
            "content_rewards",
            "ok",
            f"Content Rewards session valid; {len(funded)}/{len(active)} active campaigns funded",
        )
    ]


def check_campaigns_file(
    path: str | Path = "data/campaigns.json",
    *,
    now: datetime | None = None,
    warn_age_days: int = 7,
    critical_age_days: int = 21,
) -> list[CheckResult]:
    p = Path(path)
    if not p.exists():
        return [CheckResult("campaigns_file", "critical", f"{path} missing (fallback campaign data)")]
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        return [CheckResult("campaigns_file", "critical", f"{path} unreadable ({type(exc).__name__})")]
    campaigns = data.get("campaigns", []) if isinstance(data, dict) else []
    active = [c for c in campaigns if isinstance(c, dict) and c.get("status") == "active"]
    results: list[CheckResult] = []
    if not active:
        results.append(CheckResult("campaigns_file", "warn", "Fallback campaigns.json has no active campaigns"))
    generated = data.get("generated") if isinstance(data, dict) else None
    try:
        generated_at = datetime.fromisoformat(str(generated).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        results.append(CheckResult("campaigns_file", "warn", "Fallback campaigns.json has no generated timestamp"))
        return results
    if generated_at.tzinfo is None:
        generated_at = generated_at.replace(tzinfo=timezone.utc)
    age_days = ((now or datetime.now(timezone.utc)) - generated_at).total_seconds() / 86400
    if age_days > critical_age_days:
        results.append(
            CheckResult("campaigns_file", "critical", f"Fallback campaigns.json is {age_days:.0f} days old; resync")
        )
    elif age_days > warn_age_days:
        results.append(
            CheckResult("campaigns_file", "warn", f"Fallback campaigns.json is {age_days:.0f} days old")
        )
    else:
        results.append(
            CheckResult("campaigns_file", "ok", f"Fallback campaigns.json fresh ({age_days:.0f}d, {len(active)} active)")
        )
    return results


def check_state_file(path: str | Path = "data/state.json") -> list[CheckResult]:
    p = Path(path)
    if not p.exists():
        return [CheckResult("state_file", "warn", f"{path} missing; dedupe history unavailable")]
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        return [CheckResult("state_file", "critical", f"{path} corrupt ({type(exc).__name__}); dedupe at risk")]
    from datetime import timedelta

    cutoff = datetime.now(timezone.utc) - timedelta(days=7)
    pending = []
    for c in data.get("posted_clips", []):
        if not (isinstance(c, dict) and not c.get("submitted") and c.get("reel_permalink")):
            continue
        try:
            ts = datetime.fromisoformat(str(c.get("timestamp", "")))
        except ValueError:
            continue
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        if ts >= cutoff:
            pending.append(c)
    if pending:
        return [
            CheckResult(
                "state_file",
                "warn",
                f"{len(pending)} recent posted clip(s) awaiting Content Rewards submission",
            )
        ]
    return [CheckResult("state_file", "ok", "Pipeline state readable; no pending submissions")]


def summarize(results: list[CheckResult]) -> tuple[int, str]:
    """Return (exit_code, human summary). Exit 1 if any critical check."""
    lines = [f"[{r.severity.upper()}] {r.name}: {r.message}" for r in results]
    critical = [r for r in results if r.severity == "critical"]
    return (1 if critical else 0), "\n".join(lines)
