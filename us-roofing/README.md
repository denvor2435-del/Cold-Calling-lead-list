# US roofing lead list (DNVRLEADS)

Daily list of US roofing contractors with **fewer than 150 Google reviews**, cross-checked on the **BBB** (rating + accreditation). Started 2026-12-02 (replaces the UK kitchen list in the repo root, which is paused).

- `data/cities.txt`: search order, highest roofing potential first (storm/hail-belt metros, warm states first in winter). My own ranking.
- `scripts/build_leads.py`: Google Places search → filters (roofing only, no suppliers/national chains, **no pay-per-call "ghost" listings** on .site/.best/.homes/.online domains) → BBB lookup → `leads/YYYY-MM-DD.xlsx` + `leads/all_leads.csv`.
- Owner names: not available yet. BBB profile pages are behind a bot check, so only the BBB search results (rating, accreditation) are used.
- Google Sheet: see `data/google_sheet.json`.

Run: `cd us-roofing && python3 scripts/build_leads.py` (top up: `MAX_REQUESTS=45 python3 scripts/build_leads.py`). Keep Places requests under 120/day.
