#!/usr/bin/env python3
"""SCOUT steps 6-9: apply research results, verify owner + phone, score, and set each lead's status.

Reads every leads/research/results/<date>_*.json not yet applied, checks the evidence with fixed rules
and writes the outcome to the master database:

  verified  -> primary list (owner verified + VERIFIED OWNER DIRECT / OWNER-OPERATED line, score >= C)
  backup    -> owner verified + VERIFIED GENERAL BUSINESS LINE, score >= C
  rejected  -> anything else (reason stored)

Rules (deliberately strict; anything doubtful is downgraded, never upgraded):
  * Owner: full name (first + last), accepted role, not a registered agent, at least one source with a
    URL and a verbatim quote that contains the owner's surname.
  * Phone: valid US number in E.164 (+1...). OWNER DIRECT needs a source quote that contains the
    number and is attributed to the owner. OWNER-OPERATED needs a verified owner plus an
    owner-operated quote, and a number published by the business (website or Google listing).
    GENERAL = the number on the Google Business Profile or quoted from the business's own page.
  * A carrier / line-type lookup (if configured) is recorded but never used to prove ownership.

Usage: python3 scripts/lead-verification/verify.py [--file path.json] [--reapply]
"""
import argparse, glob, json, os, re, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import scout_common as sc

DIRECT, OWNOP, GENERAL, UNVER = sc.PHONE_TYPES
NAME_OK = re.compile(r"^[A-Z][A-Za-z'\-\.]+(?:\s+[A-Z]\.?)?(?:\s+[A-Z][A-Za-z'\-]+)+(?:\s+(?:Jr|Sr|II|III|IV)\.?)?$")
AGENT = re.compile(r"registered agent|statutory agent|resident agent|organizer|incorporator", re.I)


def digits(s):
    return re.sub(r"\D", "", s or "")


def quote_has_number(quote, e164):
    d = digits(quote)
    return bool(e164) and e164[2:] in d


def verify_owner(cfg, r):
    name = re.sub(r"\s+", " ", (r.get("owner_full_name") or "").strip())
    role = (r.get("owner_role") or "").strip()
    if not name:
        return None, "owner not identified"
    name = re.sub(r"^(mr|mrs|ms|dr)\.?\s+", "", name, flags=re.I)
    if not NAME_OK.match(name):
        return None, f"owner name not a verifiable full name ('{name}')"
    if AGENT.search(role):
        return None, "only a registered agent / organizer was found (not proof of ownership)"
    if re.search(r"\b(vice|assistant)\b", role, re.I):
        return None, f"role '{role}' is not an owner/decision-maker role"
    roles = cfg["verification"]["owner_roles_accepted"]
    if not any(re.search(rf"\b{re.escape(x)}\b", role, re.I) for x in roles):
        return None, f"role '{role}' is not an owner/decision-maker role"
    surname = name.split()[-1] if not re.match(r"(?i)^(jr|sr|ii|iii|iv)\.?$", name.split()[-1]) else name.split()[-2]
    good = []
    for s in r.get("owner_sources") or []:
        url, q, t = (s.get("url") or "").strip(), (s.get("quote") or "").strip(), (s.get("type") or "").strip()
        if not url.startswith("http") or not q:
            continue
        if t not in cfg["verification"]["owner_source_types_accepted"]:
            continue
        if surname.lower() not in q.lower():
            continue
        if AGENT.search(q) and not re.search(r"owner|founder|president|ceo|principal|proprietor|managing member", q, re.I):
            continue
        good.append({"type": t, "url": url, "quote": q[:400]})
    if not good:
        return None, "no source quote naming the owner (with URL) was supplied"
    first = name.split()[0]
    last = " ".join(name.split()[1:])
    return {"first": first, "last": last, "role": role.title(), "sources": good}, ""


