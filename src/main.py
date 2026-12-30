"""CLI entrypoint for building the Kindle e-ink dashboard."""

from __future__ import annotations

import argparse
import datetime as dt
import os
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

from fetchers import (
    fetch_calendar,
    fetch_dev_and_homelab,
    fetch_home_assistant,
    fetch_markets,
    fetch_news_and_quote,
    fetch_tasks,
    fetch_weather,
    prepare_photo_data_uri,
)
from render import render_dashboard_artifacts


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate Kindle 1072x1448 e-ink dashboard")
    parser.add_argument("--config", default="config.yml", help="Path to config.yml")
    parser.add_argument("--out-dir", default="dist", help="Output directory for GitHub Pages")
    parser.add_argument("--base-url", default="", help="Public GitHub Pages base URL")
    args = parser.parse_args()

    repo_root = Path(__file__).resolve().parent.parent
    cfg_path = (repo_root / args.config) if not Path(args.config).is_absolute() else Path(args.config)
    cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}

    disp = cfg.get("display", {})
    width = int(disp.get("width", 1072))
    height = int(disp.get("height", 1448))
    refresh_seconds = int(disp.get("refresh_seconds", 1800))

    tz_name = os.environ.get("DASHBOARD_TIMEZONE") or cfg.get("location", {}).get("timezone", "America/New_York")
    now = dt.datetime.now(ZoneInfo(tz_name))

    photo_cfg = cfg.get("photos", {})
    photo = prepare_photo_data_uri(
        photos_dir=repo_root / photo_cfg.get("folder", "photos"),
        target_w=468,
        target_h=280,
        now=now,
        rotation=photo_cfg.get("rotation", "hourly"),
    )

    data = {
        "now": now,
        "refresh_min": max(1, round(refresh_seconds / 60)),
        "weather": fetch_weather(cfg),
        "calendar": fetch_calendar(cfg, now),
        "tasks": fetch_tasks(cfg, repo_root),
        "markets": fetch_markets(cfg),
        "dev_homelab": fetch_dev_and_homelab(cfg),
        "home_assistant": fetch_home_assistant(cfg),
        "news": fetch_news_and_quote(cfg, now),
        "photo": photo,
    }

    out_path = Path(args.out_dir)
    if not out_path.is_absolute():
        out_path = repo_root / out_path

    png_path = render_dashboard_artifacts(
        data=data,
        out_dir=out_path,
        base_url=args.base_url or os.environ.get("PAGES_BASE_URL", ""),
        width=width,
        height=height,
        refresh_seconds=refresh_seconds,
    )
    print(f"Generated {png_path} and {out_path / 'api' / 'display'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
