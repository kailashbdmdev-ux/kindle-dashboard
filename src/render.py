"""HTML rendering, Playwright PNG capture, and TRMNL /api/display writer."""

from __future__ import annotations

import datetime as dt
import html
import json
from pathlib import Path
from typing import Any, Dict

from PIL import Image
from playwright.sync_api import sync_playwright

WEATHER_SVGS: Dict[str, str] = {
    "sun": '<svg viewBox="0 0 64 64" width="54" height="54" fill="none" stroke="#000" stroke-width="3.5" stroke-linecap="round"><circle cx="32" cy="32" r="13"/><path d="M32 6v8M32 50v8M6 32h8M50 32h8M13.6 13.6l5.6 5.6M44.8 44.8l5.6 5.6M50.4 13.6l-5.6 5.6M19.2 44.8l-5.6 5.6"/></svg>',
    "partly": '<svg viewBox="0 0 64 64" width="54" height="54" fill="none" stroke="#000" stroke-width="3.5" stroke-linecap="round" stroke-linejoin="round"><circle cx="24" cy="24" r="9"/><path d="M24 8v4M8 24h4M13 13l3 3M35 13l-3 3"/><path d="M22 48h24a10 10 0 0 0 1-19.9A13 13 0 0 0 22.3 25 9 9 0 0 0 22 48Z" fill="#fff"/></svg>',
    "cloud": '<svg viewBox="0 0 64 64" width="54" height="54" fill="none" stroke="#000" stroke-width="3.5" stroke-linejoin="round"><path d="M18 46h28a11 11 0 0 0 1.5-21.9A15 15 0 0 0 18.8 22 10 10 0 0 0 18 46Z"/></svg>',
    "rain": '<svg viewBox="0 0 64 64" width="54" height="54" fill="none" stroke="#000" stroke-width="3.5" stroke-linecap="round" stroke-linejoin="round"><path d="M18 39h28a10 10 0 0 0 1.4-19.9A14 14 0 0 0 19 17a9.5 9.5 0 0 0-1 22Z"/><path d="M22 46l-3 8M33 46l-3 8M44 46l-3 8"/></svg>',
    "snow": '<svg viewBox="0 0 64 64" width="54" height="54" fill="none" stroke="#000" stroke-width="3.5" stroke-linecap="round" stroke-linejoin="round"><path d="M18 39h28a10 10 0 0 0 1.4-19.9A14 14 0 0 0 19 17a9.5 9.5 0 0 0-1 22Z"/><circle cx="23" cy="49" r="2" fill="#000"/><circle cx="33" cy="52" r="2" fill="#000"/><circle cx="43" cy="49" r="2" fill="#000"/></svg>',
    "storm": '<svg viewBox="0 0 64 64" width="54" height="54" fill="none" stroke="#000" stroke-width="3.5" stroke-linecap="round" stroke-linejoin="round"><path d="M18 37h28a10 10 0 0 0 1.4-19.9A14 14 0 0 0 19 15a9.5 9.5 0 0 0-1 22Z"/><path d="M35 39l-6 10h7l-5 10"/></svg>',
}


def _esc(val: Any) -> str:
    return html.escape(str(val or ""))


