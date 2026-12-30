"""Data fetchers and image processors for the Kindle e-ink dashboard."""

from __future__ import annotations

import base64
import datetime as dt
import io
import os
import re
import time
from pathlib import Path
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo

import feedparser
import icalendar
import recurring_ical_events
import requests
from PIL import Image, ImageEnhance, ImageOps

HTTP_TIMEOUT = 10
USER_AGENT = "KindleDashboard/1.0 (+https://github.com)"

WMO_CODES: Dict[int, tuple[str, str]] = {
    0: ("Clear", "sun"),
    1: ("Mostly Clear", "sun"),
    2: ("Partly Cloudy", "partly"),
    3: ("Overcast", "cloud"),
    45: ("Fog", "cloud"),
    48: ("Rime Fog", "cloud"),
    51: ("Light Drizzle", "rain"),
    53: ("Drizzle", "rain"),
    55: ("Heavy Drizzle", "rain"),
    61: ("Light Rain", "rain"),
    63: ("Rain", "rain"),
    65: ("Heavy Rain", "rain"),
    71: ("Light Snow", "snow"),
    73: ("Snow", "snow"),
    75: ("Heavy Snow", "snow"),
    80: ("Showers", "rain"),
    81: ("Rain Showers", "rain"),
    82: ("Heavy Showers", "rain"),
    95: ("Thunderstorm", "storm"),
}

FALLBACK_QUOTES = [
    ("Simplicity is about subtracting the obvious and adding the meaningful.", "John Maeda"),
    ("We are what we repeatedly do. Excellence, then, is not an act, but a habit.", "Will Durant"),
    ("How we spend our days is, of course, how we spend our lives.", "Annie Dillard"),
    ("Waste no more time arguing about what a good man should be. Be one.", "Marcus Aurelius"),
]


def _get_json(url: str, headers: Optional[Dict[str, str]] = None, params: Optional[Dict[str, Any]] = None) -> Any:
    """Perform a GET request and return parsed JSON."""
    req_headers = {"User-Agent": USER_AGENT}
    if headers:
        req_headers.update(headers)
    resp = requests.get(url, headers=req_headers, params=params, timeout=HTTP_TIMEOUT)
    resp.raise_for_status()
    return resp.json()


def fetch_weather(cfg: Dict[str, Any]) -> Dict[str, Any]:
    """Fetch current weather, hourly outlook, and sunrise/sunset from Open-Meteo."""
    loc = cfg.get("location", {})
    lat = float(os.environ.get("WEATHER_LAT") or loc.get("latitude", 40.7128))
    lon = float(os.environ.get("WEATHER_LON") or loc.get("longitude", -74.0060))
    tz = os.environ.get("DASHBOARD_TIMEZONE") or loc.get("timezone", "America/New_York")
    city = os.environ.get("WEATHER_CITY") or loc.get("city", "New York")
    unit = (loc.get("temp_unit") or "fahrenheit").lower()
    is_c = unit == "celsius"

    try:
        data = _get_json(
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude": lat,
                "longitude": lon,
                "timezone": tz,
                "temperature_unit": "celsius" if is_c else "fahrenheit",
                "wind_speed_unit": "kmh" if is_c else "mph",
                "current": "temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,wind_speed_10m",
                "hourly": "temperature_2m,weather_code,precipitation_probability",
                "daily": "temperature_2m_max,temperature_2m_min,sunrise,sunset,precipitation_probability_max",
                "forecast_days": 2,
            },
        )
        cur = data.get("current", {})
        daily = data.get("daily", {})
        hourly = data.get("hourly", {})
        code = int(cur.get("weather_code", 0))
        label, icon = WMO_CODES.get(code, ("Weather", "cloud"))

        now_iso = cur.get("time", "")[:13]
        times = hourly.get("time", [])
        start_idx = 0
        for idx, t in enumerate(times):
            if t[:13] >= now_iso:
                start_idx = idx
                break

        slots = []
        for offset in (3, 6, 9, 12):
            i = start_idx + offset
            if i < len(times):
                h_code = int(hourly["weather_code"][i])
                _, h_icon = WMO_CODES.get(h_code, ("", "cloud"))
                hour_dt = dt.datetime.fromisoformat(times[i])
                slots.append({
                    "time": hour_dt.strftime("%I %p").lstrip("0"),
                    "temp": round(hourly["temperature_2m"][i]),
                    "pop": int(hourly["precipitation_probability"][i] or 0),
                    "icon": h_icon,
                })

        sunrise = daily.get("sunrise", [""])[0][-5:]
        sunset = daily.get("sunset", [""])[0][-5:]
        return {
            "ok": True,
            "city": city,
            "unit_sym": "C" if is_c else "F",
            "wind_unit": "km/h" if is_c else "mph",
            "temp": round(cur.get("temperature_2m", 0)),
            "feels": round(cur.get("apparent_temperature", 0)),
            "humidity": int(cur.get("relative_humidity_2m", 0)),
            "wind": round(cur.get("wind_speed_10m", 0)),
            "high": round((daily.get("temperature_2m_max") or [0])[0]),
            "low": round((daily.get("temperature_2m_min") or [0])[0]),
            "pop_max": int((daily.get("precipitation_probability_max") or [0])[0] or 0),
            "sunrise": sunrise,
            "sunset": sunset,
            "condition": label,
            "icon": icon,
            "hourly": slots,
        }
    except Exception as exc:
        return {"ok": False, "city": city, "error": str(exc)[:80]}


