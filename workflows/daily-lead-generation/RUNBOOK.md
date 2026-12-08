# SCOUT daily lead generation: runbook

Runs every day from a scheduled Claude Code session (starts 03:13 Europe/London) and must deliver by **09:00 UK**.
Everything below is driven by `config/lead-generation.json`; change the niche there and nothing else.

## Pipeline

| # | Step | How | Output |
|---|------|-----|--------|
| 1 | Read niche config | every script loads `config/lead-generation.json` | |
| 2 | Select locations | `discover.py`: round-robin across `states_priority`, skips cities already worked for this niche, ≤2 new cities per state per day | `locations_done` table |
| 3 | Discover candidates | `discover.py`: Google Places Text Search per niche search term; drops closed, no phone, toll-free only, <8 or >400 reviews, off-niche, franchise / national, government, duplicates (place ID, phone, domain, name+state, every earlier DNVRLEADS list in the repo), suppression list | `leads` rows, status `candidate` |
| 3b | BBB match | `discover.py`: BBB public search API by phone, then by name | `bbb_url`, rating, accreditation |
| 4 | Queue | `queue.py`: niche keyword in name first, then has website, then most reviews; interleaved across states | `leads/research/queue/*.json`, status `queued` |
| 5 | Split work | `split_batches.py` | `leads/research/work/<date>/bbb_NN.json`, `web_NN.json` |
| 6 | Identify decision-makers | **SCOUT**: one `web-fetch` helper per `bbb_NN.json` with `bbb-reader-prompt.md`; save each answer, then `bbb_to_research.py <answer.json> --name NN` | `leads/research/results/<date>_bbb_NN.json` |
| 6b | Businesses without BBB | **SCOUT**: `web-fetch` with `researcher-prompt.md` (company website); if the site is unreachable, one `WebSearch` per business (`"<name>" <city> owner`); save in `research-schema.json` format | `leads/research/results/<date>_web_NN.json` |
| 7 | Verify contact numbers + owners | `verify.py`: strict rules (see the script docstring); phone types DIRECT / OWNER-OPERATED / GENERAL / UNVERIFIED; E.164 | status `verified` / `backup` / `rejected` |
| 8 | Score | `verify.py`: 100-point model from the config; tiers A ≥85, B ≥70, C ≥50, rejected <50 | `score`, `tier`, `score_json` |
| 9 | Sales intelligence | opportunity + opening, from observed facts only (website review, Google profile, BBB) | `opportunity`, `opening` |
| 10 | Export | `export.py` | files below |
| 11 | Deliver | `build_email.py`, then Drive upload + Gmail send (connectors) | email + Drive folder |
| 12 | Update master DB | `export.py` marks delivered; commit + push `leads/` | `leads/master/dnvrleads.db` |

Loop steps 3–9 until the primary list reaches `daily_target`, the Places cap
(`budget.places_api_max_requests_per_day`) is used, or it is **08:15 UK**. Then export and deliver whatever is verified.
A shortfall of verified owners is reported; the call list is topped up only with `number_only` rows (blank Owner Name), see below.

## Commands

```bash
bash workflows/daily-lead-generation/run_stage.sh prepare        # discover + queue + split
# ... SCOUT research (steps 6 / 6b), saving results files ...
bash workflows/daily-lead-generation/run_stage.sh verify         # check progress (repeatable)
bash workflows/daily-lead-generation/run_stage.sh finish         # verify + export + email manifest
```

## Output files (per day)

| File | Contents |
|---|---|
| `leads/daily/DNVRLEADS_YYYY-MM-DD.csv` | **Call list:** `Owner Name, Phone, Business Name`, highest score first, up to 200 |
| `leads/daily/DNVRLEADS_YYYY-MM-DD_MASTER.xlsx` | Primary, Backup and Rejected sheets with all 26 research fields + evidence |
| `leads/daily/DNVRLEADS_YYYY-MM-DD_GHL.csv` | GoHighLevel import (15 columns, tags) |
| `leads/backup/DNVRLEADS_YYYY-MM-DD_BACKUP.csv` | Verified owners reachable only on a general business line (same 3 columns) |
| `leads/rejected/DNVRLEADS_YYYY-MM-DD_REJECTED.csv` | Researched today but rejected, with the reason |
| `leads/reports/DNVRLEADS_YYYY-MM-DD_REPORT.md` / `_SUMMARY.json` / `_EMAIL.html` | Report, numbers, email body |

## Phone contact types: what counts as evidence

- **VERIFIED OWNER DIRECT BUSINESS LINE**: a public page (usually the company website) prints this number against the owner by name or role ("Call Mike: …", "Owner/Operator John Smith …").
- **VERIFIED OWNER-OPERATED BUSINESS LINE**: the business's published number (BBB and/or Google), where the owner is the business's **sole** listed customer contact on BBB, or the website says the owner personally answers ("you'll talk to me, the owner"). The owner answers this line, but it is not a personal line.
- **VERIFIED GENERAL BUSINESS LINE**: the number is published by the business (Google Business Profile, BBB, website), but other staff are listed as contacts → **backup list**.
- **UNVERIFIED**: nothing above → excluded.

Carrier or line-type lookups (if a validation service is configured later) are stored for information only. They never upgrade a number's type.

## Delivery (step 11)

1. `build_email.py` prints a manifest: subject, the HTML body path, and each file with its `file_ref` (`sha256:<hash>:<path>`).
2. Google Drive: find or create the folder `DNVRLEADS Daily Leads` (`search_files`, then `create_file` with mime type folder), upload each file with
   `create_file` (`base64Content` = the `file_ref`, `disableConversionToGoogleType: true`), and collect the links. Re-run
   `build_email.py --links '{"call_list": "...", ...}'` so the email carries the Drive links.
3. Gmail `send_message` to the account owner: subject from the manifest, `htmlBody` = the contents of the HTML file, attachments =
   the call list, MASTER, GHL and BACKUP files (`content` = `file_ref`, `filename`, `mime`).
4. If Gmail or Drive isn't available: commit + push the files and send a `PushNotification` with the counts and the call-list path.

## Opt-outs / do-not-call

Add a row to `leads/master/suppression.csv` (`business_name,phone,website,date_added,reason`). It is applied at discovery and again at export.
SCOUT never calls, texts or emails prospects. Scrub every call list against the National DNC Registry (and state lists, e.g.
Colorado, Pennsylvania, Massachusetts) before dialling. B2B calls are **not** automatically exempt.

## Call list: always 200 numbers to dial

`config/lead-generation.json` → `call_list.fill_to_target_with_unverified_owner: true` (the owner asked for 200 dialable
numbers a day). The daily CSV is filled in this order, up to `daily_target`:
1. Verified owner on an owner / owner-operated line (Owner Name filled).
2. Verified owner on a general business line (Owner Name filled).
3. `number_only`: an active, in-niche, independent business whose real Google Business Profile number is known but whose
   owner no source confirmed. **Owner Name is left blank** — the caller asks for the owner. Names are never guessed.
Unused `number_only` rows carry over to the next day. Hard rejects (inactive, off-niche, franchise, no phone, opt-out)
never enter the call list. To reach 200 a day, discovery needs about 75 Places requests (≈ $2.60/day list price, inside the
free 1,000/month for ~13 days); `budget.places_api_max_requests_per_day` stays at 33 until the owner approves more.

## Daily Google Sheet (owner's preferred format)

Every day, create ONE Google Sheet in the Drive folder: "DNVRLEADS <date> – 200 Call List", made by uploading the call list CSV
with conversion on (single tab: Owner Name | Phone | Business Name). Put its link at the top of the daily email.
