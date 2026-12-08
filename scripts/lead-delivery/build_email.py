#!/usr/bin/env python3
"""SCOUT step 11: build the daily email and the delivery manifest.

Writes leads/reports/DNVRLEADS_<date>_EMAIL.html / _EMAIL.txt and prints a JSON manifest:
subject, html/text paths, and every file to upload to Google Drive / attach, with its sha256
file reference (the form the Gmail and Google Drive connector tools accept for attachments).

The SCOUT session then: uploads the files to Drive (folder from config.delivery), sends the email with
the Gmail connector (links + attachments), and falls back to a push notification + files committed
in the repo if email is unavailable. This script never sends anything itself.

Usage: python3 scripts/lead-delivery/build_email.py [--links '{"call_list": "https://drive..."}']
"""
import argparse, hashlib, html, json, os, subprocess, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import scout_common as sc

MIME = {".csv": "text/csv", ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", ".md": "text/markdown"}
LABELS = {"call_list": "Call list (Owner Name, Phone, Business Name)", "master": "Master workbook (full research)",
          "ghl": "GoHighLevel import CSV", "backup": "Backup list (general business lines)", "report": "Research & verification report"}


def repo_link(path):
    try:
        url = subprocess.check_output(["git", "-C", sc.ROOT, "remote", "get-url", "origin"], text=True).strip()
        br = subprocess.check_output(["git", "-C", sc.ROOT, "rev-parse", "--abbrev-ref", "HEAD"], text=True).strip()
        slug = url.split("github.com")[-1].lstrip(":/").removesuffix(".git") if "github.com" in url else \
            "/".join(url.rstrip("/").removesuffix(".git").split("/")[-2:])
        return f"https://github.com/{slug}/blob/{br}/{path}"
    except Exception:
        return ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--links", default="{}", help="JSON of file key -> Drive link, once uploaded")
    a = ap.parse_args()
    cfg, date = sc.load_config(), sc.run_date()
    pre = f"DNVRLEADS_{date}"
    s = json.load(open(os.path.join(sc.ROOT, "leads", "reports", f"{pre}_SUMMARY.json")))
    drive = json.loads(a.links)
    files = []
    for key, rel in s["files"].items():
        if key == "rejected":
            continue
        p = os.path.join(sc.ROOT, rel)
        if not os.path.exists(p):
            continue
        h = hashlib.sha256(open(p, "rb").read()).hexdigest()
        files.append({"key": key, "label": LABELS.get(key, key), "path": p, "filename": os.path.basename(p),
                      "mime": MIME.get(os.path.splitext(p)[1], "application/octet-stream"),
                      "file_ref": f"sha256:{h}:{p}", "drive_link": drive.get(key, ""), "repo_link": repo_link(rel)})
    subject = cfg["delivery"]["email_subject"].format(date=date)
    blank = s.get("owner_name_blank_rows", 0)
    rows = [("Numbers to dial (call list)", s.get("call_list_rows", s["total_verified_leads"])),
            ("  with verified Owner Name", s.get("call_list_rows", 0) - blank),
            ("  Owner Name blank (ask for the owner)", blank),
            ("Verified owner leads (owner line)", s["total_verified_leads"]),
            ("Verified owner direct numbers", s["verified_owner_direct"]),
            ("Owner-operated business numbers", s["verified_owner_operated"]),
            ("General business numbers (backup list)", s["general_business_numbers"]),
            ("A-tier leads", s["a_tier"]), ("B-tier leads", s["b_tier"]),
            ("States covered", ", ".join(s["states_covered"]) or "none"),
            ("Duplicates removed", s["duplicates_removed"]), ("Rejected leads", s["rejected"]),
            ("Candidates researched", s["candidates_researched"]),
            ("Research costs", f"${s['research_cost_usd']} Google Places list price ({s['places_api_requests']} requests; "
                               f"free-tier covers the first 1,000/month). No paid data providers.")]
    shortfall = (f"<p><b>Shortfall: {s['shortfall']} below the {s['target']} target.</b> Only leads that passed every "
                 f"owner and phone check are included. Top reasons: " +
                 html.escape("; ".join(f"{k} ({v})" for k, v in list(s["rejection_reasons"].items())[:4])) + "</p>") if s["shortfall"] and not blank else ""
    if blank:
        shortfall = (f"<p><b>{s['call_list_rows']} numbers to dial.</b> Verified owners come first. The last {blank} rows are "
                     "real numbers each business publishes on its Google Business Profile, but no source confirmed the owner, "
                     "so Owner Name is blank: ask for the owner on the call. Nothing was guessed.</p>")
    links = "".join(
        f"<li>{html.escape(f['label'])}: <b>{html.escape(f['filename'])}</b>"
        + (f" (<a href=\"{f['drive_link']}\">Google Drive</a>)" if f["drive_link"] else "")
        + (f" (<a href=\"{f['repo_link']}\">GitHub</a>)" if f["repo_link"] else "") + "</li>" for f in files)
    body_html = (f"<h2>{html.escape(subject)}</h2><p>Niche: {html.escape(s['niche'])}</p>"
                 "<table cellpadding=6 style='border-collapse:collapse' border=1>"
                 + "".join(f"<tr><td>{html.escape(k)}</td><td><b>{html.escape(str(v))}</b></td></tr>" for k, v in rows)
                 + f"</table>{shortfall}<h3>Files (attached)</h3><ul>{links}</ul>"
                 "<p style='color:#666'>Before dialling: scrub against the National DNC Registry and state lists; honour "
                 "opt-outs (add them to leads/master/suppression.csv). SCOUT never calls, texts or emails prospects.</p>")
    body_txt = subject + "\n\n" + "\n".join(f"{k}: {v}" for k, v in rows) + "\n\n" + \
        (f"Last {blank} rows: real Google-listed business numbers, owner not yet verified, Owner Name blank (ask for the owner).\n\n" if blank else
         f"Shortfall: {s['shortfall']} below target; only fully verified leads included.\n\n" if s["shortfall"] else "") + \
        "Files:\n" + "\n".join(f"- {f['label']}: {f['filename']} {f['drive_link'] or f['repo_link']}" for f in files)
    hp = os.path.join(sc.ROOT, "leads", "reports", f"{pre}_EMAIL.html")
    tp = os.path.join(sc.ROOT, "leads", "reports", f"{pre}_EMAIL.txt")
    open(hp, "w").write(body_html)
    open(tp, "w").write(body_txt)
    print(json.dumps({"subject": subject, "html_path": hp, "text_path": tp,
                      "drive_folder": cfg["delivery"]["google_drive_folder_name"], "files": files}, indent=1))


if __name__ == "__main__":
    main()
