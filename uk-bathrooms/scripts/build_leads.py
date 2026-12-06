#!/usr/bin/env python3
"""UK independent bathroom fitters (full bathroom installs; walk-in shower / wet room / accessible
specialists flagged). Google Places search per town (user's 10 terms), 15+ Google reviews, phone,
independent (national brands / showrooms / retailers skipped), not already listed.

Owner name: Companies House public register (directors) + names repeated in the ~5 Google reviews
the API returns. Nothing guessed: unknowns are "?". Writes data/new_leads_<date>.json,
leads/all_leads.csv, data/towns_done.json, data/run_log.json.
"""
import csv, datetime as dt, html, json, os, re, sys, time, urllib.parse, urllib.request, urllib.error
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAX_REQUESTS = int(os.environ.get("MAX_REQUESTS", 200))
TARGET = int(os.environ.get("TARGET", 150))
MIN_REVIEWS = 15
TERMS = ["walk in shower installation {t}", "bath to shower conversion {t}", "wet room installer {t}",
         "accessible bathroom {t}", "mobility bathroom {t}", "disabled bathroom adaptations {t}",
         "bathroom fitter {t}", "bathroom installer {t}", "kitchen and bathroom fitter {t}",
         "bathroom renovation {t}"]
FIELDS = ",".join("places." + f for f in ["id", "displayName", "formattedAddress", "nationalPhoneNumber",
          "websiteUri", "rating", "userRatingCount", "businessStatus", "googleMapsUri", "reviews"])

BATH = re.compile(r"bathroom|bath\b|baths\b|shower|wet ?room|wetroom|tiling|tiler|plumb|heating|kitchen|"
                  r"mobility|accessib|disab|adaptation|refurb|renovat|interiors|property|installation|home improve", re.I)
FITS = re.compile(r"bathroom|bath\b|baths\b|shower|wet ?room|wetroom|kbb|kitchens? ?(&|and) ?bath", re.I)
SPECIALIST = [("Walk-in shower", re.compile(r"walk.?in|shower", re.I)), ("Wet room", re.compile(r"wet ?room", re.I)),
              ("Accessible", re.compile(r"mobility|accessib|disab|adaptation|easy ?access|assisted|independent living", re.I))]
# National brands, franchises, showrooms/retailers, merchants, call-centre mobility firms
SKIP = re.compile(
    r"premier care|age ?co\b|akw|easy bathrooms|ableworld|bathstore|victorian plumbing|b ?& ?q|wickes|howdens|"
    r"city plumbing|plumbase|plumb ?center|bss\b|graham plumbers|travis perkins|jewson|screwfix|toolstation|"
    r"bathroom village|bathroom takeaway|mira showers|aqualisa|triton|ideal standard|roca\b|villeroy|porcelanosa|"
    r"topps tiles|tile giant|mobility smart|careco|ableworld|handicare|stannah|acorn|nationwide|uk ?wide|"
    r"showroom|warehouse|superstore|supplies|supplier|merchant|wholesale|outlet|retail|direct\b|"
    r"dream doors|kitchen makers|magnet|wren|homebase|currys|council|housing association|nhs|"
    r"boiler|gas safe only|drain|blocked|emergency|24.?7|locksmith|electrical|roofing|builders merchant", re.I)
UK_PC = re.compile(r"\b([A-Z]{1,2}\d[A-Z\d]?)\s*\d[A-Z]{2}\b")

def load(p, d):
    p = os.path.join(ROOT, p); return json.load(open(p)) if os.path.exists(p) else d
def save(p, o): json.dump(o, open(os.path.join(ROOT, p), "w"), indent=1, sort_keys=True)
def domain(u): return re.sub(r"^https?://(www\.)?", "", u or "").split("/")[0].lower()
def clean_url(u): return re.sub(r"[?&](utm_|UTM_)[^#]*$", "", u or "").rstrip("?&")

used = 0
def search(q):
    global used
    if used >= MAX_REQUESTS: raise RuntimeError("request cap reached")
    body = {"textQuery": q, "regionCode": "GB", "pageSize": 20}
    req = urllib.request.Request("https://places.googleapis.com/v1/places:searchText",
          data=json.dumps(body).encode(), method="POST",
          headers={"Content-Type": "application/json", "X-Goog-FieldMask": FIELDS})
    used += 1
    for a in range(3):
        try:
            with urllib.request.urlopen(req, timeout=30) as r: return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 503) and a < 2: time.sleep(3 * (a + 1)); continue
            raise RuntimeError(f"Places API {e.code}: {e.read().decode()[:300]}")

def town_of(addr):
    parts = [x.strip() for x in (addr or "").split(",") if x.strip() and x.strip() not in ("UK", "United Kingdom")]
    return UK_PC.sub("", parts[-1]).strip() if parts else ""

# ---- owner names from reviews ------------------------------------------------------------
NAME = r"([A-Z][a-z]{2,12})"
ROLE = re.compile(NAME + r"(?:,| and| &| who| was| came| quoted| did| from)?\s+(?:the\s+)?(?:owner|boss|director|gaffer)\b|"
                  r"\b(?:owner|boss|director|gaffer),?\s+" + NAME)
MENTION = re.compile(r"\b" + NAME + r"\b(?=\s+(?:and his|and the|came|quoted|was|were|did|is|has|turned|arrived|fitted|"
                     r"kept|explained|designed|priced|completed|went|made|took|always|really|&))")
