#!/usr/bin/env python3
"""Turn BBB profile extractions (read by SCOUT's web-fetch helpers) into research result records.

Input: a JSON array as produced by workflows/daily-lead-generation/bbb-reader-prompt.md
Output: leads/research/results/<date>_bbb_<name>.json in research-schema.json format, which verify.py then checks.

Everything is taken verbatim from the BBB profile or the Google Business Profile already in the database.
  * Owner  = a Business Management / Principal Contact entry whose title is an owner role.
  * Phones = BBB-listed numbers (attributed to the business).
  * Owner-operated evidence = the owner is also BBB's listed Customer Contact for the business
    (BBB lists who customers deal with), so the published business line reaches the owner.
  * Opportunity / opening = only from observed facts (no website on the Google profile, low review count,
    years in business). Nothing is invented.
Usage: python3 scripts/lead-research/bbb_to_research.py extracted.json [--name b01]
"""
import argparse, json, os, re, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import scout_common as sc

OWNER_TITLE = re.compile(r"\b(owner|co-owner|founder|co-founder|president|ceo|principal|proprietor|managing member|member|partner|operator)\b", re.I)
ENTRY = re.compile(r"^(?:(?:Mr|Mrs|Ms|Miss|Dr)\.?\s+)?(?P<name>[^,]+?)\s*,\s*(?P<title>.+)$")


def parse_entry(s):
    m = ENTRY.match((s or "").strip())
    if not m:
        return None
    name = re.sub(r"\([^)]*\)|\"[^\"]*\"|\u201c[^\u201d]*\u201d", " ", m.group("name"))  # drop nicknames
    name = re.sub(r"\s+", " ", name).strip()
    if re.search(r"\b(customer|support|service|business|office|team|manager|department|staff|owner)\b", name, re.I):
        return None  # a role/department, not a person
    return name, m.group("title").strip()


def first_name(n):
    return n.split()[0]


