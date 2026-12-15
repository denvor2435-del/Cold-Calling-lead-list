"""Find US businesses in one niche that have NO website on their Google Business Profile.
Usage: python3 scripts/lead-research/no_website.py "car detailing" [--max-requests 33]
Writes leads/no-website/<NICHE>_<date>.csv. Counts toward the daily Places cap (logged in runs)."""
import argparse, csv, glob, json, os, re, sys, urllib.request
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import scout_common as sc

CITIES = ["Houston, TX", "Dallas, TX", "San Antonio, TX", "Austin, TX", "Fort Worth, TX", "Phoenix, AZ", "Las Vegas, NV",
          "Atlanta, GA", "Charlotte, NC", "Raleigh, NC", "Nashville, TN", "Memphis, TN", "Jacksonville, FL", "Tampa, FL",
          "Orlando, FL", "Miami, FL", "Columbus, OH", "Indianapolis, IN", "Chicago, IL", "Detroit, MI", "Kansas City, MO",
          "St. Louis, MO", "Oklahoma City, OK", "Denver, CO", "Los Angeles, CA", "San Diego, CA", "Sacramento, CA",
          "Philadelphia, PA", "Baltimore, MD", "Birmingham, AL", "New Orleans, LA", "Louisville, KY", "Albuquerque, NM"]
WEAK = re.compile(r"wixsite\.com|weebly\.com|godaddysites\.com|business\.site|square\.site|squarespace\.com|"
                  r"webs\.com|yolasite\.com|site123\.me|jimdosite\.com|homeadvisor\.com|angi\.com|thumbtack\.com|"
                  r"nextdoor\.com|mapquest\.com|yellowpages\.com|bbb\.org|/pages?/", re.I)
FRANCHISE = re.compile(r"davey|bartlett|savatree|monster tree|aspen tree|asplundh|wright tree|arborwell|"
                       r"ruppert|brightview|got junk|college hunks|junk king|neighborly", re.I)
SOCIAL = re.compile(r"facebook\.com|instagram\.com|yelp\.com|tiktok\.com|linktr\.ee|business\.site|g\.page", re.I)
FIELDS = ",".join("places." + f for f in ["id", "displayName", "formattedAddress", "nationalPhoneNumber", "websiteUri",
                                         "rating", "userRatingCount", "businessStatus", "googleMapsUri"])

def search(q):
    req = urllib.request.Request("https://places.googleapis.com/v1/places:searchText",
                                 data=json.dumps({"textQuery": q, "regionCode": "US", "pageSize": 20}).encode(),
                                 method="POST", headers={"Content-Type": "application/json", "X-Goog-FieldMask": FIELDS,
                                                         "X-Goog-Api-Key": os.environ.get("GOOGLE_PLACES_API_KEY", "proxy")})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r).get("places", [])

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("niche"); ap.add_argument("--max-requests", type=int, default=33)
    ap.add_argument("--min-reviews", type=int, default=5)
    ap.add_argument("--approved-extra", type=int, default=0, help="extra requests the owner approved today over the cap")
    ap.add_argument("--keep-websites", action="store_true", help="also keep businesses with a website (no-website first)")
    ap.add_argument("--cities-file", help="one 'City, ST' per line (default: big US metros)"); a = ap.parse_args()
    cities = [l.strip() for l in open(a.cities_file) if l.strip() and not l.startswith("#")] if a.cities_file else CITIES
    cfg, con, date = sc.load_config(), sc.db(), sc.run_date()
    cap = cfg["budget"]["places_api_max_requests_per_day"]
    used_today = sum(json.loads(m).get("places_api_requests", 0) for (m,) in
                     con.execute("SELECT metrics_json FROM runs WHERE date=?", (date,)))
    n = min(a.max_requests, cap + a.approved_extra - used_today)
    if n <= 0:
        sys.exit(f"Places cap reached for {date} ({used_today}/{cap})")
    seen = {r[0] for r in con.execute("SELECT phone_main_e164 FROM leads WHERE phone_main_e164 IS NOT NULL")}
    for f in glob.glob(os.path.join(sc.ROOT, "leads", "**", "*.csv"), recursive=True):
        for row in csv.DictReader(open(f, newline="", encoding="utf-8", errors="ignore")):
            p = sc.e164_us(row.get("Phone") or row.get("phone") or "")
            if p: seen.add(p)
    out, used, stats, raw = [], 0, {}, []
    for city in cities[:n]:
        used += 1
        res = search(f"{a.niche} in {city}")
        raw.append({"city": city, "places": res})
        for p in res:
            web = p.get("websiteUri") or ""
            phone = sc.e164_us(p.get("nationalPhoneNumber") or "")
            addr = p.get("formattedAddress") or ""
            why = ("closed" if p.get("businessStatus", "OPERATIONAL") != "OPERATIONAL" else
                   "franchise" if FRANCHISE.search(p["displayName"]["text"]) else
                   "has website" if web and not SOCIAL.search(web) and not a.keep_websites else "no phone" if not phone else
                   "toll-free" if sc.is_toll_free(phone) else "not US" if not sc.parse_us_address(addr)[1] else
                   f"under {a.min_reviews} reviews" if (p.get("userRatingCount") or 0) < a.min_reviews else
                   "duplicate" if phone in seen else "")
            stats[why or "kept"] = stats.get(why or "kept", 0) + 1
            if why: continue
            seen.add(phone)
            pc, ps, _ = sc.parse_us_address(addr)
            out.append({"Business Name": p["displayName"]["text"], "Phone": phone,
                        "City": pc or city.split(",")[0], "State": ps or city.split(", ")[1],
                        "Google Rating": p.get("rating", ""), "Google Reviews": p.get("userRatingCount", 0),
                        "Web Presence": ("None" if not web else "Social/directory page only: " + web if SOCIAL.search(web)
                                         else "Free builder / directory site: " + web if WEAK.search(web) else "Website: " + web),
                        "Google Maps": p.get("googleMapsUri", "")})
    rank = lambda r: 0 if r["Web Presence"] == "None" else 1 if r["Web Presence"].startswith("Social") else \
        2 if r["Web Presence"].startswith("Free") else 3
    out.sort(key=lambda r: (rank(r), -r["Google Reviews"]))
    path = os.path.join(sc.ROOT, "leads", "no-website", f"{re.sub(r'[^A-Za-z]+', '_', a.niche).upper()}_{date}.csv")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0].keys()) if out else ["Business Name"]); w.writeheader(); w.writerows(out)
    json.dump(raw, open(path.replace(".csv", "_RAW.json"), "w"))
    sc.log_run(con, date, "no_website", {"niche": a.niche, "places_api_requests": used, "kept": len(out), "filtered": stats})
    con.commit()
    print(json.dumps({"file": path, "rows": len(out), "requests": used, "filtered": stats}, indent=1))

if __name__ == "__main__":
    main()
