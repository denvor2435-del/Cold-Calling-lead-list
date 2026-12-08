#!/usr/bin/env python3
"""Re-run the BBB public-search match (phone first, then name) for candidates without a BBB profile URL.
Usage: python3 scripts/lead-research/bbb_enrich.py [--status candidate,queued]"""
import argparse, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import scout_common as sc
from discover import bbb_lookup

ap = argparse.ArgumentParser(); ap.add_argument("--status", default="candidate,queued"); a = ap.parse_args()
con = sc.db(); st = a.status.split(",")
rows = con.execute(f"SELECT id, business_name, city, state, phone_main_e164 FROM leads WHERE (bbb_url IS NULL OR bbb_url='') "
                   f"AND status IN ({','.join('?'*len(st))})", st).fetchall()
hit = 0
for r in rows:
    b = bbb_lookup(r["business_name"], r["city"], r["state"], r["phone_main_e164"])
    b.pop("bbb_out_of_business", None)
    if b.get("bbb_url"):
        hit += 1
    con.execute("UPDATE leads SET bbb_rating=?, bbb_accredited=?, bbb_url=? WHERE id=?",
                (b["bbb_rating"], b["bbb_accredited"], b["bbb_url"], r["id"]))
con.commit(); print(f"BBB matched {hit} of {len(rows)}")