def verify_phone(cfg, r, lead, owner):
    """Return (phone_e164, phone_type, source_url, evidence)."""
    gbp = lead["phone_main_e164"]
    site_dom = lead["domain"] or ""
    best_owner, best_business = None, None
    # numbers that also appear on the Google Business Profile are checked first (two independent sources)
    for p in sorted(r.get("phones") or [], key=lambda p: sc.e164_us(p.get("number")) != gbp):
        e = sc.e164_us(p.get("number"))
        if not e or sc.is_toll_free(e):
            continue
        url, q = (p.get("source_url") or "").strip(), (p.get("quote") or "").strip()
        if not url.startswith("http") or not quote_has_number(q, e):
            continue
        if (p.get("attributed_to") or "").lower() == "owner" and owner:
            first, last = owner["first"].lower(), owner["last"].split()[-1].lower()
            if first in q.lower() or last in q.lower() or re.search(r"\bowner\b", q, re.I):
                best_owner = best_owner or (e, url, q)
                continue
        best_business = best_business or (e, url, q)
    if best_owner:
        e, url, q = best_owner
        return e, DIRECT, url, q[:400]
    ooe = r.get("owner_operated_evidence") or {}
    ooe_ok = owner and (ooe.get("url") or "").startswith("http") and (ooe.get("quote") or "").strip()
    if best_business:
        e, url, q = best_business
        if ooe_ok:
            return e, OWNOP, url, f"{q[:250]} | owner-operated: {ooe['quote'][:250]} ({ooe['url']})"
        return e, GENERAL, url, q[:400]
    if gbp:
        src = lead["gbp_url"] or "Google Business Profile"
        if ooe_ok:
            return gbp, OWNOP, src, f"Number on Google Business Profile | owner-operated: {ooe['quote'][:250]} ({ooe['url']})"
        return gbp, GENERAL, src, "Number published on the Google Business Profile"
    return "", UNVER, "", ""


def purchasing_capacity(lead, r):
    """Estimate only (observed signals listed). Max 15."""
    pts, basis = 0, []
    n = lead["reviews"] or 0
    if n >= 50: pts += 5; basis.append(f"{n} Google reviews")
    elif n >= 20: pts += 4; basis.append(f"{n} Google reviews")
    elif n >= 8: pts += 2; basis.append(f"{n} Google reviews")
    services = " ".join(r.get("services") or []).lower()
    if "commercial" in services or "commercial" in (r.get("niche_evidence") or "").lower():
        pts += 4; basis.append("offers commercial work")
    elif services:
        pts += 2; basis.append("residential services listed")
    emp = (r.get("employees_estimate") or "").strip()
    nums = [int(x) for x in re.findall(r"\d+", emp)]
    if nums and 3 <= max(nums) and min(nums) <= 30:
        pts += 4; basis.append(f"est. {emp} staff ({r.get('employees_basis') or 'no basis given'})")
    elif nums:
        basis.append(f"est. {emp} staff (outside 3-30)")
    if lead["website"]:
        pts += 1; basis.append("has own website")
    if lead["bbb_accredited"] == "Yes":
        pts += 1; basis.append("BBB accredited (pays membership)")
    return min(pts, 15), "ESTIMATE from: " + ("; ".join(basis) or "no signals")


def score(cfg, lead, r, owner, ptype):
    w = cfg["scoring"]["weights"]
    core = re.compile(cfg["niche"]["core_regex"], re.I)
    s = {}
    s["owner_verified"] = w["owner_verified"] if owner else 0
    s["direct_owner_number"] = {DIRECT: w["direct_owner_number"], OWNOP: round(w["direct_owner_number"] * 0.8),
                                GENERAL: round(w["direct_owner_number"] * 0.3)}.get(ptype, 0)
    services = " ".join(r.get("services") or [])
    if core.search(lead["business_name"] + " " + (lead["domain"] or "")):
        s["niche_relevance"] = w["niche_relevance"]
    elif core.search(services + " " + (r.get("niche_evidence") or "")):
        s["niche_relevance"] = round(w["niche_relevance"] * 0.8)
    else:
        s["niche_relevance"] = 0
    s["purchasing_capacity"], basis = purchasing_capacity(lead, r)
    s["purchasing_capacity"] = round(s["purchasing_capacity"] * w["purchasing_capacity"] / 15)
    has_opp = (r.get("opportunity") or "").strip() and (r.get("opportunity_evidence") or "").strip()
    s["marketing_opportunity"] = w["marketing_opportunity"] if has_opp else 0
    import datetime as dt
    month = dt.date.fromisoformat(sc.run_date()).month
    in_season = month in cfg["niche"].get("seasonal_months", list(range(1, 13)))
    s["seasonal_demand"] = w["seasonal_demand"] if (in_season and lead["state"] in cfg["locations"]["states_priority"]) \
        else round(w["seasonal_demand"] / 2)
    total = sum(s.values())
    t = cfg["scoring"]["tiers"]
    tier = "A" if total >= t["A"] else "B" if total >= t["B"] else "C" if total >= t["C"] else "Rejected"
    return total, tier, s, basis