def _normalize_ics_dt(raw: Any, tz: ZoneInfo) -> tuple[dt.datetime, bool]:
    """Convert an icalendar date or datetime into a timezone-aware datetime."""
    if isinstance(raw, dt.datetime):
        aware = raw if raw.tzinfo else raw.replace(tzinfo=tz)
        return aware.astimezone(tz), False
    return dt.datetime.combine(raw, dt.time.min, tzinfo=tz), True


def fetch_calendar(cfg: Dict[str, Any], now: dt.datetime) -> Dict[str, Any]:
    """Fetch upcoming calendar events from comma-separated ICS_URL secret."""
    raw_urls = (os.environ.get("ICS_URL") or "").strip()
    if not raw_urls:
        return {"configured": False, "events": []}

    cal_cfg = cfg.get("calendar", {})
    max_events = int(cal_cfg.get("max_events", 5))
    days_ahead = int(cal_cfg.get("days_ahead", 2))
    tz = now.tzinfo or ZoneInfo("America/New_York")
    window_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    window_end = window_start + dt.timedelta(days=days_ahead)

    events: List[Dict[str, Any]] = []
    errors: List[str] = []
    for url in [u.strip() for u in raw_urls.split(",") if u.strip()]:
        try:
            resp = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=HTTP_TIMEOUT)
            resp.raise_for_status()
            cal = icalendar.Calendar.from_ical(resp.content)
            for comp in recurring_ical_events.of(cal).between(window_start, window_end):
                dtstart_prop = comp.get("DTSTART")
                if not dtstart_prop:
                    continue
                start_dt, all_day = _normalize_ics_dt(dtstart_prop.dt, tz)
                if not all_day and start_dt < now - dt.timedelta(minutes=30):
                    continue
                summary = str(comp.get("SUMMARY") or "Untitled").strip()
                day_label = "Today" if start_dt.date() == now.date() else (
                    "Tomorrow" if start_dt.date() == (now.date() + dt.timedelta(days=1)) else start_dt.strftime("%a")
                )
                time_label = "All day" if all_day else start_dt.strftime("%I:%M %p").lstrip("0")
                events.append({
                    "sort_key": start_dt,
                    "day": day_label,
                    "time": time_label,
                    "title": summary[:48],
                })
        except Exception as exc:
            errors.append(str(exc)[:60])

    events.sort(key=lambda e: e["sort_key"])
    return {
        "configured": True,
        "events": [{"day": e["day"], "time": e["time"], "title": e["title"]} for e in events[:max_events]],
        "error": "; ".join(errors) if errors and not events else "",
    }


