#!/usr/bin/env python3
"""US residential garage floor coating companies (epoxy / polyaspartic / polyurea / flake / metallic).

Keeps a business only if: it looks like a residential coating installer, has 15+ Google reviews
and a phone number. Skips paint stores, product/supply sellers, DIY kits, flooring showrooms,
industrial-only firms, garage-door companies, and anything already listed (phone or website).
Owner names come only from Google reviews that name the owner (e.g. "Mike, the owner"); nothing
is guessed. Writes data/new_leads_<date>.json + leads/all_leads.csv and data/cities_done.json.
"""
import csv, datetime as dt, json, os, re, sys, time, urllib.request, urllib.error

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAX_REQUESTS = int(os.environ.get("MAX_REQUESTS", 250))
TARGET = int(os.environ.get("TARGET", 400))
MIN_REVIEWS = 15
TERMS = ["garage floor coating {c}", "epoxy garage floor {c}", "epoxy flooring {c}",
         "concrete coatings {c}", "polyaspartic floor coating {c}", "garage makeover {c}"]
FIELDS = ",".join("places." + f for f in [
    "id", "displayName", "formattedAddress", "nationalPhoneNumber", "websiteUri", "rating",
    "userRatingCount", "businessStatus", "googleMapsUri", "reviews"]) + ",nextPageToken"

RELEVANT = re.compile(r"epoxy|coating|garage|floor|polyaspartic|polyurea|resin|flake|metallic|concrete", re.I)
SKIP = re.compile(
    r"garage door|overhead door|sherwin|home depot|lowe'?s|ace hardware|benjamin moore|paint store|"
    r"supply|supplies|wholesale|distribut|store\b|shop\b|depot|warehouse|rust-?oleum|kit\b|diy|"
    r"floor ?& ?decor|carpet|tile|hardwood|lumber|ll flooring|flooring america|showroom|"
    r"industrial|manufactur|janitorial|cleaning|pressure wash|driveway|foundation repair|"
    r"concrete (pumping|cutting|contractor|construction)|ready ?mix|asphalt|pool|roofing|plumb|"
    r"garage door|storage units?|self storage|school|training|clothing|automotive|auto garage|auto repair|"
    r"detail garage|car detail|overhead|liquidator|building materials|products?$|coating products|"
    r"kitchen|bath\b|remodeling$|classes|deck ?& ?dock|rubberized|roof coating|powder ?coat|racedeck|"
    r"rhino coatings", re.I)
# Generic flooring names with no coating word can't be verified as garage-coating installers from
# here (websites are not reachable), so they are skipped rather than guessed.
CORE = re.compile(r"epoxy|coating|coat\b|garage ?floor|polyasp|polyurea|resin|flake|metallic|kote", re.I)
FRANCHISES = ["Garage Force", "GarageExperts", "Garage Experts", "Premier Garage", "Garage Living",
              "Penntek", "Granite Garage Floors", "Concrete Craft", "Hello Garage", "Tailored Living",
              "Floor Coatings Etc", "Diamond Pro", "Garage Kings", "Elite Garage Floors",
              "Epoxy Coating Specialists", "Bay Area Concrete Coatings", "Floorguard", "PremierGarage",
              "Garage Floor Coating of", "Monkey Bars", "Global Garage Flooring", "Wise Coatings", "Galaxy Concrete Coatings",
              "Checkmate Coatings", "GarageFloorCoating.com", "Garage Up", "Quality Epoxy", "Kickin' Concrete", "Valor Garage",
              "Polycoat Pros", "Prestige Floor Coatings", "Garage Doctor", "Sani-Tred", "Ultimate Garage"]
CABINETS = re.compile(r"cabinet|storage|organiz|closet|slatwall|shelving|garage makeover|garage living|monkey bars|"
                      r"tailored living|premier ?garage|garage experts|garageexperts", re.I)
OWNER_PATTERNS = [
    re.compile(r"\b([A-Z][a-z]{2,15})\s*\(\s*(?:the\s+)?owner\s*\)"),
    re.compile(r"\b([A-Z][a-z]{2,15}),?\s+(?:the|our)\s+owner\b"),
    re.compile(r"\bowner,?\s+([A-Z][a-z]{2,15})\b"),
    re.compile(r"\b([A-Z][a-z]{2,15})\s+is\s+the\s+owner\b"),
]
NOT_NAMES = {"The", "And", "They", "Their", "This", "That", "Great", "Very", "Business", "Company",
             "Garage", "Epoxy", "Floor", "Floors", "Coating", "Coatings", "Thank", "Thanks", "Highly",
             "Owner", "Owners", "His", "Her", "She", "Our", "Was", "Who", "Its", "Also", "Then"}

def load(p, d):
    p = os.path.join(ROOT, p); return json.load(open(p)) if os.path.exists(p) else d
def save(p, o): json.dump(o, open(os.path.join(ROOT, p), "w"), indent=1, sort_keys=True)

used = 0
def search(q, token=None):
    global used
    if used >= MAX_REQUESTS: raise RuntimeError("request cap reached")
    body = {"textQuery": q, "regionCode": "US", "pageSize": 20}
    if token: body["pageToken"] = token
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

