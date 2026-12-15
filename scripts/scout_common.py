"""Shared helpers for SCOUT (DNVRLEADS lead generation): config, master database, normalisation, dedup.

The master database (leads/master/dnvrleads.db, SQLite) is the internal record: every candidate ever
seen, all research, verification evidence, scores and delivery history. Exported files only ever
contain what each deliverable needs.
"""
import csv, datetime as dt, json, os, re, sqlite3, unicodedata

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_PATH = os.path.join(ROOT, "config", "lead-generation.json")
DB_PATH = os.path.join(ROOT, "leads", "master", "dnvrleads.db")

PHONE_TYPES = ["VERIFIED OWNER DIRECT BUSINESS LINE", "VERIFIED OWNER-OPERATED BUSINESS LINE",
               "VERIFIED GENERAL BUSINESS LINE", "UNVERIFIED"]

LEAD_COLUMNS = {  # column -> sqlite type
    "place_id": "TEXT UNIQUE", "business_name": "TEXT", "norm_name": "TEXT", "niche_key": "TEXT",
    "phone_main_e164": "TEXT", "phone_owner_e164": "TEXT", "email": "TEXT", "website": "TEXT", "domain": "TEXT",
    "address": "TEXT", "city": "TEXT", "state": "TEXT", "zip": "TEXT", "services": "TEXT", "gbp_url": "TEXT",
    "gbp_types": "TEXT", "rating": "REAL", "reviews": "INTEGER", "est_size": "TEXT", "est_size_basis": "TEXT",
    "facebook": "TEXT", "instagram": "TEXT", "linkedin": "TEXT", "website_quality": "TEXT",
    "opportunity": "TEXT", "opportunity_evidence": "TEXT", "opening": "TEXT",
    "owner_first": "TEXT", "owner_last": "TEXT", "owner_role": "TEXT", "owner_source_url": "TEXT",
    "owner_source_type": "TEXT", "owner_evidence": "TEXT", "owner_sources_json": "TEXT",
    "phone_type": "TEXT", "phone_source_url": "TEXT", "phone_evidence": "TEXT",
    "verified_date": "TEXT", "score": "INTEGER", "tier": "TEXT", "score_json": "TEXT",
    "purchasing_capacity_basis": "TEXT", "status": "TEXT", "reject_reason": "TEXT",
    "discovered_date": "TEXT", "researched_date": "TEXT", "delivered_date": "TEXT", "delivered_list": "TEXT",
    "search_city": "TEXT", "review_owner_hint": "TEXT", "bbb_rating": "TEXT", "bbb_accredited": "TEXT",
    "bbb_url": "TEXT", "franchise_flag": "TEXT", "notes": "TEXT", "research_json": "TEXT",
}
# status: candidate -> queued -> researched -> verified (primary) | backup | rejected ; suppressed at any time


def load_config():
    with open(CONFIG_PATH) as f:
        return json.load(f)


def today_uk():
    try:
        from zoneinfo import ZoneInfo
        return dt.datetime.now(ZoneInfo("Europe/London")).date().isoformat()
    except Exception:
        return dt.date.today().isoformat()


def run_date():
    return os.environ.get("RUN_DATE") or today_uk()


def db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    cols = ", ".join(f"{k} {v}" for k, v in LEAD_COLUMNS.items())
    con.execute(f"CREATE TABLE IF NOT EXISTS leads (id INTEGER PRIMARY KEY AUTOINCREMENT, {cols})")
    have = {r[1] for r in con.execute("PRAGMA table_info(leads)")}
    for k, v in LEAD_COLUMNS.items():  # forward-compatible schema
        if k not in have:
            con.execute(f"ALTER TABLE leads ADD COLUMN {k} {v.replace(' UNIQUE', '')}")
    con.execute("CREATE TABLE IF NOT EXISTS locations_done (city TEXT, state TEXT, niche_key TEXT, date TEXT, "
                "requests INTEGER, candidates INTEGER, PRIMARY KEY (city, niche_key))")
    con.execute("CREATE TABLE IF NOT EXISTS runs (date TEXT, stage TEXT, at TEXT, metrics_json TEXT)")
    con.execute("CREATE INDEX IF NOT EXISTS ix_status ON leads(status)")
    con.execute("CREATE INDEX IF NOT EXISTS ix_phone ON leads(phone_main_e164)")
    con.execute("CREATE INDEX IF NOT EXISTS ix_domain ON leads(domain)")
    return con


