#!/usr/bin/env python3
"""Daily US roofing lead list: roofing contractors with < 150 Google reviews,
cross-checked on the BBB (rating + accreditation).

Cities are searched in priority order (data/cities.txt). Companies already listed on
earlier days are skipped (data/seen_place_ids.json). Writes leads/YYYY-MM-DD.xlsx and
leads/all_leads.csv, sorted by city then date. The Google Places key is injected by the
session's network proxy.
"""
import csv, datetime as dt, json, os, re, sys, time, urllib.parse, urllib.request, urllib.error
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TARGET = int(os.environ.get("TARGET", 150))
MAX_REVIEWS = 150
MAX_REQUESTS = int(os.environ.get("MAX_REQUESTS", 60))
QUERIES = ["roofing contractor {t}", "roofer {t}", "roof replacement {t}"]
FIELDS = ",".join("places." + f for f in [
    "id", "displayName", "formattedAddress", "nationalPhoneNumber", "websiteUri",
    "rating", "userRatingCount", "businessStatus", "googleMapsUri"]) + ",nextPageToken"

ROOF = re.compile(r"roof", re.I)
# Suppliers, big national remodelers, and non-roofing trades that show up in roofing searches
EXCLUDE = re.compile(r"abc supply|beacon|srs |srs distribution|home depot|lowe'?s|menards|roofing supply|"
                     r"supply co|wholesale|distribut|erie home|power home|leaf ?filter|bath fitter|"
                     r"roof cleaning|soft wash|pressure wash|insurance|adjuster|inspection only|"
                     r"school|academy|training|association|union|rental|dumpster|metal sales|"
                     r"manufactur", re.I)
FRANCHISE = re.compile(r"mighty dog|roof ?medic|dream home roof|roofing by valor|kanga roof|"
                       r"roofmaxx|roof maxx|5 ?star roofing|storm guard|bone dry|rhino shield", re.I)
COLS = ["City", "Date", "Company", "Phone", "Google reviews", "Rating", "BBB rating", "BBB accredited",
        "Franchise?", "Owner / principal", "Website", "Address", "Google Maps", "Call outcome", "Notes"]

def load(path, default):
    p = os.path.join(ROOT, path)
    return json.load(open(p)) if os.path.exists(p) else default

def save(path, obj):
    json.dump(obj, open(os.path.join(ROOT, path), "w"), indent=1, sort_keys=True)

requests_used = 0
def search(query, token=None):
    global requests_used
    if requests_used >= MAX_REQUESTS:
        raise RuntimeError("request cap reached")
    body = {"textQuery": query, "regionCode": "US", "pageSize": 20}
    if token: body["pageToken"] = token
    req = urllib.request.Request("https://places.googleapis.com/v1/places:searchText",
        data=json.dumps(body).encode(), method="POST",
        headers={"Content-Type": "application/json", "X-Goog-FieldMask": FIELDS})
    requests_used += 1
    for a in range(3):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 503) and a < 2: time.sleep(3 * (a + 1)); continue
            raise RuntimeError(f"Places API {e.code}: {e.read().decode()[:300]}")

US_ADDR = re.compile(r",\s*([^,]+),\s*([A-Z]{2})\s+\d{5}(?:-\d{4})?(?:,\s*USA)?$")
def city_of(address):
    m = US_ADDR.search(address or "")
    return (f"{m.group(1).strip()}, {m.group(2)}", m.group(2)) if m else (None, None)

# Pay-per-call "ghost" listings: fake family-name roofers on throwaway domains (e.g.
# garciaroofing.best/fort-worth) that forward to a lead broker, not a real owner.
GHOST_TLD = re.compile(r"\.(site|best|homes|online|top|pro|click|info)$", re.I)
GHOST_NAME = re.compile(r"brothers|& sons|\bsons\b|family", re.I)

def is_ghost(title, website, bbb_rating=None):
    domain = re.sub(r"^https?://(www\.)?", "", website or "").split("/")[0]
    if GHOST_TLD.search(domain) or "topusabiz" in (website or "") or domain in ("roofrepair.day", "thegarciabrothersllc.com", "allprorooftx.com"): return True
    return bool(bbb_rating == "Not on BBB" and GHOST_NAME.search(title) and not website)

def fit(title, website):
    domain = re.sub(r"^https?://(www\.)?", "", website or "").split("/")[0]
    if is_ghost(title, website): return "ghost listing"
    if EXCLUDE.search(title) or EXCLUDE.search(domain): return "excluded"
    if ROOF.search(title) or ROOF.search(domain): return ""
    return "no roofing signal"