def apply_one(cfg, con, r, date):
    lead = con.execute("SELECT * FROM leads WHERE place_id=?", (r.get("place_id"),)).fetchone()
    if not lead:
        return "unknown place_id"
    lead = dict(lead)
    if lead["status"] in ("verified", "backup") and lead["delivered_date"]:
        return "already delivered"
    upd = {"researched_date": date, "research_json": json.dumps(r)[:20000]}
    for k_src, k_db in [("email", "email"), ("facebook", "facebook"), ("instagram", "instagram"), ("linkedin", "linkedin"),
                        ("website_quality", "website_quality"), ("opportunity", "opportunity"),
                        ("opportunity_evidence", "opportunity_evidence"), ("opening", "opening")]:
        v = (r.get(k_src) or "").strip() if isinstance(r.get(k_src), str) else r.get(k_src)
        if v:
            upd[k_db] = v
    if r.get("website_notes"):
        upd["website_quality"] = f"{r.get('website_quality') or ''}: {r['website_notes']}".strip(": ")
    if r.get("zip") and not lead["zip"]:
        upd["zip"] = str(r["zip"])[:5]
    if r.get("services"):
        upd["services"] = "; ".join(r["services"])
    if r.get("employees_estimate"):
        upd["est_size"] = r["employees_estimate"]
        upd["est_size_basis"] = r.get("employees_basis") or ""
    reject, hard = "", False
    if r.get("active") is False:
        reject = "inactive / closed"
    elif r.get("in_niche") is False:
        reject = "outside target niche"
    elif r.get("franchise_or_national"):
        reject = "franchise / national company"
    hard = bool(reject)
    owner, why = verify_owner(cfg, r)
    if owner:
        upd.update({"owner_first": owner["first"], "owner_last": owner["last"], "owner_role": owner["role"],
                    "owner_source_url": owner["sources"][0]["url"], "owner_source_type": owner["sources"][0]["type"],
                    "owner_evidence": owner["sources"][0]["quote"], "owner_sources_json": json.dumps(owner["sources"])})
    elif not reject:
        reject = why
    e, ptype, purl, pev = verify_phone(cfg, r, lead, owner)
    upd.update({"phone_type": ptype, "phone_source_url": purl, "phone_evidence": pev})
    if ptype in (DIRECT, OWNOP):
        upd["phone_owner_e164"] = e
    if ptype == UNVER:
        reject, hard = reject or "no verifiable business phone number", True
    total, tier, parts, basis = score(cfg, lead, r, owner, ptype)
    upd.update({"score": total, "tier": tier, "score_json": json.dumps(parts), "purchasing_capacity_basis": basis})
    if not reject and tier == "Rejected":
        reject = f"score {total} below {cfg['scoring']['reject_below']}"
    if not reject and not (upd.get("opening") or "").strip():
        reject = "no personalised opening (no observed fact)"
    if reject and not hard and cfg.get("call_list", {}).get("fill_to_target_with_unverified_owner"):
        # real, published business number but no verified owner: allowed only as call-list filler,
        # with the Owner Name left blank (never guessed)
        upd.update({"status": "number_only", "reject_reason": reject, "verified_date": date})
    elif reject:
        upd.update({"status": "rejected", "reject_reason": reject})
    else:
        upd.update({"status": "verified" if ptype in cfg["verification"]["primary_phone_types"] else "backup",
                    "verified_date": date, "reject_reason": ""})
    sets = ", ".join(f"{k}=?" for k in upd)
    con.execute(f"UPDATE leads SET {sets} WHERE place_id=?", list(upd.values()) + [lead["place_id"]])
    return upd["status"] + ("" if not reject else f": {reject}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", default="")
    ap.add_argument("--reapply", action="store_true", help="re-apply results files already applied")
    a = ap.parse_args()
    cfg, con, date = sc.load_config(), sc.db(), sc.run_date()
    rdir = os.path.join(sc.ROOT, "leads", "research", "results")
    done_path = os.path.join(rdir, "_applied.json")
    applied = json.load(open(done_path)) if os.path.exists(done_path) else []
    files = [a.file] if a.file else sorted(glob.glob(os.path.join(rdir, "*.json")))
    tally = {}
    for fp in files:
        base = os.path.basename(fp)
        if base.startswith("_") or (base in applied and not a.reapply):
            continue
        try:
            data = json.load(open(fp))
        except json.JSONDecodeError as ex:
            print(f"[verify] skipped {base}: bad JSON ({ex})", file=sys.stderr); continue
        for r in data:
            out = apply_one(cfg, con, r, date)
            key = out.split(":")[0] if not out.startswith("rejected") else out
            tally[key] = tally.get(key, 0) + 1
        if base not in applied:
            applied.append(base)
    con.commit()
    os.makedirs(rdir, exist_ok=True)
    json.dump(applied, open(done_path, "w"), indent=1)
    sc.log_run(con, date, "verify", tally)
    print(json.dumps(tally, indent=1, sort_keys=True))


if __name__ == "__main__":
    main()
