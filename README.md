# Kindle E-Ink Dashboard (KT6 · 1072×1448)

Serverless e-ink dashboard generated every 30 minutes by **GitHub Actions**, hosted on **GitHub Pages**, and displayed on your jailbroken Kindle via **KOReader + `trmnl.koplugin`**.

## 1. GitHub Setup
1. Create a **public** GitHub repository (required for free GitHub Pages) and push this folder to `main`.
2. In GitHub: **Settings → Pages → Build and deployment → Source** → select **GitHub Actions**.
3. Run the **Build & Deploy Kindle Dashboard** workflow once from the **Actions** tab (or push a commit).
4. Optional **Variables** (**Settings → Secrets and variables → Actions → Variables**):
   - `WEATHER_CITY` (default `New York`)
   - `WEATHER_LAT` / `WEATHER_LON` (default `40.7128` / `-74.0060`)
   - `DASHBOARD_TIMEZONE` (default `America/New_York`)
   - `GITHUB_USERNAME` (shows your public GitHub stats)
5. Optional **Secrets** (**Settings → Secrets and variables → Actions → Secrets**):
   - `ICS_URL`: Private `.ics` calendar URL(s), comma-separated
   - `TODOIST_TOKEN`: Todoist API token (if omitted, uses `tasks.md` in this repo)
   - `HA_URL` & `HA_TOKEN`: External HTTPS Home Assistant URL & Long-Lived Access Token
   - `HOMELAB_URLS`: Comma-separated public HTTPS endpoints to ping
   - `DASHBOARD_PATH_PREFIX`: Optional unguessable subpath (e.g. `d/9f4c2a1b`) so your rendered PNG isn't at the site root

## 2. Pictures & Tasks
- Edit `tasks.md` to update tasks and habit pills directly in GitHub.
- Drop `.jpg`, `.png`, or `.webp` files into `photos/` — they are auto-cropped and Floyd-Steinberg dithered for 300 PPI e-ink.

## 3. Kindle Setup (KOReader)
1. Copy `trmnl.koplugin` into `This PC → Kindle → Internal Storage\koreader\plugins\` over USB (or exit KOReader first so MTP reconnects).
2. Restart KOReader, then open **Tools → TRMNL Display → Configure TRMNL**:
   - **Base URL:** `https://<your-username>.github.io/<repo-name>` (plus `/<DASHBOARD_PATH_PREFIX>` if set)
   - **API Key:** leave as-is (ignored by static Pages)
3. Configure battery-saving settings in KOReader:
   - **Settings → Frontlight** → `0`
   - **Settings → Network**: uncheck **Wi-Fi connection**, set **Action when Wi-Fi is off** = `turn on`, **Action when done with Wi-Fi** = `turn off`
   - **Tools → More tools → Keep alive** → enable
   - **Settings → Device → Auto suspend timeout** → disable
4. Start the dashboard: **Tools → TRMNL Display → Start dashboard** (or test once with **Fetch screen now**).