def build(lead, b, cfg):
    rec = {"place_id": lead["place_id"], "business_name": lead["business_name"], "owner_sources": [], "phones": [],
           "owner_operated_evidence": None, "services": [], "notes": "source: BBB profile + Google Business Profile"}
    if not b.get("loaded"):
        rec["notes"] = "BBB profile not loaded"
        return rec
    oob = b.get("out_of_business")
    if isinstance(oob, str):  # readers sometimes write "not marked" / "no" instead of false
        oob = bool(re.search(r"out of business|closed|inactive", oob, re.I)) and not re.search(r"\bnot\b|\bno\b", oob, re.I)
    rec["active"] = not bool(oob)
    for f in ("business_management", "principal_contacts", "customer_contacts"):
        if isinstance(b.get(f), str):  # "A, Owner; B, Secretary" -> list
            b[f] = [x.strip() for x in b[f].split(";") if x.strip()]
    core = re.compile(cfg["niche"]["core_regex"], re.I)
    blob = " ".join(b.get("categories") or []) + " " + (b.get("description_quote") or "") + " " + (b.get("bbb_business_name") or "")
    # True only with evidence; BBB categories often omit snow work, so absence is not proof of off-niche
    if core.search(blob) or core.search(lead["business_name"]):
        rec["in_niche"] = True
    rec["niche_evidence"] = ("BBB: " + (b.get("description_quote") or ", ".join(b.get("categories") or [])))[:300]
    rec["services"] = [c for c in (b.get("categories") or [])][:6]
    if "commercial" in blob.lower():
        rec["services"].append("Commercial (per BBB)")
    owner = None
    for field in ("business_management", "principal_contacts"):
        for e in b.get(field) or []:
            p = parse_entry(e)
            if p and OWNER_TITLE.search(p[1]) and not re.search(r"registered agent|organizer|vice|assistant", p[1], re.I):
                owner = owner or (p[0], p[1], e)
    if owner:
        rec["owner_full_name"], rec["owner_role"] = owner[0], owner[1]
        rec["owner_sources"].append({"type": "bbb_profile", "url": b["bbb_url"], "quote": owner[2]})
        # owner-operated only when the owner is the ONLY person BBB lists for customers to deal with
        ccs = [e for e in b.get("customer_contacts") or [] if e.strip()]
        others = [e for e in ccs if owner[0].lower() not in e.lower()]
        if ccs and not others:
            rec["owner_operated_evidence"] = {"url": b["bbb_url"], "quote": f"Customer Contacts: {ccs[0]} (sole customer contact)"}
    for ph in b.get("phones") or []:
        lab = (ph.get("label") or "").lower()
        if "fax" in lab:
            continue
        num = ph.get("number") or ""
        rec["phones"].append({"number": num, "attributed_to": "business", "source_url": b["bbb_url"],
                              "quote": f"{ph.get('label') or 'Phone'}: {num}"})
    emp = str(b.get("employees") or "").strip()
    if emp:
        rec["employees_estimate"], rec["employees_basis"] = emp, "BBB profile: number of employees"
    socials = b.get("social") or []
    rec["facebook"] = next((s for s in socials if "facebook.com" in s), "")
    rec["instagram"] = next((s for s in socials if "instagram.com" in s), "")
    rec["linkedin"] = next((s for s in socials if "linkedin.com/company" in s), "")
    # observed-fact opportunity (Google profile data in the DB)
    n = lead["reviews"] or 0
    city = lead["city"] or lead["search_city"].split(",")[0]
    if not lead["website"]:
        rec["website_quality"] = "None"
        rec["opportunity"] = "No website"
        rec["opportunity_evidence"] = "Google Business Profile lists no website"
    elif n < 25:
        rec["opportunity"] = "Limited online reviews"
        rec["opportunity_evidence"] = f"{n} Google reviews (Google Business Profile, {sc.run_date()})"
    if owner:
        fn = first_name(owner[0])
        started = str(b.get("business_started") or "")
        yr = re.search(r"(19|20)\d\d", started)
        if rec.get("opportunity") == "No website":
            rec["opening"] = (f"Hey {fn}, I came across {lead['business_name']} while looking at snow removal companies in {city}, "
                              f"and noticed there's no website on your Google listing.")
        elif rec.get("opportunity") == "Limited online reviews":
            rec["opening"] = (f"Hey {fn}, I came across {lead['business_name']} in {city} and saw you've got a {lead['rating']}-star "
                              f"rating on Google, but only {n} reviews so far.")
        elif yr:
            rec["opening"] = (f"Hey {fn}, I came across {lead['business_name']} while looking at snow removal companies in {city} "
                              f"and saw you've been going since {yr.group(0)}.")
        else:
            rec["opening"] = f"Hey {fn}, I came across {lead['business_name']} while looking at snow removal companies in {city}."
    return rec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("path")
    ap.add_argument("--name", default="")
    a = ap.parse_args()
    cfg, con, date = sc.load_config(), sc.db(), sc.run_date()
    data = json.load(open(a.path))
    out = []
    for b in data:
        lead = con.execute("SELECT * FROM leads WHERE place_id=?", (b.get("place_id"),)).fetchone()
        if lead:
            out.append(build(dict(lead), b, cfg))
    name = a.name or os.path.splitext(os.path.basename(a.path))[0]
    rdir = os.path.join(sc.ROOT, "leads", "research", "results")
    os.makedirs(rdir, exist_ok=True)
    p = os.path.join(rdir, f"{date}_bbb_{name}.json")
    json.dump(out, open(p, "w"), indent=1)
    raw = os.path.join(sc.ROOT, "leads", "research", "bbb", f"{date}_{name}.json")
    os.makedirs(os.path.dirname(raw), exist_ok=True)
    json.dump(data, open(raw, "w"), indent=1)
    print(json.dumps({"written": p, "records": len(out), "owners_found": sum(1 for r in out if r.get("owner_full_name"))}))


if __name__ == "__main__":
    main()