def log_run(con, date, stage, metrics):
    con.execute("INSERT INTO runs VALUES (?,?,?,?)", (date, stage, dt.datetime.utcnow().isoformat(timespec="seconds") + "Z",
                                                      json.dumps(metrics, sort_keys=True)))
    con.commit()


# ---------- normalisation ----------
def e164_us(raw):
    """Return +1XXXXXXXXXX for a valid NANP number, else ''."""
    d = re.sub(r"\D", "", raw or "")
    if len(d) == 11 and d.startswith("1"):
        d = d[1:]
    if len(d) != 10 or d[0] in "01" or d[3] in "01":
        return ""
    if d[:3] in {"800", "833", "844", "855", "866", "877", "888", "900"}:
        return "+1" + d  # valid but toll-free; caller decides
    return "+1" + d


def is_toll_free(e164):
    return e164[2:5] in {"800", "833", "844", "855", "866", "877", "888"}


def domain_of(url):
    d = re.sub(r"^https?://", "", (url or "").strip().lower()).split("/")[0].split("?")[0]
    d = re.sub(r"^www\d?\.", "", d)
    if d.endswith(("facebook.com", "instagram.com", "google.com", "yelp.com", "linktr.ee", "business.site",
                   "nextdoor.com", "angi.com", "homeadvisor.com", "thumbtack.com")):
        return ""
    return d


def clean_url(u):
    u = (u or "").strip()
    u = re.sub(r"[?&](utm_|UTM_|gclid|fbclid)[^#]*$", "", u).rstrip("?&")
    return u


_SUFFIX = re.compile(r"\b(llc|l\.l\.c|inc|incorporated|co|corp|corporation|company|ltd|pllc|lp|llp|the|and|&)\b")


def norm_name(name):
    s = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode().lower()
    s = s.replace("'", "")
    s = _SUFFIX.sub(" ", s)
    return re.sub(r"[^a-z0-9]", "", s)


ADDR = re.compile(r",\s*([^,]+),\s*([A-Z]{2})\s+(\d{5})(?:-\d{4})?(?:,\s*(?:USA|United States))?$")


def parse_us_address(addr):
    m = ADDR.search(addr or "")
    return (m.group(1).strip(), m.group(2), m.group(3)) if m else ("", "", "")


# ---------- dedup ----------
def legacy_keys():
    """Phones / domains / names from every earlier DNVRLEADS list in this repo (all niches)."""
    phones, domains, names = set(), set(), set()
    for dirpath, _, files in os.walk(ROOT):
        if "/.git" in dirpath or "/leads/master" in dirpath:
            continue
        for fn in files:
            if fn != "all_leads.csv":
                continue
            with open(os.path.join(dirpath, fn), newline="") as f:
                for r in csv.DictReader(f):
                    for k, v in r.items():
                        if not k or not v:
                            continue
                        kl = k.lower()
                        if "phone" in kl:
                            p = e164_us(v)
                            if p:
                                phones.add(p)
                        elif "website" in kl:
                            d = domain_of(v)
                            if d:
                                domains.add(d)
                        elif kl in ("business name", "company", "business"):
                            names.add(norm_name(v))
    return phones, domains, names


def suppression(cfg=None):
    cfg = cfg or load_config()
    path = os.path.join(ROOT, cfg["compliance"]["suppression_file"])
    phones, domains, names = set(), set(), set()
    if os.path.exists(path):
        with open(path, newline="") as f:
            for r in csv.DictReader(f):
                if r.get("phone"):
                    phones.add(e164_us(r["phone"]))
                if r.get("website"):
                    domains.add(domain_of(r["website"]))
                if r.get("business_name"):
                    names.add(norm_name(r["business_name"]))
    phones.discard(""); domains.discard(""); names.discard("")
    return phones, domains, names


def db_keys(con):
    phones, domains, names, pids = set(), set(), set(), set()
    for r in con.execute("SELECT place_id, phone_main_e164, phone_owner_e164, domain, norm_name, state FROM leads"):
        pids.add(r["place_id"])
        for p in (r["phone_main_e164"], r["phone_owner_e164"]):
            if p:
                phones.add(p)
        if r["domain"]:
            domains.add(r["domain"])
        if r["norm_name"]:
            names.add((r["norm_name"], r["state"] or ""))
    return phones, domains, names, pids