def bbb_lookup(name, city, state):
    """BBB public search: returns (rating, accredited) for the best name match, or ('','')."""
    q = urllib.parse.urlencode({"find_text": name, "find_loc": f"{city}, {state}", "page": 1})
    req = urllib.request.Request("https://www.bbb.org/api/search?" + q,
                                 headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            res = json.load(r).get("results", [])
    except Exception:
        return "", ""
    norm = lambda s: re.sub(r"[^a-z0-9]", "", re.sub(r"\b(llc|inc|co|corp|company|ltd)\b", "", s.lower()))
    want = norm(name)
    for b in res[:8]:
        have = norm(re.sub(r"<[^>]+>", "", b.get("businessName", "")))
        if want and (want == have or want in have or have in want) and b.get("state") == state:
            return b.get("rating") or "NR", "Yes" if b.get("bbbMember") else "No"
    return "Not on BBB", ""

def main():
    today = os.environ.get("RUN_DATE", dt.date.today().isoformat())
    cities = [l.strip() for l in open(os.path.join(ROOT, "data/cities.txt")) if l.strip() and not l.startswith("#")]
    seen = set(load("data/seen_place_ids.json", []))
    done = load("data/cities_done.json", {})
    master = os.path.join(ROOT, "leads/all_leads.csv")
    rows = list(csv.DictReader(open(master))) if os.path.exists(master) else []
    leads = [r for r in rows if r["Date"] == today]
    rows = [r for r in rows if r["Date"] != today]
    phones = {r["Phone"] for r in rows + leads}
    raw = []
    for city in cities:
        if len(leads) >= TARGET or requests_used >= MAX_REQUESTS: break
        if city in done: continue
        try:
            for q in QUERIES:
                token, pages = None, 0
                while pages < 3:
                    d = search(q.format(t=city), token); pages += 1
                    for p in d.get("places", []):
                        raw.append(p)
                        pid, title = p["id"], p.get("displayName", {}).get("text", "")
                        n = p.get("userRatingCount", 0) or 0
                        phone = p.get("nationalPhoneNumber", "")
                        c, st = city_of(p.get("formattedAddress", ""))
                        if (pid in seen or p.get("businessStatus", "OPERATIONAL") != "OPERATIONAL" or not c
                                or n >= MAX_REVIEWS or not phone or phone in phones
                                or fit(title, p.get("websiteUri", ""))):
                            continue
                        seen.add(pid); phones.add(phone)
                        leads.append({"City": c, "Date": today, "Company": title, "Phone": phone,
                                      "Google reviews": n, "Rating": p.get("rating", ""),
                                      "BBB rating": "", "BBB accredited": "",
                                      "Franchise?": "Yes" if FRANCHISE.search(title) else "",
                                      "Owner / principal": "", "Website": p.get("websiteUri", ""),
                                      "Address": p.get("formattedAddress", ""),
                                      "Google Maps": p.get("googleMapsUri", ""), "Call outcome": "", "Notes": ""})
                    token = d.get("nextPageToken")
                    if not token: break
                    time.sleep(2)
            done[city] = today
        except RuntimeError as e:
            print("stopped:", e, file=sys.stderr); break
    for r in leads:  # BBB cross-check
        if not r["BBB rating"]:
            c, st = r["City"].rsplit(", ", 1)
            r["BBB rating"], r["BBB accredited"] = bbb_lookup(r["Company"], c, st)
            time.sleep(0.4)
    leads = [r for r in leads if not is_ghost(r["Company"], r["Website"], r["BBB rating"])]
    leads.sort(key=lambda r: (r["City"], r["Company"]))
    write_xlsx(os.path.join(ROOT, f"leads/{today}.xlsx"), leads, today)
    if raw:
        rp = os.path.join(ROOT, f"data/raw/{today}.json")
        json.dump((json.load(open(rp)) if os.path.exists(rp) else []) + raw, open(rp, "w"))
    rows += [{k: r.get(k, "") for k in COLS} for r in leads]
    rows.sort(key=lambda r: (r["City"], r["Date"]))
    with open(master, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS); w.writeheader(); w.writerows(rows)
    save("data/seen_place_ids.json", sorted(seen)); save("data/cities_done.json", done)
    log = load("data/run_log.json", [])
    log.append({"date": today, "leads": len(leads), "api_requests": requests_used,
                "cities_done": sorted(c for c, d in done.items() if d == today)})
    save("data/run_log.json", log)
    print(json.dumps(log[-1]))

def clean_url(u):
    """Drop Google tracking tags (?utm_...) so the link is readable."""
    return re.sub(r"[?&](utm_|UTM_)[^#]*$", "", u or "").rstrip("?&")

SIMPLE = [("Business name", 38), ("Owner name", 22), ("Phone", 16), ("Reviews", 9), ("BBB rating", 11), ("Area", 20), ("Website", 40)]
def sheet_rows(leads):
    return [[r["Company"], r.get("Owner / principal", ""), r["Phone"], int(r["Google reviews"] or 0),
             r.get("BBB rating", ""), r["City"], clean_url(r.get("Website", ""))] for r in sorted(leads, key=lambda r: (r["City"], r["Company"]))]

def write_xlsx(path, leads, today):
    wb = Workbook(); ws = wb.active; ws.title = today
    ws.append([c for c, _ in SIMPLE])
    for row in sheet_rows(leads): ws.append(row)
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF"); c.fill = PatternFill("solid", fgColor="1F3864")
    for i, (_, w) in enumerate(SIMPLE, 1): ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A2"; ws.auto_filter.ref = ws.dimensions
    wb.save(path)

if __name__ == "__main__":
    main()
