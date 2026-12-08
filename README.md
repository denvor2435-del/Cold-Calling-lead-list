# DNVRLEADS lead lists

## SCOUT (Agent 04): daily verified-owner leads (current: US snow removal)

SCOUT delivers up to 200 new, verified business owners every morning by 09:00 UK.
- **Call list:** `leads/daily/DNVRLEADS_YYYY-MM-DD.csv`, with exactly three columns: `Owner Name, Phone, Business Name` (phones in +1 E.164).
- Also each day: `_MASTER.xlsx` (full research + evidence), `_GHL.csv` (GoHighLevel import), `leads/backup/…_BACKUP.csv`
  (verified owners on general business lines), and `leads/reports/…_REPORT.md`.
- Agent: `.claude/agents/scout.md`. Config (niche, locations, scoring, budget): `config/lead-generation.json`.
- Procedure: `workflows/daily-lead-generation/RUNBOOK.md`. Master database: `leads/master/dnvrleads.db` (SQLite).
  Opt-outs: `leads/master/suppression.csv`.
- Scripts: `scripts/lead-research/` (discover, BBB match, queue), `scripts/lead-verification/verify.py`,
  `scripts/lead-export/export.py`, `scripts/lead-delivery/build_email.py`.

The older lists below are paused.

---

## UK kitchen companies (paused)

Daily list of kitchen design & installation companies (showrooms / supply + fit) with **fewer than 150 Google reviews**, for DNVRLEADS cold calling.

- `leads/YYYY-MM-DD.xlsx`: that day's call sheet, kept simple: Business name, Owner name, Phone, Reviews, Area (sorted by area). Import into Google Sheets via File → Import → Upload.
- `leads/all_leads.csv`: every lead so far with full detail (website, address, Companies House no., all directors), sorted by city then date.
- `data/towns.txt`: search order (highest potential first). Each run carries on down the list.
- `data/seen_place_ids.json`: companies already listed, so nobody appears twice.
- `data/run_log.json`: leads and Google API requests used per run (keep requests inside the free allowance).

Filters: open businesses only; national chains removed (Howdens, Wren, Magnet, Harvey Jones, Tom Howley, Neptune…); off-niche trades removed (bathrooms, tiles, stone, builders, carpenters, interior designers, fit-only fitters). Franchise showrooms are kept but flagged.

Run: `python3 scripts/build_leads.py` (needs the Places API key saved as a network secret for `places.googleapis.com`, header `X-Goog-Api-Key`).

Owner names: `python3 scripts/add_directors.py` looks up active directors on the public Companies House register. "(verify)" = name-only match, confirm on the call. Blank = no limited company found (likely a sole trader), ask for "the owner".

Before dialling: check each number against TPS/CTPS (sole traders are often registered).
