#!/usr/bin/env python3
"""SCOUT step 2-3: pick today's locations and discover candidate businesses with the Google Places API.

Reads the niche + locations from config/lead-generation.json, rotates round-robin across states
(skipping cities already worked for this niche), searches each city with the niche's search terms,
applies the hard filters (closed, no phone, outside US, off-niche, franchise, government, duplicates,
suppression) and inserts the survivors into the master database as status='candidate'.

Usage: python3 scripts/lead-research/discover.py [--candidates N] [--max-requests N] [--cities "A, ST;B, ST"]
Needs the Places API key as a proxy-injected secret for places.googleapis.com (header X-Goog-Api-Key),
or GOOGLE_PLACES_API_KEY in the environment.
"""
import argparse, json, os, re, sys, time, urllib.error, urllib.parse, urllib.request
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import scout_common as sc

FIELDS = ",".join("places." + f for f in [
    "id", "displayName", "formattedAddress", "nationalPhoneNumber", "internationalPhoneNumber", "websiteUri",
    "rating", "userRatingCount", "businessStatus", "googleMapsUri", "types", "primaryTypeDisplayName"]
    + (["reviews"] if os.environ.get("SCOUT_PLACES_REVIEWS") == "1" else [])) + ",nextPageToken"
# reviews (owner first-name hints) move the request to the dearer Atmosphere SKU, so they are off by default
GOV = re.compile(r"\b(city of|county|township|village of|town of|department|public works|dpw|state of|"
                 r"municipal|school district|university|college|church|parish)\b", re.I)
OWNER_PATTERNS = [
    re.compile(r"\b([A-Z][a-z]{2,15}(?:\s[A-Z][a-z]{2,15})?)\s*\(\s*(?:the\s+)?owner\s*\)"),
    re.compile(r"\b([A-Z][a-z]{2,15}(?:\s[A-Z][a-z]{2,15})?),?\s+(?:the|our)\s+owner\b"),
    re.compile(r"\bowner,?\s+([A-Z][a-z]{2,15}(?:\s[A-Z][a-z]{2,15})?)\b"),
    re.compile(r"\b([A-Z][a-z]{2,15})\s+(?:is|was)\s+the\s+owner\b"),
]
NOT_NAMES = {"The", "And", "They", "Their", "This", "That", "Great", "Very", "Business", "Company", "Snow",
             "Thank", "Thanks", "Highly", "Owner", "Owners", "His", "Her", "She", "Our", "Was", "Who", "Its",
             "Also", "Then", "Lawn", "Plowing", "Removal", "Service", "Services", "Landscaping", "Would"}

used = 0
api_key = os.environ.get("GOOGLE_PLACES_API_KEY", "")


def places_search(q, token=None, cap=0):
    global used
    if cap and used >= cap:
        raise RuntimeError("daily Places request cap reached")
    body = {"textQuery": q, "regionCode": "US", "pageSize": 20}
    if token:
        body["pageToken"] = token
    headers = {"Content-Type": "application/json", "X-Goog-FieldMask": FIELDS}
    if api_key:
        headers["X-Goog-Api-Key"] = api_key
    req = urllib.request.Request("https://places.googleapis.com/v1/places:searchText",
                                 data=json.dumps(body).encode(), method="POST", headers=headers)
    used += 1
    for a in range(3):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 503) and a < 2:
                time.sleep(3 * (a + 1)); continue
            raise RuntimeError(f"Places API {e.code}: {e.read().decode()[:300]}")
        except urllib.error.URLError as e:
            if a < 2:
                time.sleep(3); continue
            raise RuntimeError(f"Places API unreachable: {e}")


