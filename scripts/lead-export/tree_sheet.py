"""Merge BBB owner names into the tree-service pick and write the call sheet CSV (owner name only when BBB lists a
person with an owner-type title; never guessed)."""
import csv, glob, json, os, re, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "lead-research"))
from bbb_to_research import parse_entry, OWNER_TITLE
D = "leads/no-website"
pick = json.load(open(f"{D}/TREE_SERVICE_2026-12-15_PICK.json"))
res = {}
for f in glob.glob(f"{D}/work/tree_*_out.json"):
    for r in json.load(open(f)):
        res[r["i"]] = r
rows, closed = [], 0
for i, x in enumerate(pick):
    r = res.get(i, {})
    if r.get("out_of_business") is True:
        closed += 1; continue
    owner = ""
    for e in r.get("contacts") or []:
        p = parse_entry(e)
        if p and OWNER_TITLE.search(p[1]) and not re.search(r"registered agent|organizer|vice|assistant", p[1], re.I) \
                and len(p[0].split()) >= 2:
            owner = p[0]; break
    web = x["Web Presence"]
    rows.append({"Owner Name": owner, "Phone": x["Phone"], "Business Name": x["Business Name"], "City": x["City"],
                 "State": x["State"], "Google Reviews": x["Google Reviews"],
                 "Website": "NO WEBSITE" if web == "None" else "Facebook/directory only" if web.startswith("Social")
                 else "Free-builder site" if web.startswith("Free") else web.replace("Website: ", ""),
                 "Owner Source": r.get("bbb_url", "") if owner else ""})
out = f"{D}/TREE_SERVICE_CALL_LIST_2026-12-15.csv"
with open(out, "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
print(json.dumps({"rows": len(rows), "owners": sum(1 for r in rows if r["Owner Name"]), "closed_removed": closed,
                  "no_or_weak_site": sum(1 for r in rows if not r["Website"].startswith("http")), "file": out}))