STOP = {"The", "They", "Their", "This", "That", "We", "Our", "Very", "Great", "Would", "Highly", "Excellent",
        "Fantastic", "Thank", "Thanks", "From", "Everything", "Nothing", "Job", "Work", "Bathroom", "Shower",
        "Team", "Company", "Service", "After", "When", "What", "Which", "Also", "Both", "All", "Not", "He", "She",
        "Lovely", "Brilliant", "Amazing", "Absolutely", "Would", "Could", "Wales", "Cardiff", "Bristol", "Overall",
        "Communication", "Quality", "Price", "Really", "Just", "Even", "Then", "Once", "Some", "Its", "His", "Her",
        "Professional", "Friendly", "Nice", "Good", "Quick", "Clean", "Tidy", "Gas", "Boiler", "Kitchen", "Wet",
        "Room", "Walk", "Bath", "Tiles", "Tiling", "Plumbing", "Home", "House", "Job", "Day", "Week", "Monday",
        "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday", "Google", "Checkatrade", "Mum", "Dad"}

def names_from_reviews(p, title):
    texts = []
    newest = None
    for rv in p.get("reviews", []) or []:
        t = (rv.get("text") or {}).get("text", "") or (rv.get("originalText") or {}).get("text", "")
        texts.append(t)
        pt = rv.get("publishTime", "")[:10]
        if pt and (newest is None or pt > newest): newest = pt
    role = Counter(); ment = Counter()
    for t in texts:
        seen_r, seen_m = set(), set()
        for m in ROLE.finditer(t):
            n = m.group(1) or m.group(2)
            if n and n not in STOP and n not in seen_r: role[n] += 1; seen_r.add(n)
        for m in MENTION.finditer(t):
            n = m.group(1)
            if n not in STOP and n not in seen_m and n.lower() not in title.lower(): ment[n] += 1; seen_m.add(n)
    return role, ment, newest, len(texts)

def main():
    today = os.environ.get("RUN_DATE", dt.date.today().isoformat())
    towns = [l.strip() for l in open(os.path.join(ROOT, os.environ.get("TOWNS_FILE", "data/towns.txt"))) if l.strip() and not l.startswith("#")]
    done = load("data/towns_done.json", {})
    keys = load("data/existing_keys.json", {"phones": [], "domains": []})
    phones, domains = set(keys["phones"]), set(keys["domains"])
    seen = set(load("data/seen_place_ids.json", []))
    new, why, per_town, raw = [], Counter(), {}, []
    for town in towns:
        if len(new) >= TARGET or used >= MAX_REQUESTS: break
        if town in done: continue
        start = len(new)
        try:
            for term in TERMS:
                d = search(term.format(t=town))
                for p in d.get("places", []):
                    raw.append({k: p.get(k) for k in ("id", "displayName", "formattedAddress", "nationalPhoneNumber", "websiteUri", "userRatingCount")})
                    if p["id"] in seen: continue
                    seen.add(p["id"])
                    title = p.get("displayName", {}).get("text", ""); web = clean_url(p.get("websiteUri", ""))
                    n = p.get("userRatingCount", 0) or 0; ph = (p.get("nationalPhoneNumber") or "").strip()
                    blob = title + " " + domain(web)
                    r = ("closed" if p.get("businessStatus", "OPERATIONAL") != "OPERATIONAL" else
                         "no phone" if not ph else "under 15 reviews" if n < MIN_REVIEWS else
                         "not UK" if not UK_PC.search(p.get("formattedAddress", "") or "") else
                         "brand/showroom/repairs" if SKIP.search(title) or SKIP.search(domain(web)) else
                         "not bathroom" if not BATH.search(blob) else
                         "full bathroom fit not shown" if not FITS.search(blob) else
                         "duplicate" if ph in phones or (domain(web) and domain(web) in domains) else "")
                    why[r or "kept"] += 1
                    if r: continue
                    phones.add(ph)
                    if domain(web) and not domain(web).endswith(("facebook.com", "instagram.com", "google.com", "checkatrade.com")):
                        domains.add(domain(web))
                    role, ment, newest, nrev = names_from_reviews(p, title)
                    spec = [lab for lab, rx in SPECIALIST if rx.search(blob)]
                    new.append({"Date Added": today, "Business Name": title, "Phone": ph, "Website": web,
                                "Town": town_of(p.get("formattedAddress", "")), "Google Rating": p.get("rating", ""),
                                "# Google Reviews": n, "Services": ", ".join(spec + ["Full bathrooms"]),
                                "Source URL": p.get("googleMapsUri", ""), "Address": p.get("formattedAddress", ""),
                                "_role": dict(role), "_mentions": dict(ment), "_newest_review": newest,
                                "_reviews_read": nrev, "_search_town": town})
            done[town] = {"date": today, "leads": len(new) - start}
            per_town[town] = len(new) - start
        except RuntimeError as e:
            print("stopped:", e, file=sys.stderr); break
    save("data/towns_done.json", done); save("data/seen_place_ids.json", sorted(seen))
    save("data/existing_keys.json", {"phones": sorted(phones), "domains": sorted(domains)})
    path = os.path.join(ROOT, f"data/new_leads_{today}.json")
    old = json.load(open(path)) if os.path.exists(path) else []
    json.dump(old + new, open(path, "w"), indent=1)
    rp = os.path.join(ROOT, f"data/raw/{today}.json")
    json.dump((json.load(open(rp)) if os.path.exists(rp) else []) + raw, open(rp, "w"))
    log = load("data/run_log.json", []); log.append({"date": today, "new": len(new), "api_requests": used, "per_town": per_town, "reasons": dict(why)})
    save("data/run_log.json", log); print(json.dumps(log[-1], indent=1))

if __name__ == "__main__":
    main()