def build_html(data: Dict[str, Any], width: int, height: int) -> str:
    """Assemble a high-contrast 1072x1448 e-ink dashboard HTML document."""
    now: dt.datetime = data["now"]
    weather = data["weather"]
    cal = data["calendar"]
    tasks_data = data["tasks"]
    markets = data["markets"]
    dev_lab = data["dev_homelab"]
    ha = data["home_assistant"]
    news = data["news"]
    photo = data["photo"]

    # Weather HTML
    if weather.get("ok"):
        w_svg = WEATHER_SVGS.get(weather["icon"], WEATHER_SVGS["cloud"])
        hourly_html = "".join(
            f'<div class="slot"><div class="slot-t">{_esc(s["time"])}</div>'
            f'<div class="slot-v">{s["temp"]}&deg;</div>'
            f'<div class="slot-p">{s["pop"]}%</div></div>'
            for s in weather.get("hourly", [])
        )
        weather_body = f"""
        <div class="w-top">
          <div class="w-main">
            {w_svg}
            <div>
              <div class="w-temp">{weather['temp']}&deg;{weather['unit_sym']}</div>
              <div class="w-cond">{_esc(weather['condition'])} &middot; Feels {weather['feels']}&deg;</div>
            </div>
          </div>
          <div class="w-meta">
            <div>H {weather['high']}&deg; / L {weather['low']}&deg;</div>
            <div>Rain {weather['pop_max']}% &middot; Hum {weather['humidity']}%</div>
            <div>Wind {weather['wind']} {weather['wind_unit']}</div>
            <div>&#9728; {weather['sunrise']} &ndash; {weather['sunset']}</div>
          </div>
        </div>
        <div class="w-slots">{hourly_html}</div>
        """
    else:
        weather_body = f'<div class="muted">Weather unavailable ({_esc(weather.get("error", ""))})</div>'

    # Calendar HTML
    if not cal["configured"]:
        cal_body = '<div class="muted">Add <code>ICS_URL</code> secret in GitHub to display your calendar agenda.</div>'
    elif cal.get("error"):
        cal_body = f'<div class="muted">Calendar error: {_esc(cal["error"])}</div>'
    elif not cal["events"]:
        cal_body = '<div class="muted">No upcoming events in the next 48 hours.</div>'
    else:
        cal_body = "".join(
            f'<div class="row"><span class="tag">{_esc(ev["day"])}</span>'
            f'<span class="time">{_esc(ev["time"])}</span>'
            f'<span class="ev-title">{_esc(ev["title"])}</span></div>'
            for ev in cal["events"]
        )

    # Tasks & Habits HTML
    task_rows = "".join(
        f'<div class="t-row {"done" if t["done"] else ""}">'
        f'<span class="box">{"&#10003;" if t["done"] else ""}</span>'
        f'<span>{_esc(t["text"])}</span></div>'
        for t in tasks_data.get("tasks", [])
    ) or '<div class="muted">No open tasks</div>'

    habit_pills = "".join(
        f'<span class="habit {"h-done" if h["done"] else ""}">'
        f'{"&#10003; " if h["done"] else "&#9675; "}{_esc(h["text"])}</span>'
        for h in tasks_data.get("habits", [])
    )

    # Markets HTML
    market_rows = "".join(
        f'<div class="m-card"><div class="m-lbl">{_esc(m["label"])}</div>'
        f'<div class="m-px">{_esc(m["price"])}</div>'
        f'<div class="m-pct {"up" if m["up"] else "dn"}">{_esc(m["pct"])}</div></div>'
        for m in markets
    )

    # Dev / Homelab / Home Assistant HTML
    extra_rows: list[str] = []
    if dev_lab.get("github"):
        g = dev_lab["github"]
        extra_rows.append(
            f'<div class="kv"><span>GitHub @{_esc(g["user"])}</span>'
            f'<strong>{g["repos"]} repos &middot; {_esc(g["last"])}</strong></div>'
        )
    for p in dev_lab.get("homelab", []):
        extra_rows.append(
            f'<div class="kv"><span>{_esc(p["name"])}</span>'
            f'<strong>{"UP" if p["up"] else "DOWN"} ({_esc(p["detail"])})</strong></div>'
        )
    if ha.get("configured"):
        for ent in ha.get("entities", []):
            extra_rows.append(
                f'<div class="kv"><span>HA &middot; {_esc(ent["label"])}</span>'
                f'<strong>{_esc(ent["value"])}</strong></div>'
            )
    else:
        extra_rows.append('<div class="muted-sm">Set HA_URL/HA_TOKEN or GITHUB_USERNAME secrets to populate smart home &amp; dev stats.</div>')

    # Picture HTML
    if photo:
        photo_body = f'<img class="eink-photo" src="{photo["uri"]}" alt="Photo" /><div class="photo-cap">{_esc(photo["name"])}</div>'
    else:
        photo_body = """
        <svg viewBox="0 0 460 290" width="100%" height="260" xmlns="http://www.w3.org/2000/svg">
          <rect width="460" height="290" fill="#fff" stroke="#000" stroke-width="2"/>
          <circle cx="355" cy="75" r="32" fill="#000"/>
          <polygon points="0,290 135,115 265,290" fill="#333"/>
          <polygon points="180,290 315,95 460,290" fill="#000"/>
          <text x="20" y="34" font-family="sans-serif" font-size="16" font-weight="bold">Drop images into photos/</text>
        </svg>
        """

    # News HTML
    news_rows = "".join(
        f'<div class="n-row"><span class="n-src">{_esc(n["source"])}</span> {_esc(n["title"])}</div>'
        for n in news.get("headlines", [])
    ) or '<div class="muted">No headlines fetched</div>'

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    width: {width}px;
    height: {height}px;
    background: #fff;
    color: #000;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
    padding: 28px 32px;
    display: flex;
    flex-direction: column;
    gap: 18px;
    overflow: hidden;
  }}
  .header {{
    display: flex;
    justify-content: space-between;
    align-items: flex-end;
    border-bottom: 4px solid #000;
    padding-bottom: 14px;
  }}
  .date-big {{ font-size: 46px; font-weight: 800; letter-spacing: -0.02em; line-height: 1.05; }}
  .date-sub {{ font-size: 21px; font-weight: 600; color: #333; margin-top: 4px; }}
  .clock-box {{ text-align: right; }}
  .clock-big {{ font-size: 48px; font-weight: 800; line-height: 1; }}
  .clock-sub {{ font-size: 16px; font-weight: 600; color: #444; margin-top: 6px; }}

  .grid {{
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 18px;
    flex: 1;
  }}
  .col {{ display: flex; flex-direction: column; gap: 18px; }}
  .card {{
    border: 2.5px solid #000;
    border-radius: 10px;
    padding: 16px 18px;
    display: flex;
    flex-direction: column;
    gap: 10px;
  }}
  .card-title {{
    font-size: 17px;
    font-weight: 800;
    text-transform: uppercase;
    letter-spacing: 0.08em;
    border-bottom: 2px solid #000;
    padding-bottom: 6px;
    display: flex;
    justify-content: space-between;
  }}
  .card-title span.sub {{ font-size: 14px; font-weight: 600; letter-spacing: 0; text-transform: none; color: #444; }}

  .w-top {{ display: flex; justify-content: space-between; align-items: center; }}
  .w-main {{ display: flex; align-items: center; gap: 12px; }}
  .w-temp {{ font-size: 48px; font-weight: 800; line-height: 1; }}
  .w-cond {{ font-size: 18px; font-weight: 600; margin-top: 4px; }}
  .w-meta {{ text-align: right; font-size: 16px; font-weight: 600; line-height: 1.45; }}
  .w-slots {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 8px; border-top: 1.5px solid #999; padding-top: 10px; }}
  .slot {{ text-align: center; }}
  .slot-t {{ font-size: 15px; font-weight: 700; color: #444; }}
  .slot-v {{ font-size: 22px; font-weight: 800; }}
  .slot-p {{ font-size: 14px; color: #333; }}

  .row {{ display: flex; align-items: baseline; gap: 8px; font-size: 18px; line-height: 1.35; padding: 3px 0; border-bottom: 1px solid #ddd; }}
  .row:last-child {{ border-bottom: none; }}
  .tag {{ font-size: 13px; font-weight: 800; text-transform: uppercase; border: 1.5px solid #000; padding: 1px 6px; border-radius: 4px; flex-shrink: 0; }}
  .time {{ font-weight: 700; min-width: 78px; flex-shrink: 0; }}
  .ev-title {{ font-weight: 600; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }}

  .t-row {{ display: flex; align-items: center; gap: 10px; font-size: 19px; font-weight: 600; padding: 2px 0; }}
  .t-row.done {{ text-decoration: line-through; color: #666; }}
  .box {{ width: 20px; height: 20px; border: 2px solid #000; border-radius: 4px; display: inline-flex; align-items: center; justify-content: center; font-size: 14px; font-weight: 900; flex-shrink: 0; }}
  .habits {{ display: flex; flex-wrap: wrap; gap: 8px; border-top: 1.5px solid #bbb; padding-top: 8px; margin-top: 2px; }}
  .habit {{ font-size: 15px; font-weight: 700; border: 1.5px solid #000; border-radius: 99px; padding: 3px 10px; }}
  .habit.h-done {{ background: #000; color: #fff; }}

  .m-grid {{ display: grid; grid-template-columns: repeat(2, 1fr); gap: 10px; }}
  .m-card {{ border: 1.5px solid #000; border-radius: 6px; padding: 8px 10px; }}
  .m-lbl {{ font-size: 14px; font-weight: 700; color: #444; }}
  .m-px {{ font-size: 22px; font-weight: 800; }}
  .m-pct {{ font-size: 15px; font-weight: 800; }}
  .m-pct.dn {{ color: #444; }}

  .kv {{ display: flex; justify-content: space-between; font-size: 17px; padding: 3px 0; border-bottom: 1px solid #ddd; }}
  .kv:last-child {{ border-bottom: none; }}

  .photo-card {{ padding: 12px; gap: 6px; }}
  .eink-photo {{ width: 100%; height: 280px; object-fit: cover; border: 1.5px solid #000; border-radius: 6px; }}
  .photo-cap {{ font-size: 14px; font-weight: 700; text-align: center; color: #333; }}

  .n-row {{ font-size: 17px; line-height: 1.35; padding: 4px 0; border-bottom: 1px solid #ddd; font-weight: 600; }}
  .n-row:last-child {{ border-bottom: none; }}
  .n-src {{ font-size: 13px; font-weight: 800; background: #000; color: #fff; padding: 1px 6px; border-radius: 4px; margin-right: 6px; }}

  .footer {{
    border-top: 3px solid #000;
    padding-top: 10px;
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 16px;
  }}
  .quote {{ font-size: 18px; font-style: italic; font-weight: 600; line-height: 1.3; }}
  .quote-a {{ font-style: normal; font-weight: 800; }}
  .muted {{ font-size: 17px; color: #444; line-height: 1.4; }}
  .muted-sm {{ font-size: 15px; color: #555; line-height: 1.35; }}
</style>
</head>
<body>
  <div class="header">
    <div>
      <div class="date-big">{_esc(now.strftime("%A, %b %d"))}</div>
      <div class="date-sub">{_esc(weather.get("city", ""))} &middot; Week {now.strftime("%W")} &middot; {now.strftime("%Y")}</div>
    </div>
    <div class="clock-box">
      <div class="clock-big">{_esc(now.strftime("%I:%M %p").lstrip("0"))}</div>
      <div class="clock-sub">Updated { _esc(now.tzname() or "") } &middot; {data["refresh_min"]}m cycle</div>
    </div>
  </div>

  <div class="grid">
    <div class="col">
      <div class="card">
        <div class="card-title">Weather <span class="sub">{_esc(weather.get("city", ""))}</span></div>
        {weather_body}
      </div>

      <div class="card" style="flex: 1;">
        <div class="card-title">Calendar <span class="sub">Agenda</span></div>
        {cal_body}
      </div>

      <div class="card">
        <div class="card-title">Tasks &amp; Habits <span class="sub">{_esc(tasks_data.get("source", ""))}</span></div>
        {task_rows}
        {f'<div class="habits">{habit_pills}</div>' if habit_pills else ''}
      </div>
    </div>

    <div class="col">
      <div class="card photo-card">
        <div class="card-title">Frame <span class="sub">300 PPI E-Ink</span></div>
        {photo_body}
      </div>

      <div class="card">
        <div class="card-title">Markets</div>
        <div class="m-grid">{market_rows}</div>
      </div>

      <div class="card">
        <div class="card-title">Smart Home &amp; Dev</div>
        {"".join(extra_rows)}
      </div>

      <div class="card" style="flex: 1;">
        <div class="card-title">Headlines</div>
        {news_rows}
      </div>
    </div>
  </div>

  <div class="footer">
    <div class="quote">&ldquo;{_esc(news["quote_text"])}&rdquo; <span class="quote-a">&mdash; {_esc(news["quote_author"])}</span></div>
  </div>
</body>
</html>"""


def render_dashboard_artifacts(
    data: Dict[str, Any],
    out_dir: Path,
    base_url: str,
    width: int,
    height: int,
    refresh_seconds: int,
) -> Path:
    """Render HTML to grayscale PNG and write TRMNL-compatible /api/display JSON."""
    out_dir.mkdir(parents=True, exist_ok=True)
    html_str = build_html(data, width=width, height=height)

    raw_png = out_dir / "_raw.png"
    final_png = out_dir / "dashboard.png"
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": width, "height": height}, device_scale_factor=1)
        page.set_content(html_str, wait_until="load")
        page.screenshot(path=str(raw_png), full_page=False)
        browser.close()

    with Image.open(raw_png) as img:
        img.convert("L").save(final_png, format="PNG", optimize=True)
    raw_png.unlink(missing_ok=True)

    stamp = data["now"].strftime("%Y%m%d-%H%M%S")
    clean_base = base_url.rstrip("/")
    image_url = f"{clean_base}/dashboard.png?v={stamp}" if clean_base else f"dashboard.png?v={stamp}"

    api_dir = out_dir / "api"
    api_dir.mkdir(parents=True, exist_ok=True)
    display_payload = {
        "status": 0,
        "image_url": image_url,
        "filename": f"dashboard-{stamp}.png",
        "refresh_rate": refresh_seconds,
        "reset_firmware": False,
        "update_firmware": False,
    }
    (api_dir / "display").write_text(json.dumps(display_payload, indent=2), encoding="utf-8")
    (out_dir / "index.html").write_text(
        f'<!DOCTYPE html><html><body style="margin:0;background:#eee;display:flex;justify-content:center;">'
        f'<img src="dashboard.png?v={stamp}" style="max-height:100vh;border:2px solid #000;" />'
        f'</body></html>',
        encoding="utf-8",
    )
    return final_png