ADDR = re.compile(r",\s*([^,]+),\s*([A-Z]{2})\s+\d{5}(?:-\d{4})?(?:,\s*USA)?$")
def domain(u): return re.sub(r"^https?://(www\.)?", "", u or "").split("/")[0].lower()
def clean_url(u): return re.sub(r"[?&](utm_|UTM_)[^#]*$", "", u or "").rstrip("?&")
def fmt_phone(p):
    d = re.sub(r"\D", "", p or "")
    if len(d) == 11 and d[0] == "1": d = d[1:]
    return f"({d[:3]}) {d[3:6]}-{d[6:]}" if len(d) == 10 else ""

def owner_from_reviews(p):
    for rv in p.get("reviews", []) or []:
        text = (rv.get("text") or {}).get("text", "") or (rv.get("originalText") or {}).get("text", "")
        for pat in OWNER_PATTERNS:
            m = pat.search(text)
            if m and m.group(1) not in NOT_NAMES:
                return m.group(1), rv.get("googleMapsUri") or p.get("googleMapsUri", "")
    return "", ""

def classify(title, web):
    blob = title + " " + domain(web)
    if SKIP.search(title) or SKIP.search(domain(web)): return "skip"
    if not RELEVANT.search(blob): return "irrelevant"
    if not CORE.search(blob) and not any(f.lower().replace(" ", "") in title.lower().replace(" ", "") for f in FRANCHISES):
        return "no floor-coating signal"
    if re.search(r"cabinet coatings|auto|car care", blob, re.I): return "skip"
    return ""

def main():
    today = os.environ.get("RUN_DATE", dt.date.today().isoformat())
    cities = [l.strip() for l in open(os.path.join(ROOT, "data/cities.txt")) if l.strip() and not l.startswith("#")]
    done = load("data/cities_done.json", {})
    existing = load("data/existing_keys.json", {"phones": [], "domains": []})
    phones, domains = set(existing["phones"]), set(existing["domains"])
    seen = set(load("data/seen_place_ids.json", []))
    new, per_city, raw, why = [], {}, [], {}
    for city in cities:
        if len(new) >= TARGET or used >= MAX_REQUESTS: break
        if city in done: continue
        start = len(new)
        try:
            for t in TERMS:
                token, pages = None, 0
                while pages < 2:
                    d = search(t.format(c=city), token); pages += 1
                    for p in d.get("places", []):
                        raw.append({k: p.get(k) for k in ("id", "displayName", "formattedAddress", "nationalPhoneNumber", "websiteUri", "rating", "userRatingCount")})
                        if p["id"] in seen: continue
                        seen.add(p["id"])
                        title = p.get("displayName", {}).get("text", "")
                        web = clean_url(p.get("websiteUri", ""))
                        n = p.get("userRatingCount", 0) or 0
                        ph = fmt_phone(p.get("nationalPhoneNumber", ""))
                        m = ADDR.search(p.get("formattedAddress", "") or "")
                        r = ("closed" if p.get("businessStatus", "OPERATIONAL") != "OPERATIONAL" else
                             "no phone" if not ph else "under 15 reviews" if n < MIN_REVIEWS else
                             "not US address" if not m else classify(title, web) or
                             ("duplicate" if ph in phones or (domain(web) and domain(web) in domains) else ""))
                        why[r or "kept"] = why.get(r or "kept", 0) + 1
                        if r: continue
                        phones.add(ph)
                        if domain(web) and not domain(web).endswith(("facebook.com", "instagram.com", "google.com", "yelp.com")):
                            domains.add(domain(web))
                        fr = next((f for f in FRANCHISES if f.lower().replace(" ", "") in title.lower().replace(" ", "")), "")
                        owner, osrc = owner_from_reviews(p)
                        notes = []
                        if owner: notes.append(f"Owner first name from a Google review ({osrc})")
                        new.append({"Date Added": today, "Business Name": title, "Owner Name": owner, "Phone": ph,
                                    "Website": web, "City": m.group(1).strip(), "State": m.group(2),
                                    "Google Rating": p.get("rating", ""), "# Reviews": n,
                                    "Garage Cabinets/Storage?": "Y" if CABINETS.search(title + " " + domain(web)) else "?",
                                    "Franchise?": fr or "?", "Source URL": p.get("googleMapsUri", ""),
                                    "Call Outcome": "", "Follow-up Date": "", "Notes": "; ".join(notes),
                                    "_search_city": city})
                    token = d.get("nextPageToken")
                    if not token: break
                    time.sleep(2)
            done[city] = {"date": today, "leads": len(new) - start}
            per_city[city] = len(new) - start
        except RuntimeError as e:
            print("stopped:", e, file=sys.stderr); break
    save("data/cities_done.json", done)
    save("data/seen_place_ids.json", sorted(seen))
    save("data/existing_keys.json", {"phones": sorted(phones), "domains": sorted(domains)})
    json.dump(new, open(os.path.join(ROOT, f"data/new_leads_{today}.json"), "w"), indent=1)
    rp = os.path.join(ROOT, f"data/raw/{today}.json")
    json.dump((json.load(open(rp)) if os.path.exists(rp) else []) + raw, open(rp, "w"))
    master = os.path.join(ROOT, "leads/all_leads.csv")
    cols = [k for k in new[0] if not k.startswith("_")] if new else None
    if cols:
        old = list(csv.DictReader(open(master))) if os.path.exists(master) else []
        with open(master, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore"); w.writeheader(); w.writerows(old + new)
    log = load("data/run_log.json", []); log.append({"date": today, "new": len(new), "api_requests": used, "per_city": per_city, "reasons": why})
    save("data/run_log.json", log); print(json.dumps(log[-1], indent=1))

if __name__ == "__main__":
    main()
