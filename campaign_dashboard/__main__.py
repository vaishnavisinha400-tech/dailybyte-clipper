"""Allow running campaign_dashboard as a package: python -m campaign_dashboard"""
from __future__ import annotations

import sys

import campaign_dashboard as dashboard


def main() -> int:
    return dashboard.main()


if __name__ == "__main__":
    raise SystemExit(main())