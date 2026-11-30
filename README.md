# Tri-State Chamber Leads Suite (WV · PA · OH)

> **Download Samsung Galaxy S25 Ultra APK (v1.0.0):** [TriStateChamberLeads-S25Ultra.apk](https://github.com/adaryusrgillum/chamber-leads-suite/releases/download/v1.0.0/TriStateChamberLeads-S25Ultra.apk) · [View v1.0.0 Release](https://github.com/adaryusrgillum/chamber-leads-suite/releases/tag/v1.0.0)

Resumable multi-platform Chamber of Commerce scraper and offline-first Samsung Galaxy S25 Ultra (Android 15 / API 35) Jetpack Compose APK.

## Scraped Dataset Summary

- **States Covered:** Ohio (`OH`), Pennsylvania (`PA`), West Virginia (`WV`)
- **Chambers Discovered:** 525 unique websites (`310 OH`, `156 PA`, `59 WV`)
  - **Open Directories Scraped:** 94 (`62 OH`, `27 PA`, `5 WV`)
  - **Blocked by Anti-Bot Gate:** 40 (`28 OH`, `10 PA`, `2 WV`)
  - **No Public Directory Detected:** 391 (`220 OH`, `119 PA`, `52 WV`)
- **Unique Businesses Collected:** **20,146** (`14,297 OH`, `5,327 PA`, `522 WV`)
- **Contact Coverage:**
  - **Phone:** 19,165
  - **Website:** 10,924
  - **Email:** 3,653
  - **Social Media Links:** 2,831
  - **Public Social Follower Counts:** 44 (where publicly exposed without login walls: X/Twitter & YouTube)

## Project Structure

- `scraper/` — Resumable Python + Playwright Atlas pipeline (`discover_chambers.py`, `chamber_scraper.py`, `atlas_scraper.mjs`, `enrichment.py`, `extractors.py`, `niche_classifier.py`, `exporter.py`, `runner.py`, `db.py`)
- `tests/` — Unit tests (`python -m unittest discover -s tests -v`)
- `data/` — SQLite checkpoint database (`chambers.db`) and exports (`wv_pa_oh_chamber_leads.csv`, `.xlsx`, `.json`, `chamber_leads_mobile.db`)
- `android-app/` — Native Kotlin + Jetpack Compose Material 3 Android app (`compileSdk 35`, `targetSdk 35`, `minSdk 26`) with bundled offline SQLite database, multi-filter search, niche sheet, one-tap Call/Email/Website/Maps, social follower badges, and CSV ShareSheet export
- `dist/TriStateChamberLeads-S25Ultra.apk` — Ready-to-sideload debug-signed APK

## Scraper Usage

```bash
pip install -r requirements.txt
python -m scraper.runner discover
python -m scraper.runner scrape
python -m scraper.runner enrich
python -m scraper.runner export
python -m scraper.runner status
```

## Android APK Build

```bash
cd android-app
gradle testDebugUnitTest assembleDebug
```