def _parse_tasks_markdown(path: Path, max_items: int) -> Dict[str, Any]:
    """Parse tasks.md into tasks and habits lists."""
    tasks: List[Dict[str, Any]] = []
    habits: List[Dict[str, Any]] = []
    if not path.is_file():
        return {"source": "tasks.md", "tasks": tasks, "habits": habits}

    section = "tasks"
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if line.lower().startswith("# habit"):
            section = "habits"
            continue
        if line.lower().startswith("# task"):
            section = "tasks"
            continue
        match = re.match(r"^-\s*\[([ xX])\]\s*(.+)$", line)
        if not match:
            continue
        entry = {"done": match.group(1).lower() == "x", "text": match.group(2).strip()[:44]}
        if section == "habits":
            habits.append(entry)
        else:
            tasks.append(entry)

    return {
        "source": "tasks.md",
        "tasks": tasks[:max_items],
        "habits": habits[:4],
    }


def fetch_tasks(cfg: Dict[str, Any], repo_root: Path) -> Dict[str, Any]:
    """Fetch Todoist tasks if TODOIST_TOKEN is set, otherwise parse tasks.md."""
    max_items = int(cfg.get("tasks", {}).get("max_items", 6))
    local_data = _parse_tasks_markdown(repo_root / "tasks.md", max_items)
    token = (os.environ.get("TODOIST_TOKEN") or "").strip()
    if not token:
        return local_data

    try:
        items = _get_json(
            "https://api.todoist.com/rest/v2/tasks",
            headers={"Authorization": f"Bearer {token}"},
            params={"filter": "today | overdue"},
        )
        tasks = [{"done": False, "text": str(t.get("content", ""))[:44]} for t in items[:max_items]]
        return {"source": "Todoist", "tasks": tasks, "habits": local_data["habits"]}
    except Exception:
        return local_data


