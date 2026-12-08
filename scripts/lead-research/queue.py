#!/usr/bin/env python3
"""SCOUT step 4-6 (hand-off): write research batches for the SCOUT web researchers.

Takes the best not-yet-researched candidates (most reviews first, niche keyword in the name first,
rotating across states) and writes leads/research/queue/<date>_bNN.json, each holding --size
businesses. Researchers (the SCOUT agent and its web-fetch helpers) answer each batch with
leads/research/results/<date>_bNN.json in the format of workflows/daily-lead-generation/research-schema.json.

Usage: python3 scripts/lead-research/queue.py --limit 60 --size 5
"""
import argparse, json, os, re, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import scout_common as sc


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=60)
    ap.add_argument("--size", type=int, default=5)
    a = ap.parse_args()
    cfg, con, date = sc.load_config(), sc.db(), sc.run_date()
    core = re.compile(cfg["niche"]["core_regex"], re.I)
    rows = [dict(r) for r in con.execute(
        "SELECT * FROM leads WHERE status='candidate' AND niche_key=?", (cfg["niche"]["key"],))]
    rows.sort(key=lambda r: (not core.search(r["business_name"] + " " + (r["domain"] or "")), not r["website"],
                             -(r["reviews"] or 0)))
    # interleave states so one market never dominates a day
    by_state = {}
    for r in rows:
        by_state.setdefault(r["state"], []).append(r)
    picked = []
    while len(picked) < a.limit and any(by_state.values()):
        for s in list(by_state):
            if by_state[s] and len(picked) < a.limit:
                picked.append(by_state[s].pop(0))
    qdir = os.path.join(sc.ROOT, "leads", "research", "queue")
    os.makedirs(qdir, exist_ok=True)
    existing = [f for f in os.listdir(qdir) if f.startswith(date)]
    n0 = len(existing)
    files = []
    for i in range(0, len(picked), a.size):
        chunk = picked[i:i + a.size]
        batch = [{"place_id": r["place_id"], "business_name": r["business_name"], "phone_on_google": r["phone_main_e164"],
                  "website": r["website"], "address": r["address"], "google_maps_url": r["gbp_url"],
                  "google_rating": r["rating"], "google_reviews": r["reviews"], "bbb_url": r["bbb_url"] or "",
                  "owner_hint_from_reviews": r["review_owner_hint"] or "",
                  "review_snippets": json.loads(r["notes"] or "{}").get("review_snippets", [])} for r in chunk]
        name = f"{date}_b{n0 + i // a.size + 1:02d}.json"
        with open(os.path.join(qdir, name), "w") as f:
            json.dump(batch, f, indent=1)
        files.append(name)
        con.executemany("UPDATE leads SET status='queued' WHERE place_id=?", [(r["place_id"],) for r in chunk])
    con.commit()
    sc.log_run(con, date, "queue", {"queued": len(picked), "batches": files})
    print(json.dumps({"queued": len(picked), "batches": files, "candidates_left": len(rows) - len(picked)}, indent=1))


if __name__ == "__main__":
    main()
