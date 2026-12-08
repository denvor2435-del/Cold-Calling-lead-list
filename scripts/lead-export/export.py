#!/usr/bin/env python3
"""SCOUT step 10: export today's deliverables from the master database.

Takes every verified (primary) and backup lead that has never been delivered, sorts by score
(highest first), caps the primary list at the daily target, and writes:

  leads/daily/DNVRLEADS_<date>.csv            call list: Owner Name, Phone, Business Name (nothing else)
  leads/daily/DNVRLEADS_<date>_MASTER.xlsx    full research + sales intelligence (Primary / Backup / Rejected)
  leads/daily/DNVRLEADS_<date>_GHL.csv        GoHighLevel import
  leads/backup/DNVRLEADS_<date>_BACKUP.csv    verified owners reachable only on a general business line
  leads/rejected/DNVRLEADS_<date>_REJECTED.csv  what was researched and why it was dropped (internal)
  leads/reports/DNVRLEADS_<date>_REPORT.md    research + verification report
  leads/reports/DNVRLEADS_<date>_SUMMARY.json numbers for the email

Then marks exported leads as delivered so they can never be sent again.
Usage: python3 scripts/lead-export/export.py [--no-mark] (--no-mark = dry run, nothing marked delivered)
"""
import argparse, csv, json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import scout_common as sc

MASTER_COLS = [  # (header, db column or callable)
    ("Lead Score", "score"), ("Tier", "tier"), ("Owner First Name", "owner_first"), ("Owner Last Name", "owner_last"),
    ("Owner Role", "owner_role"), ("Business Name", "business_name"),
    ("Owner Direct Business Phone", lambda r: r["phone_owner_e164"] if r["phone_type"] and "OWNER" in r["phone_type"] else ""),
    ("Main Business Phone", "phone_main_e164"), ("Phone Contact Type", "phone_type"), ("Business Email", "email"),
    ("Website", "website"), ("City", "city"), ("State", "state"), ("ZIP", "zip"), ("Primary Services", "services"),
    ("Google Business Profile", "gbp_url"), ("Google Rating", "rating"), ("Google Reviews", "reviews"),
    ("Estimated Company Size", lambda r: f"{r['est_size']} ({r['est_size_basis']})" if r["est_size"] else ""),
    ("Facebook", "facebook"), ("Instagram", "instagram"), ("LinkedIn", "linkedin"),
    ("Website Quality", "website_quality"), ("Marketing Opportunity", "opportunity"),
    ("Opportunity Evidence (observed)", "opportunity_evidence"), ("Personalised Opening", "opening"),
    ("Purchasing Capacity (ESTIMATE)", "purchasing_capacity_basis"),
    ("Owner Verification Source", "owner_source_url"), ("Owner Evidence", "owner_evidence"),
    ("All Owner Sources", lambda r: " | ".join(s["url"] for s in json.loads(r["owner_sources_json"] or "[]"))),
    ("Phone Verification Source", "phone_source_url"), ("Phone Evidence", "phone_evidence"),
    ("Verification Date", "verified_date"), ("BBB Rating", "bbb_rating"), ("BBB Accredited", "bbb_accredited"),
    ("Score Breakdown", "score_json"), ("Place ID", "place_id"),
]
GHL_COLS = ["First Name", "Last Name", "Company Name", "Phone", "Email", "Website", "City", "State", "Postal Code",
            "Country", "Tags", "Lead Score", "Phone Type", "Personalised Opening", "Verification Source"]


def val(r, spec):
    return spec(r) if callable(spec) else (r.get(spec) if r.get(spec) is not None else "")


def call_phone(r):
    return r["phone_owner_e164"] or r["phone_main_e164"]


