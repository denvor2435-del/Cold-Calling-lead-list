#!/usr/bin/env python3
"""Split today's queued businesses into research work for SCOUT's helpers.

Writes leads/research/work/<date>/bbb_NN.json   (up to 6 {place_id, bbb_url} each -> bbb-reader-prompt.md)
       leads/research/work/<date>/web_NN.json   (up to 5 businesses without a BBB profile -> researcher-prompt.md)
Only businesses with status 'queued' and no results file yet are included.
Usage: python3 scripts/lead-research/split_batches.py
"""
import json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import scout_common as sc

con, date = sc.db(), sc.run_date()
rows = [dict(r) for r in con.execute("SELECT * FROM leads WHERE status='queued'")]
wdir = os.path.join(sc.ROOT, "leads", "research", "work", date)
os.makedirs(wdir, exist_ok=True)
start = len([f for f in os.listdir(wdir) if f.endswith(".json")]) + 1
bbb = [{"place_id": r["place_id"], "bbb_url": r["bbb_url"]} for r in rows if r["bbb_url"]]
web = [{"place_id": r["place_id"], "business_name": r["business_name"], "website": r["website"],
        "phone_on_google": r["phone_main_e164"], "address": r["address"], "google_maps_url": r["gbp_url"]}
       for r in rows if not r["bbb_url"]]
files = []
BBB_SIZE = int(os.environ.get("BBB_BATCH", 6))
for kind, items, size in (("bbb", bbb, BBB_SIZE), ("web", web, 5)):
    for i in range(0, len(items), size):
        name = f"{kind}_{start:02d}.json"; start += 1
        json.dump(items[i:i + size], open(os.path.join(wdir, name), "w"), indent=1)
        files.append(name)
print(json.dumps({"dir": wdir, "bbb_profiles": len(bbb), "web_only": len(web), "files": files}, indent=1))