def _bbb_search(text, loc):
    q = urllib.parse.urlencode({"find_text": text, "find_loc": loc, "page": 1})
    req = urllib.request.Request("https://www.bbb.org/api/search?" + q,
                                 headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.load(r).get("results", [])
    except Exception:
        return []


def bbb_lookup(name, city, state, phone):
    """BBB public search API (no profile scraping). Matches on phone first, then on name within the state.
    Returns rating, accreditation and profile URL; the SCOUT researchers read the profile for owner names."""
    want = sc.norm_name(name)
    cands = (_bbb_search(phone[2:], f"{city}, {state}") if phone else []) + _bbb_search(name, f"{city}, {state}")
    for b in cands[:20]:
        have = sc.norm_name(re.sub(r"<[^>]+>", "", b.get("businessName", "")))
        phones = {sc.e164_us(p) for p in b.get("phone") or []}
        if b.get("state") == state and (phone in phones or (want and (want == have or want in have or have in want))):
            return {"bbb_rating": b.get("rating") or "NR", "bbb_accredited": "Yes" if b.get("bbbMember") else "No",
                    "bbb_url": "https://www.bbb.org" + (b.get("reportUrl") or ""),
                    "bbb_out_of_business": b.get("outOfBusinessStatus")}
    return {"bbb_rating": "Not found", "bbb_accredited": "", "bbb_url": ""}


def owner_hint(p):
    for rv in p.get("reviews") or []:
        text = (rv.get("text") or {}).get("text", "") or (rv.get("originalText") or {}).get("text", "")
        for pat in OWNER_PATTERNS:
            m = pat.search(text)
            if m and m.group(1).split()[0] not in NOT_NAMES:
                return f"{m.group(1)} (named as owner in a Google review: {rv.get('googleMapsUri', '')})"
    return ""


def review_snippets(p, n=3):
    out = []
    for rv in (p.get("reviews") or [])[:n]:
        t = ((rv.get("text") or {}).get("text", "") or "").replace("\n", " ")
        if t:
            out.append(t[:300])
    return out


def classify(cfg, title, web, types):
    n = cfg["niche"]
    blob = f"{title} {sc.domain_of(web)}"
    if re.search(n["exclude_regex"], title, re.I) or re.search(n["exclude_regex"], sc.domain_of(web), re.I):
        return "off-niche (excluded trade/retail/rental)"
    if GOV.search(title):
        return "government / institution"
    fr = next((f for f in n["franchises"] if f.lower().replace(" ", "") in title.lower().replace(" ", "")), "")
    if fr:
        return f"franchise / national ({fr})"
    if not re.search(n["relevant_regex"], blob + " " + types, re.I):
        return "off-niche (no niche signal)"
    return ""


def select_cities(cfg, con, explicit=None):
    if explicit:
        return [c.strip() for c in explicit.split(";") if c.strip()]
    path = os.path.join(sc.ROOT, cfg["locations"]["cities_file"])
    allc = [l.strip() for l in open(path) if l.strip() and not l.startswith("#")]
    done = {r["city"] for r in con.execute("SELECT city FROM locations_done WHERE niche_key=?", (cfg["niche"]["key"],))}
    by_state = {}
    for c in allc:
        if c in done:
            continue
        by_state.setdefault(c.rsplit(",", 1)[1].strip(), []).append(c)
    order = [s for s in cfg["locations"]["states_priority"] if s in by_state] + \
            [s for s in by_state if s not in cfg["locations"]["states_priority"]]
    # start the rotation after the state worked most recently, so markets alternate day to day
    last = con.execute("SELECT state FROM locations_done WHERE niche_key=? ORDER BY date DESC, rowid DESC LIMIT 1",
                       (cfg["niche"]["key"],)).fetchone()
    if last and last["state"] in order:
        i = order.index(last["state"]) + 1
        order = order[i:] + order[:i]
    out, rnd = [], 0
    while any(by_state.get(s) for s in order) and rnd < cfg["locations"]["max_new_cities_per_state_per_day"]:
        for s in order:
            if by_state.get(s):
                out.append(by_state[s].pop(0))
        rnd += 1
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--candidates", type=int, default=0, help="stop once this many new candidates are found")
    ap.add_argument("--max-requests", type=int, default=0)
    ap.add_argument("--cities", default="")
    ap.add_argument("--pages", type=int, default=1, help="result pages per search term (20 results each)")
    ap.add_argument("--no-bbb", action="store_true")
    a = ap.parse_args()
    cfg = sc.load_config()
    con = sc.db()
    date = sc.run_date()
    want = a.candidates or int(cfg["daily_target"] * 3)
    cap = a.max_requests or cfg["budget"]["places_api_max_requests_per_day"]
    # requests already used today count toward the cap
    for r in con.execute("SELECT metrics_json FROM runs WHERE date=? AND stage='discover'", (date,)):
        cap -= json.loads(r["metrics_json"]).get("places_requests", 0)
    if cap <= 0:
        print("Places request cap for today already used."); return

    phones, domains, names, pids = sc.db_keys(con)
    lp, ld, ln = sc.legacy_keys()
    sp, sd, sn = sc.suppression(cfg)
    phones |= lp | sp; domains |= ld | sd
    legacy_names = ln | sn
    niche = cfg["niche"]
    reasons, added, per_city, run_seen = {}, 0, {}, set()
    cities = select_cities(cfg, con, a.cities)
    print(f"[discover] {date} niche={niche['key']} target_candidates={want} request_cap={cap} cities={cities}", file=sys.stderr)
    for city in cities:
        if added >= want:
            break
        st_city = city.rsplit(",", 1)
        start, req0 = added, used
        try:
            for term in niche["search_terms"]:
                token = None
                for _ in range(a.pages):
                    d = places_search(term.format(city=city), token, cap)
                    for p in d.get("places", []):
                        pid = p["id"]
                        if pid in run_seen:
                            continue  # same business returned by another search term today
                        run_seen.add(pid)
                        if pid in pids:
                            reasons["duplicate (already in master DB)"] = reasons.get("duplicate (already in master DB)", 0) + 1
                            continue
                        title = (p.get("displayName") or {}).get("text", "")
                        web = sc.clean_url(p.get("websiteUri", ""))
                        dom = sc.domain_of(web)
                        ph = sc.e164_us(p.get("nationalPhoneNumber") or p.get("internationalPhoneNumber") or "")
                        c, s, z = sc.parse_us_address(p.get("formattedAddress", ""))
                        nn = sc.norm_name(title)
                        n_rev = p.get("userRatingCount") or 0
                        types = " ".join(p.get("types") or []) + " " + ((p.get("primaryTypeDisplayName") or {}).get("text", ""))
                        r = ("closed / not operational" if p.get("businessStatus", "OPERATIONAL") != "OPERATIONAL" else
                             "no phone" if not ph else
                             "toll-free number only" if sc.is_toll_free(ph) else
                             "outside US / no address" if not s else
                             f"under {cfg['icp']['min_google_reviews']} Google reviews (not established)" if n_rev < cfg["icp"]["min_google_reviews"] else
                             f"over {cfg['icp']['max_google_reviews']} reviews (likely too large)" if n_rev > cfg["icp"]["max_google_reviews"] else
                             classify(cfg, title, web, types) or
                             ("duplicate (phone)" if ph in phones else
                              "duplicate (website)" if dom and dom in domains else
                              "duplicate (name+state)" if (nn, s) in names or nn in legacy_names else ""))
                        if r:
                            reasons[r] = reasons.get(r, 0) + 1
                            continue
                        phones.add(ph); names.add((nn, s))
                        if dom:
                            domains.add(dom)
                        rec = {"place_id": pid, "business_name": title, "norm_name": nn, "niche_key": niche["key"],
                               "phone_main_e164": ph, "website": web, "domain": dom,
                               "address": p.get("formattedAddress", ""), "city": c, "state": s, "zip": z,
                               "gbp_url": p.get("googleMapsUri", ""), "gbp_types": types.strip(),
                               "rating": p.get("rating"), "reviews": n_rev, "status": "candidate",
                               "discovered_date": date, "search_city": city, "review_owner_hint": owner_hint(p),
                               "notes": json.dumps({"review_snippets": review_snippets(p)})}
                        if not a.no_bbb:
                            b = bbb_lookup(title, c, s, ph)
                            if b.get("bbb_out_of_business"):
                                reasons["BBB lists as out of business"] = reasons.get("BBB lists as out of business", 0) + 1
                                continue
                            b.pop("bbb_out_of_business", None)
                            rec.update(b)
                        cols = ",".join(rec)
                        con.execute(f"INSERT INTO leads ({cols}) VALUES ({','.join('?' * len(rec))})", list(rec.values()))
                        added += 1
                        reasons["kept as candidate"] = reasons.get("kept as candidate", 0) + 1
                    token = d.get("nextPageToken")
                    if not token:
                        break
                    time.sleep(2)
            con.execute("INSERT OR REPLACE INTO locations_done VALUES (?,?,?,?,?,?)",
                        (city, st_city[1].strip(), niche["key"], date, used - req0, added - start))
            per_city[city] = added - start
            con.commit()
        except RuntimeError as e:
            print("[discover] stopped:", e, file=sys.stderr)
            con.commit()
            break
    m = {"places_requests": used, "est_cost_usd": round(used * cfg["budget"]["places_api_cost_per_request_usd"], 2),
         "new_candidates": added, "per_city": per_city, "filter_reasons": reasons}
    sc.log_run(con, date, "discover", m)
    print(json.dumps(m, indent=1))


if __name__ == "__main__":
    main()
