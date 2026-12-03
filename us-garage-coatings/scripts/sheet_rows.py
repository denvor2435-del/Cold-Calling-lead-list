#!/usr/bin/env python3
"""Print the rows to add to the Google Sheet for one day (default today):
  {"leads": [[A..O], ...], "cities_done": [[City, State, Status, Date, Leads added], ...]}
Leads rows are in city order; phone has a leading ' so Sheets keeps it as text."""
import datetime as dt, json, os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
day = sys.argv[1] if len(sys.argv) > 1 else dt.date.today().isoformat()
leads = json.load(open(os.path.join(ROOT, f"data/new_leads_{day}.json")))
order = [c.strip() for c in open(os.path.join(ROOT, "data/cities.txt")) if c.strip() and not c.startswith("#")]
leads.sort(key=lambda r: (order.index(r["_search_city"]) if r.get("_search_city") in order else 999, r["City"], r["Business Name"]))
rows = [[r["Date Added"], r["Business Name"], r["Owner Name"], "'" + r["Phone"], r["Website"], r["City"], r["State"],
         r["Google Rating"], r["# Reviews"], r["Garage Cabinets/Storage?"], r["Franchise?"], r["Source URL"], "", "", r["Notes"]]
        for r in leads]
done = json.load(open(os.path.join(ROOT, "data/cities_done.json")))
cities = [[c.split(", ")[0], c.split(", ")[1], "Complete", done[c]["date"], done[c]["leads"]] for c in order if c in done and done[c]["date"] == day]
print(json.dumps({"leads": rows, "cities_done": cities}, ensure_ascii=True))