def fetch_markets(cfg: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Fetch stock and crypto quotes from Yahoo Finance public chart API."""
    results: List[Dict[str, Any]] = []
    for item in cfg.get("markets", {}).get("tickers", [])[:6]:
        symbol = item["symbol"]
        label = item.get("label", symbol)
        try:
            data = _get_json(
                f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}",
                params={"range": "2d", "interval": "1d"},
            )
            meta = data["chart"]["result"][0]["meta"]
            price = float(meta["regularMarketPrice"])
            prev = float(meta.get("chartPreviousClose") or meta.get("previousClose") or price)
            pct = ((price - prev) / prev * 100.0) if prev else 0.0
            price_str = f"${price:,.0f}" if price >= 1000 else f"${price:,.2f}"
            results.append({"label": label, "price": price_str, "pct": f"{pct:+.1f}%", "up": pct >= 0})
        except Exception:
            results.append({"label": label, "price": "—", "pct": "n/a", "up": True})
    return results


def fetch_dev_and_homelab(cfg: Dict[str, Any]) -> Dict[str, Any]:
    """Fetch public GitHub profile summary and ping optional HTTPS homelab endpoints."""
    dev_cfg = cfg.get("dev_homelab", {})
    gh_user = (os.environ.get("GITHUB_USERNAME") or dev_cfg.get("github_username") or "").strip()
    gh_info: Optional[Dict[str, Any]] = None
    if gh_user:
        try:
            user = _get_json(f"https://api.github.com/users/{gh_user}")
            events = _get_json(f"https://api.github.com/users/{gh_user}/events/public", params={"per_page": 5})
            last_ev = events[0]["type"].replace("Event", "") if events else "Active"
            gh_info = {
                "user": gh_user,
                "repos": user.get("public_repos", 0),
                "followers": user.get("followers", 0),
                "last": last_ev,
            }
        except Exception:
            gh_info = {"user": gh_user, "repos": "?", "followers": "?", "last": "err"}

    homelab_raw = (os.environ.get("HOMELAB_URLS") or "").strip()
    pings: List[Dict[str, Any]] = []
    for url in [u.strip() for u in homelab_raw.split(",") if u.strip()][:4]:
        name = re.sub(r"^https?://", "", url).split("/")[0][:22]
        t0 = time.monotonic()
        try:
            r = requests.head(url, timeout=5, allow_redirects=True)
            ms = int((time.monotonic() - t0) * 1000)
            pings.append({"name": name, "up": r.status_code < 500, "detail": f"{ms}ms"})
        except Exception:
            pings.append({"name": name, "up": False, "detail": "DOWN"})

    return {"github": gh_info, "homelab": pings}


def fetch_home_assistant(cfg: Dict[str, Any]) -> Dict[str, Any]:
    """Fetch entity states from an externally reachable Home Assistant instance."""
    ha_url = (os.environ.get("HA_URL") or "").strip().rstrip("/")
    ha_token = (os.environ.get("HA_TOKEN") or "").strip()
    if not ha_url or not ha_token:
        return {"configured": False, "entities": []}

    headers = {"Authorization": f"Bearer {ha_token}"}
    entities: List[Dict[str, str]] = []
    for item in cfg.get("home_assistant", {}).get("entities", [])[:6]:
        eid = item["entity_id"]
        label = item.get("label", eid)
        try:
            st = _get_json(f"{ha_url}/api/states/{eid}", headers=headers)
            val = str(st.get("state", "?"))
            unit = st.get("attributes", {}).get("unit_of_measurement", "")
            entities.append({"label": label, "value": f"{val}{unit}".strip()})
        except Exception:
            entities.append({"label": label, "value": "err"})

    return {"configured": True, "entities": entities}


def fetch_news_and_quote(cfg: Dict[str, Any], now: dt.datetime) -> Dict[str, Any]:
    """Fetch top RSS headlines and a daily quote."""
    news_cfg = cfg.get("news", {})
    max_items = int(news_cfg.get("max_items", 4))
    headlines: List[Dict[str, str]] = []
    for feed in news_cfg.get("feeds", []):
        if len(headlines) >= max_items:
            break
        try:
            parsed = feedparser.parse(feed["url"])
            for entry in parsed.entries[:2]:
                if len(headlines) >= max_items:
                    break
                title = re.sub(r"\s+", " ", str(entry.get("title", ""))).strip()
                if title:
                    headlines.append({"source": feed["name"], "title": title[:76]})
        except Exception:
            continue

    quote = FALLBACK_QUOTES[now.timetuple().tm_yday % len(FALLBACK_QUOTES)]
    try:
        q_data = _get_json("https://zenquotes.io/api/today")
        if isinstance(q_data, list) and q_data and q_data[0].get("q"):
            quote = (str(q_data[0]["q"])[:130], str(q_data[0].get("a", "")))
    except Exception:
        pass

    return {"headlines": headlines, "quote_text": quote[0], "quote_author": quote[1]}


def prepare_photo_data_uri(
    photos_dir: Path,
    target_w: int,
    target_h: int,
    now: dt.datetime,
    rotation: str = "hourly",
) -> Optional[Dict[str, str]]:
    """Select, center-crop, Floyd-Steinberg dither, and base64-encode a picture for e-ink."""
    if not photos_dir.is_dir():
        return None

    exts = {".jpg", ".jpeg", ".png", ".webp"}
    files = sorted(
        [p for p in photos_dir.iterdir() if p.is_file() and p.suffix.lower() in exts],
        key=lambda p: p.name.lower(),
    )
    if not files:
        return None

    slot = now.timetuple().tm_yday if rotation == "daily" else (now.timetuple().tm_yday * 24 + now.hour)
    chosen = files[slot % len(files)]
    try:
        with Image.open(chosen) as img:
            gray = ImageOps.exif_transpose(img).convert("L")
            fitted = ImageOps.fit(gray, (target_w, target_h), method=Image.Resampling.LANCZOS)
            contrasted = ImageEnhance.Contrast(fitted).enhance(1.15)
            dithered = contrasted.convert("1", dither=Image.Dither.FLOYDSTEINBERG).convert("L")
            buf = io.BytesIO()
            dithered.save(buf, format="PNG", optimize=True)
            b64 = base64.b64encode(buf.getvalue()).decode("ascii")
            return {"name": chosen.stem.replace("_", " ").replace("-", " ")[:32], "uri": f"data:image/png;base64,{b64}"}
    except Exception:
        return None