def write_csv(path, header, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def write_xlsx(path, sheets):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    wb = Workbook()
    wb.remove(wb.active)
    for name, header, rows in sheets:
        ws = wb.create_sheet(name)
        ws.append(header)
        for c in ws[1]:
            c.font = Font(bold=True, color="FFFFFF")
            c.fill = PatternFill("solid", fgColor="1F3864")
            c.alignment = Alignment(wrap_text=True, vertical="top")
        for row in rows:
            ws.append(row)
        ws.freeze_panes = "A2"
        if rows:
            ws.auto_filter.ref = ws.dimensions
        for i, h in enumerate(header, 1):
            width = max([len(str(h))] + [min(len(str(r[i - 1] or "")), 60) for r in rows[:200]]) + 2
            ws.column_dimensions[ws.cell(1, i).column_letter].width = min(max(width, 9), 62)
    wb.save(path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-mark", action="store_true")
    a = ap.parse_args()
    cfg, con, date = sc.load_config(), sc.db(), sc.run_date()
    sp, sd, sn = sc.suppression(cfg)
    q = lambda st: [dict(r) for r in con.execute(
        "SELECT * FROM leads WHERE status=? AND (delivered_date IS NULL OR delivered_date=?) "
        "ORDER BY score DESC, reviews DESC", (st, date))]  # same-day re-runs rebuild that day's files
    suppressed = 0
    prim, back, nums = [], [], []
    for st, out in (("verified", prim), ("backup", back), ("number_only", nums)):
        for r in q(st):
            if call_phone(r) in sp or (r["domain"] and r["domain"] in sd) or r["norm_name"] in sn:
                con.execute("UPDATE leads SET status='suppressed' WHERE id=?", (r["id"],)); suppressed += 1; continue
            out.append(r)
    # final cross-list duplicate guard (phone / domain / name+state) against everything ever delivered
    delivered = [dict(r) for r in con.execute("SELECT phone_main_e164, phone_owner_e164, domain, norm_name, state "
                                              "FROM leads WHERE delivered_date IS NOT NULL AND delivered_date<>?", (date,))]
    dp = {p for r in delivered for p in (r["phone_main_e164"], r["phone_owner_e164"]) if p}
    dd = {r["domain"] for r in delivered if r["domain"]}
    dn = {(r["norm_name"], r["state"]) for r in delivered}
    dupes = 0

    def unique(rows):
        nonlocal dupes
        out = []
        for r in rows:
            keys_p = {call_phone(r), r["phone_main_e164"]} - {"", None}
            if keys_p & dp or (r["domain"] and r["domain"] in dd) or (r["norm_name"], r["state"]) in dn:
                dupes += 1
                con.execute("UPDATE leads SET status='rejected', reject_reason='duplicate of an earlier delivered lead' WHERE id=?", (r["id"],))
                continue
            dp.update(keys_p); dn.add((r["norm_name"], r["state"]))
            if r["domain"]:
                dd.add(r["domain"])
            out.append(r)
        return out
    prim = unique(prim)[: cfg["daily_target"]]
    back = unique(back)
    fill = cfg.get("call_list", {}).get("fill_to_target_with_unverified_owner", False)
    nums = unique(nums)[: max(0, cfg["daily_target"] - len(prim) - len(back))] if fill else []
    # call list: verified owner lines, then verified owners on general lines, then published numbers (owner blank)
    calls = (prim + back + nums)[: cfg["daily_target"]] if fill else prim
    owner_name = lambda r: f"{r['owner_first']} {r['owner_last']}" if r.get("owner_first") and r["status"] != "number_only" else ""
    rejected = [dict(r) for r in con.execute("SELECT * FROM leads WHERE status='rejected' AND researched_date=?", (date,))]

    D = lambda *p: os.path.join(sc.ROOT, "leads", *p)
    pre = f"DNVRLEADS_{date}"
    # 1. clean call list: exactly three columns
    write_csv(D("daily", f"{pre}.csv"), ["Owner Name", "Phone", "Business Name"],
              [[owner_name(r), call_phone(r), r["business_name"]] for r in calls])
    # 2. master workbook
    mh = [h for h, _ in MASTER_COLS]
    rej_h = ["Business Name", "Phone", "Website", "City", "State", "Reason", "Owner (if found)", "Phone Type"]
    rej_rows = [[r["business_name"], r["phone_main_e164"], r["website"], r["city"], r["state"], r["reject_reason"],
                 f"{r['owner_first'] or ''} {r['owner_last'] or ''}".strip(), r["phone_type"]] for r in rejected]
    write_xlsx(D("daily", f"{pre}_MASTER.xlsx"), [
        ("Primary (owner line)", mh, [[val(r, s) for _, s in MASTER_COLS] for r in prim]),
        ("Backup (general line)", mh, [[val(r, s) for _, s in MASTER_COLS] for r in back]),
        ("Number only (owner TBC)", mh, [[val(r, s) for _, s in MASTER_COLS] + [] for r in nums]),
        ("Rejected today", rej_h, rej_rows)])
    # 3. GoHighLevel
    tags_base = cfg["niche"]["ghl_tags"]
    ghl = []
    for r in calls:
        tags = tags_base + [f"Tier {r['tier']}", f"Added {date}"]
        if r["status"] == "number_only":
            tags = tags + ["Owner Unverified"]
        ghl.append([r["owner_first"] if r["status"] != "number_only" else "", r["owner_last"] if r["status"] != "number_only" else "", r["business_name"], call_phone(r), r["email"] or "", r["website"] or "",
                    r["city"], r["state"], r["zip"] or "", "US", ",".join(tags), r["score"], r["phone_type"],
                    r["opening"] or "", r["owner_source_url"]])
    write_csv(D("daily", f"{pre}_GHL.csv"), GHL_COLS, ghl)
    # 4. backup list (same clean three columns + phone type so callers know it's a general line)
    write_csv(D("backup", f"{pre}_BACKUP.csv"), ["Owner Name", "Phone", "Business Name"],
              [[f"{r['owner_first']} {r['owner_last']}", r["phone_main_e164"], r["business_name"]] for r in back])
    write_csv(D("rejected", f"{pre}_REJECTED.csv"), rej_h, rej_rows)

    # 5. report
    researched_today = con.execute("SELECT COUNT(*) FROM leads WHERE researched_date=?", (date,)).fetchone()[0]
    runs = {}
    for r in con.execute("SELECT stage, metrics_json FROM runs WHERE date=?", (date,)):
        runs.setdefault(r["stage"], []).append(json.loads(r["metrics_json"]))
    places_req = sum(m.get("places_requests", 0) for m in runs.get("discover", []))
    disc_reasons = {}
    for m in runs.get("discover", []):
        for k, v in m.get("filter_reasons", {}).items():
            disc_reasons[k] = disc_reasons.get(k, 0) + v
    dup_disc = sum(v for k, v in disc_reasons.items() if k.startswith("duplicate"))
    rej_reasons = {}
    for r in rejected:
        rej_reasons[r["reject_reason"]] = rej_reasons.get(r["reject_reason"], 0) + 1
    cnt = lambda rows, f: sum(1 for r in rows if f(r))
    summary = {
        "date": date, "niche": cfg["niche"]["label"], "target": cfg["daily_target"],
        "total_verified_leads": len(prim), "backup_leads": len(back),
        "call_list_rows": len(calls), "owner_name_blank_rows": max(0, len(calls) - len(prim) - len(back)),
        "number_only_held_over": max(0, len(nums) - max(0, len(calls) - len(prim) - len(back))),
        "verified_owner_direct": cnt(prim, lambda r: r["phone_type"] == sc.PHONE_TYPES[0]),
        "verified_owner_operated": cnt(prim, lambda r: r["phone_type"] == sc.PHONE_TYPES[1]),
        "general_business_numbers": len(back),
        "a_tier": cnt(prim, lambda r: r["tier"] == "A"), "b_tier": cnt(prim, lambda r: r["tier"] == "B"),
        "c_tier": cnt(prim, lambda r: r["tier"] == "C"),
        "states_covered": sorted({r["state"] for r in prim + back + nums}),
        "candidates_researched": researched_today,
        "duplicates_removed": dup_disc + dupes, "suppressed": suppressed,
        "rejected": len(rejected), "rejection_reasons": dict(sorted(rej_reasons.items(), key=lambda x: -x[1])),
        "discovery_filtered": disc_reasons,
        "places_api_requests": places_req,
        "research_cost_usd": round(places_req * cfg["budget"]["places_api_cost_per_request_usd"], 2),
        "research_cost_note": "Google Places list price; the first 1,000 Enterprise+Atmosphere requests a month are free. "
                              "Web research by SCOUT uses the Claude plan (no per-lead charge). No paid data providers used.",
        "verification_rate_pct": round(100 * (len(prim) + len(back)) / researched_today, 1) if researched_today else 0,
        "primary_rate_pct": round(100 * len(prim) / researched_today, 1) if researched_today else 0,
        "shortfall": max(0, cfg["daily_target"] - len(prim)),
        "files": {"call_list": f"leads/daily/{pre}.csv", "master": f"leads/daily/{pre}_MASTER.xlsx",
                  "ghl": f"leads/daily/{pre}_GHL.csv", "backup": f"leads/backup/{pre}_BACKUP.csv",
                  "rejected": f"leads/rejected/{pre}_REJECTED.csv", "report": f"leads/reports/{pre}_REPORT.md"},
    }
    with open(D("reports", f"{pre}_SUMMARY.json"), "w") as f:
        json.dump(summary, f, indent=1)
    L = [f"# DNVRLEADS | Daily research & verification report | {date}", "",
         f"Niche: **{summary['niche']}**. Target {summary['target']} verified owner leads.", "",
         "| Metric | Count |", "|---|---|",
         f"| **Call list rows (numbers to dial)** | **{summary['call_list_rows']}** |",
         f"| of which Owner Name filled (verified owner) | {summary['call_list_rows'] - summary['owner_name_blank_rows']} |",
         f"| of which Owner Name blank (real Google-listed number, owner not yet verified) | {summary['owner_name_blank_rows']} |",
         f"| Primary leads (verified owner + owner line) | {summary['total_verified_leads']} |",
         f"| of which VERIFIED OWNER DIRECT BUSINESS LINE | {summary['verified_owner_direct']} |",
         f"| of which VERIFIED OWNER-OPERATED BUSINESS LINE | {summary['verified_owner_operated']} |",
         f"| Backup leads (verified owner, general business line) | {summary['backup_leads']} |",
         f"| A tier / B tier / C tier | {summary['a_tier']} / {summary['b_tier']} / {summary['c_tier']} |",
         f"| Candidates researched today | {researched_today} |",
         f"| Rejected after research | {summary['rejected']} |",
         f"| Duplicates removed | {summary['duplicates_removed']} |",
         f"| Suppressed (opt-outs) | {suppressed} |",
         f"| Google Places requests | {places_req} (≈ ${summary['research_cost_usd']} list price) |",
         f"| Verification rate (primary + backup / researched) | {summary['verification_rate_pct']}% |",
         "", f"States covered: {', '.join(summary['states_covered']) or 'none'}", ""]
    if summary["owner_name_blank_rows"]:
        L += [f"**Call list filled to {summary['call_list_rows']} numbers.** Verified owners come first. The last "
              f"{summary['owner_name_blank_rows']} rows are real numbers each business publishes on its Google Business Profile, "
              "but no source confirmed the owner, so Owner Name is left blank (ask for the owner on the call). "
              "No names or numbers were guessed.", ""]
    elif summary["shortfall"]:
        L += [f"**Shortfall: {summary['shortfall']} below target.** Only leads that passed every check were delivered; "
              "nothing was padded with unverified owners or numbers. Main reasons below.", ""]
    L += ["## Why researched leads were rejected", ""] + [f"- {k}: {v}" for k, v in summary["rejection_reasons"].items()]
    L += ["", "## Filtered at discovery (before research)", ""] + [f"- {k}: {v}" for k, v in sorted(disc_reasons.items(), key=lambda x: -x[1])]
    L += ["", "## Notes", "",
          "- Purchasing capacity is an estimate from observed signals (reviews, commercial services, staff size, BBB membership); "
          "it is labelled ESTIMATE in the master workbook.",
          "- Owner and phone evidence (source URLs + quotes) are in the master workbook and leads/master/dnvrleads.db, not the call list.",
          "- Before dialling: scrub against the National DNC Registry and state lists, call 8am-9pm prospect local time, "
          "and add any opt-out to leads/master/suppression.csv."]
    with open(D("reports", f"{pre}_REPORT.md"), "w") as f:
        f.write("\n".join(L) + "\n")

    if not a.no_mark:
        con.executemany("UPDATE leads SET delivered_date=?, delivered_list=? WHERE id=?",
                        [(date, "primary", r["id"]) for r in prim] + [(date, "backup", r["id"]) for r in back]
                        + [(date, "number_only", r["id"]) for r in nums])
    con.commit()
    sc.log_run(con, date, "export", {k: summary[k] for k in ("total_verified_leads", "backup_leads", "rejected", "duplicates_removed")})
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
