#!/usr/bin/env python3
"""Clean the day's raw leads, add Companies House owner names + confidence, Ltd flag, ICP score.
Writes leads/all_leads.csv (append) and data/sheet_rows_<date>.json. Nothing guessed: unknown = "?"."""
import csv, datetime as dt, importlib.util, json, os, re, sys, time
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("ch", os.path.join(ROOT, "../scripts/add_directors.py"))
ch = importlib.util.module_from_spec(spec); spec.loader.exec_module(ch)
# whole UK now: allow Scottish / NI registrations
_src = open(os.path.join(ROOT, "../scripts/add_directors.py")).read().split("def best_match")[1].split("def directors")[0]
exec("def best_match" + _src.replace('re.match(r"(SC|SO|NI|NC|R)\\d", c["no"])', "False"), ch.__dict__)
ch.STOP |= {"bathrooms", "bathroom", "showers", "shower", "plumbing", "heating", "bristol", "cardiff", "bath",
            "exeter", "cheltenham", "gloucester", "devon", "wales", "south", "solutions", "installations"}
COLS = ["Date Added", "Business Name", "Owner Name", "Phone", "Website", "Town", "Google Rating", "# Google Reviews",
        "Checkatrade Rating/Reviews", "Services", "Ltd company?", "Runs Meta ads?", "ICP Score", "Source URL",
        "TPS/CTPS Checked", "Call Outcome", "Follow-up Date", "Notes", "Owner Name Confidence"]
JUNK = {"There", "Delivery", "Having", "Prices", "Everyone", "These", "Things", "Instagram", "Cwmbran", "Oakley",
        "Interiors", "How", "You", "Any", "Support", "Plumwise", "Competitively", "Symphony", "Fitter", "Snow", "Ashton"}
# removed by hand after review (reason recorded in run log)
DROP = {"Cardiff Kitchen & Bathroom Store": "retail store", "Bathroom Mountain": "national retailer/showroom",
        "N&C Tiles and Bathrooms Cardiff": "tile retail chain", "Newport Bathroom Centre": "showroom",
        "TW Thomas Bathrooms & Tiles": "showroom/tile retailer", "Tile Rack & Bathrooms Inc": "tile retailer",
        "P & S Heating & Bathroom Centre": "merchant/showroom", "Project Tile & Bathrooms (Pyle) LTD": "tile retailer",
        "Bathroom Mobility Manchester": "outside target towns", "Age Care Bathrooms": "national (0800, Chesterfield)",
        "Whirlpool Spa Bath": "product supplier", "MULTI CHOICE TILES & BATHROOMS PONTYCLUN": "tile retailer",
        "The Walk In Shower Company": "outside target towns (Tyneside)", "Easiflow Showers": "outside target towns (Tyneside)",
        "Ripples Bristol": "franchise", "Bristol and Bath Kitchens": "kitchens only ('Bath' = town)",
        "All Aspect Builders Bath Ltd": "general builder ('Bath' = town)", "Gem Solutions (Bath) Ltd": "general ('Bath' = town)",
        "Kutchenhaus Bath": "franchise/kitchen showroom", "The Honiton Tile and Bathroom": "tile retailer",
        "Bath Repair Services - Bath Enamel Repair Exeter": "repair only", "Riviera Tile & Bathrooms Ltd": "tile retailer",
        "The Bathroom Shop Taunton": "retail shop"}
DROP.update({n: "retailer/showroom/trade counter/repair-only/national (manual review 2026-12-06)" for n in [
    "Mend By Post / Our Bathroom", "Bathrooms At Source", "Bathroom Discount Centre", "AJT Showers Ltd", "Tile & Bathroom Base",
    "City Tiles Bathrooms & Kitchens", "Sagar Ceramics - Bathrooms l Kitchens l Tiles l Plumbing", "YS Tiles & Bathrooms LTD",
    "Aica Bathrooms Limited", "Jaquar Midlands Bathrooms", "Blue Sky Luxury Bathrooms", "Clifton Trade Bathrooms Minworth",
    "Bathroom City", "Master Tiles & Bathrooms", "Leeds Clearance Bathrooms", "Tile Point, Tiles & Bathrooms",
    "The Bathroom & Shower Centre", "Glasgow Kitchen & Bathroom Centre", "The Bathroom Centre Glasgow",
    "The Tile and Bathroom Company", "Hamilton Bathroom & Kitchen Centre", "April Shower Repairs", "Bathroom Centre Liverpool",
    "DSJ Electric Shower Repairs", "The Bathroom Clearance Place Ltd."]})
DROP.update({n: "retailer/showroom/tile shop/trade/repair-only (manual review 2026-12-07)" for n in ["ClickBathrooms", "Hallam Tiles And Bathrooms", "The Shower Doctor Ltd", "Victor Paris Bathrooms", "Buyrite Bathrooms", "Showermania Ltd", "Newcastle Plumbing & Bath Centre", "Trade Bathrooms nottm ltd", "Willbond Bathroom Centres - Nottingham", "Bath Barn", "Bath Choice", "Best Price Tiles and Bathroom Ltd", "Luxury Bathrooms And Tiles - PRE BOOKED APPOINTMENTS ONLY", "Tile Planet - Tiles & Bathrooms - Leicester's largest designer tile and bathroom studio", "Plug Bathrooms", "The Bath & Tile Depot Ltd", "Tiles N Baths Ltd.", "Planet Tiles & Baths", "Mendabath Hampshire", "Hove Bathroom & Kitchen Centre", "Diamond Gleam Bath Repairs Sussex Limited", "Coventry Tiles & Bathrooms", "J&J tiles and bathroom", "Himalaya Tiles & Bathrooms", "Pipe Dreams Bathrooms Taps Tiles And More", "Bathroom Basics", "Hyde Park Tiles and Bathrooms", "Carvers Interiors - Cookers, Kitchens and Bathrooms", "Titan Tiles & Bathrooms"]})
DROP.update({n: "retailer/showroom/tile shop/trade/merchant/national (manual review 2026-12-08)" for n in ["MKM Home Hull | Tiles, Bathrooms & Kitchens", "Walker Modular Ltd | Bathroom Pods Manufacturer", "Westcountry Tile & Bathroom Ltd", "T&G Plastics/Bathroom solutions", "David Scott Tile, Bath & Stone", "M1 Bathrooms and PVC Wall Panels", "Trade Bathrooms N I", "Nicdar Tiles & Bathrooms", "Aberdeen Bathroom Centre", "The Tile Company - Monks Cross Tiles & Bathrooms", "Norwich Tiles & Bathrooms", "Kitchens & Bathrooms by Sydenhams Bournemouth", "Discount Bathrooms Preston Ltd", "Bathroom Cladding Store", "Lusso Stone Bathrooms", "M P TILES | Kitchens, Bathrooms & Bedrooms Ltd", "Galaxy Tiles And Bathrooms Limited", "Bathroom Store", "Cut Price Tiles & Bathrooms Peterborough", "Ipswich Bathroom and Tile Centre", "South Woodham Bathroom centre", "Designer Bathroom Store", "Bathroom Centre", "Mr Odd Job Solihull (inc Hollywood Kitchens & Bathrooms)", "Pandel Tiles and bathrooms", "Superior Design Kitchen, Bathroom & Bedroom Centre", "ROCCIA Tiles & Bathrooms Bolton", "Supreme Trade Bathrooms", "Procare Shower & Bathroom Centre Ltd", "Bathroom World and Tiles ltd", "Atlas Bathrooms & Tiles", "Yorkshire Trade Bathrooms (Huddersfield)", "Hot Tile & Bathrooms Huddersfield", "Better Bathrooms - Collection Point Huddersfield", "Bathroom Shop UK", "Tile & Bathroom World", "Trade Bathrooms", "Ideal Bathrooms", "Tiles N Bathrooms", "Artisan Tiles & Bathrooms", "Norbreck Bathroom & Tile Centre", "Thornton Bathroom & Tile Centre", "Blackpool Tile and Bathroom Centre", "CP Building Plastics Ltd, CP Bathrooms", "Ashley Kitchen & Bathroom Design Centre"]})
DROP.update({n: "retailer/showroom/tile shop/merchant/product/repair/national (manual review 2026-12-09)" for n in ["PRD Ceramics - Tile & Bathroom Specialist Harrogate", "Inter Ceramica - Tiles, Bathrooms and Kitchens", "Living Well Bathrooms", "Bathrooms & Beyond by Leaney's of Lancing Limited", "New Image Tiles, Kitchens & Bathrooms", "Holywell bathrooms/ceramics", "Absolute Bathroom & Ceramics", "M&M Bathroom & Kitchen World", "The Essex Bathroom Centre", "Slough Bathrooms & Heating Centre", "Prestige one Tiles and Bathroom Ltd", "LIVING SPACE TILES AND BATHROOMS", "Wilson bathroom cladding and flooring", "East Lancs Tiles & Bathrooms", "Amoracci Tiles and Bathrooms", "Tile Abode Ltd - Tile shop Rochdale - Bathrooms Rochdale", "Alfred Fraser Bathrooms And Tiles", "Fishpool Gas & Bathroom Centre", "Solutions Bathrooms & Kitchen Centre", "Showers to You", "Lecico Bathrooms", "C.P. Hart Bathrooms Guildford", "Surrey Tiles & Bathrooms", "Eden Steam Showers", "St Albans Bathroom Centre", "BC Ceramics and Bathrooms - St. Albans", "Premier Tiles & Bathrooms UK Ltd"]})
DROP["Turnbull - Lincoln Kitchens & Bathrooms"] = "builders merchant showroom (Turnbull)"
DROP.update({n: "retailer/showroom/tile shop/repair/national (manual review 2026-12-10)" for n in ["Arena Tiles and Bathrooms", "Aylesbury Bathroom & Tile Centre", "Ashford Tile and Bathroom Centre", "WC1 Bathrooms & Hastings Tile Center", "Westdown Bathrooms, Kitchen, Bedrooms & Tiles", "Express Bathrooms, Kitchens and Tiles", "Bathroom World Darlington", "Bathroom & Tile Centre", "Carlisle Bathroom Centre", "Tile & Bathroom Company Ltd", "UK Bathroom Store Ltd", "Tile & Bath Studio", "J2 Tiles & Bathrooms", "Bathroom Centre Stirling", "Bathroom & Kitchen Planet", "Bathroom Supercentre", "THE SHOWER EXPERT", "Love My Home Bathroom Centre", "Ocean Tiles and Bathrooms Ltd", "Henry's Tiles & Bathrooms", "Spectrum Bathrooms & Tiles", "Bathroom Brands", "Boyden - Tiles & Bathrooms Epsom"]})
DROP["West One Bathrooms - Tunbridge Wells"] = "showroom chain"
DROP.update({n: "retailer/showroom/tile shop/clearance/resurfacing/product (manual review 2026-12-11)" for n in ['SOKB Kitchens & Bathrooms "The home of Nolte" Fareham', 'Claybrook Studio | Tiles & Bathrooms in Oxfordshire', 'Liberty Tiles and Bathrooms', 'Ceramic Tile & Bathrooms', 'Total Tile UK', 'Nxt Hardware & Bathrooms', 'Aqua Bath Coatings (BATH DOCTOR)', 'Livingston Tiles and Bathrooms Ltd', 'Bathroom Centre Fife', 'Bathroom World Hamilton', 'Shower Boards Scotland', 'Alliance Sanitary Products', 'Hillsborough Tile and Bathroom', 'Clearance Bathrooms NI', 'D B Tiles & Bathrooms', 'Baths R Us', 'Just Tiles N Bathrooms', 'MDC Tiles & Bathrooms', 'Lily Bain Bathrooms & Tiles', 'BFI - Bathrooms For Ireland']})
DROP.update({n: "retailer/tile shop/product/repair-only/flooring (manual review 2026-12-14)" for n in ['Shower Glass', 'Edward & Alan', 'Shower Repairs Wirral', 'Wetrooms Online', 'Bathrooms & More Store', 'TILE BY TILE - Tiles & Bathrooms / Bathroom design', 'ALFA Tiles UK - Bathrooms, Tiles & Wellness', 'Alchester Tiles and Bathrooms', 'Country Bathrooms & Tiles', 'Tradewetrooms', 'Letchworth Tiles & Bathrooms']})
DROP.update({n: "retailer/showroom/centre/tile shop (manual review 2026-12-15)" for n in ['Abbeygate Tiles & Bathrooms', 'Stowmarket Bathroom & Kitchen Centre', 'Old Fashioned Bathrooms', 'The Lowestoft Bathroom Centre Ltd', 'Clacton Bathroom and Kitchen Centre', 'The Cheshunt Bathroom Centre', 'Versatile Thurrock 30% MASSIVE SALE NOW ON TILES AND BATHROOMS 30%', 'Brentwood Burners & Bathrooms', 'Premier Tiles and Bathrooms']})
DROP.update({n: "tile shop/retailer/product maker/merchant/resurfacing (manual review 2026-12-16)" for n in ['Moorlands Tile and Bathroom', 'Uttoxeter Tile & Bathroom Ltd', 'The Tile Company - Northallerton Tiles & Bathrooms', 'Honeyz Bath Products Ltd', 'The Bathroom Basement', 'Horizon Tile and Bathroom Centre Ltd', 'Steve’s Paints Tiles & Bathrooms', 'Oak Tree Tiles and Bathrooms Limited', 'Aidapt Bathrooms Ltd t/a Bath Doctor', 'Lakes Showering Spaces', 'Berry Bathrooms']})
DROP.update({n: "shop/centre/tile shop/merchant/product/repair/flooring (manual review 2026-12-17)" for n in ['One Stop Bathroom & Cladding Shop Ltd', 'BATHLINE Coleraine | Bathrooms at Haldane Fisher', 'Serenity Bathrooms, Tiles & Stoves', 'The Bath Doctor', 'Timoney Tiles & Bathrooms', 'SENSTEC Anti-Slip Shower Trays', 'Prestige Flooring', 'Antrim Tile And Bath', 'Banbridge Bathroom Centre', 'Portadown Tiles & Bathrooms', 'Marlborough Bathroom Centre']})
DROP.update({n: "radiator retailer/showroom (manual review 2026-12-18)" for n in ['Foundry Radiators & Bathrooms', 'Stratton Studios - Kitchens, Bathrooms and Tiles']})
DROP_PREFIX = ("PLUMBIE Shop", "Sagar Ceramics")
BADMATCH = {  # checked by hand; COMPLETE BATHROOMS LIMITED is Cwmbran (only valid for that lead, 2026-12-06)
    "MD PLUMBING & HEATING BATHROOM SPECIALIST LTD",  # 2026-12-18: Wirral, not Shoreham
    "JB TILES & BATHROOM SOLUTIONS LIMITED", "ELITE TILING LIMITED", "PB BATHROOMS & PLUMBING LTD",  # 2026-12-17: registered far away
    "ATLANTIC BATHROOMS & KITCHENS LIMITED", "COUNTY BATHROOMS & HEATING LTD", "SPLASH BATHROOMS & KITCHENS LTD", "THE BATHROOM DESIGN GURU LIMITED", "DESIGN PLAN INTERIORS LIMITED", "SHERDLEY BATHROOMS & INTERIORS LTD",  # 2026-12-16: registered far away
    "MARK BETTS HAIRDRESSING LTD", "KSL LIMITED", "PJL PLUMBING AND HEATING LTD", "MAGNUM LTD", "LUXE BATHROOMS LTD", "LUCAS & PAUL LIMITED", "HOME ADDITIONS LTD",  # 2026-12-15: wrong trade or registered far away
    "BDR HEATING AND PLUMBING LTD", "FOCUS BUILDING & ROOFING LIMITED", "ASTON & COMPANY LTD", "CRYSTAL BATHROOMS LTD", "HARRISON & MCCARTHY LTD", "A & S BATHROOMS LTD",  # 2026-12-14: registered office far from the business
    "HORTONS LTD", "DBS LTD", "FREELINE LIMITED", "R & S DESIGN SERVICES LIMITED", "ON BUDGET LIMITED", "MAMMOTH BATHROOMS LIMITED", "FIRST INTERIORS BATHROOMS LTD", "FRONTLINE BATHROOMS LTD.", "VR BATHROOMS LTD", "YORKSHIRE HEATING AND BATHROOMS LIMITED", "CCT BATHROOMS LTD",  # 2026-12-11: registered office far from the business
    "STEVE GAS AND PLUMBING SERVICES LTD", "DESIGN IMPACT STUDIO LTD", "DEVAL BATHROOMS LTD", "BATH & SHOWER WORKS LTD",
    "BATHROOM ELEGANCE LIMITED", "BATHROOM FITTERS (UK) LTD", "HOBSON'S CHOICE CONSULTING LIMITED", "VISION GROUP (LONDON) LIMITED",
    "SIMPLY BATHROOMS (SURREY) LIMITED", "A & J KITCHENS & BATHROOMS LIMITED", "THE ESSEX BATHROOM COMPANY LTD",
    "CITY CHURCH WORCESTER", "DESIGNER BATHROOMS LTD", "PREMIER BATHROOMS LTD", "KBA LIMITED", "TURNBULL AND COMPANY LIMITED",
    "AMIGO SERVICES LTD", "BROOKFIELD PLUMBING & HEATING LTD",
    "DDI LTD.", "AVALON LIMITED", "RPH LTD", "NKL LIMITED", "BATHROOM DREAMS LTD", "COMPLETE BATHROOMS LIMITED", "JBS LTD", "ELEGANT BATHROOMS", "BATHROOM ENVY LTD", "GLASGOW KITCHEN FITTERS LTD", "A1 BATHROOMS AND KITCHENS LIMITED", "DECORIS LIMITED", "EASY LIFE BUILDERS LTD", "WESTCOAST LIMITED", "SOLUTIONS TAILORMADE LTD"}  # wrong company on manual check
BORDER = {"Total Bathrooms": "showroom that also fits: confirm they install", "Bathroom Revival": "may be resurfacing only: confirm full fits",
          "Jezzabellas Bathroom Boutique": "showroom-style: confirm they install", "Litchfield Bathrooms": "showroom-style: confirm they install"}

def first(n): return n.split()[0].lower()

def main(date, src=None, tag=""):
    raw = json.load(open(os.path.join(ROOT, src or f"data/new_leads_{date}.json")))
    out, dropped = [], {}
    cutoff = (dt.date.fromisoformat(date) - dt.timedelta(days=92)).isoformat()
    for l in raw:
        if l["Business Name"] in DROP or l["Business Name"].startswith(DROP_PREFIX): dropped[l["Business Name"]] = DROP.get(l["Business Name"], "retailer/showroom"); continue
        name = re.split(r"\s\|\s", l["Business Name"])[0]
        ment = {k: v for k, v in l["_mentions"].items() if k not in JUNK}
        role = {k: v for k, v in l["_role"].items() if k not in JUNK}
        conf, c = ch.best_match({"Company": name, "Address": l["Address"]}); time.sleep(0.4)
        if c and c["name"] in BADMATCH: c = None
        ds = ch.directors(c["no"]) if c else []; time.sleep(0.4)
        owner, oc, note, ltd = "?", "None", [], ("Y" if re.search(r"\bltd\b|limited", name, re.I) else "?")
        if c:
            ltd = "Y" if conf == "High" else ltd
            chref = f'Companies House {c["no"]} {c["name"]} ({conf.lower()} match)'
        if c and ds:
            pick = next((d for d in ds if first(d).title() in ment or first(d).title() in role), ds[0])
            reviewed = first(pick).title() in ment or first(pick).title() in role
            owner = pick
            oc = "High" if conf == "High" else ("Medium" if reviewed else "Low")
            note.append(f"Owner: director on {chref}" + (f"; also named in reviews" if reviewed else "")
                        + (f"; other directors: {', '.join(d for d in ds if d != pick)}" if len(ds) > 1 else ""))
        else:
            best = max(list(role.items()) + list(ment.items()), key=lambda kv: kv[1], default=(None, 0))
            if role:
                owner, oc = max(role, key=role.get), "Medium"
                note.append(f"Owner: called owner/boss in Google reviews (first name only)")
            elif best[1] >= 3:
                owner, oc = best[0], "Medium"; note.append(f"Owner: named in {best[1]} of {l['_reviews_read']} Google reviews read (first name only)")
            elif best[1] == 2:
                owner, oc = best[0], "Low"; note.append(f"Owner?: named in 2 Google reviews; may be a fitter, not owner")
            else:
                note.append("Owner: not found" + (" (no Companies House match; likely sole trader)" if not c else " (no active directors listed)"))
        newest = l["_newest_review"] or ""
        sig_rev, sig_recent = l["# Google Reviews"] >= 30, newest >= cutoff
        missing = [s for s, ok in (("<30 reviews", sig_rev), ("no review in last 3 months", sig_recent)) if not ok]
        if l["Business Name"] in BORDER or newest < "2025-12-06":
            icp = "C"; note.append(BORDER.get(l["Business Name"], f"latest Google review {newest}: may be inactive"))
        elif not missing: icp = "A"
        else: icp = "B"; note.append("B: " + ", ".join(missing))
        note.append(f"Latest Google review {newest}. Meta ads not checked (Ad Library blocked from here)")
        out.append({"Date Added": date, "Business Name": l["Business Name"], "Owner Name": owner, "Phone": l["Phone"],
                    "Website": l["Website"] or "?", "Town": l["Town"], "Google Rating": l["Google Rating"],
                    "# Google Reviews": l["# Google Reviews"], "Checkatrade Rating/Reviews": "?",
                    "Services": l["Services"], "Ltd company?": ltd, "Runs Meta ads?": "?", "ICP Score": icp,
                    "Source URL": l["Source URL"], "TPS/CTPS Checked": "", "Call Outcome": "", "Follow-up Date": "",
                    "Notes": ". ".join(note), "Owner Name Confidence": oc, "_search_town": l["_search_town"]})
        print(icp, oc, owner, "|", l["Business Name"], file=sys.stderr)
    json.dump({"leads": out, "dropped": dropped}, open(os.path.join(ROOT, f"data/sheet_rows_{date}{tag}.json"), "w"), indent=1)
    os.makedirs(os.path.join(ROOT, "leads"), exist_ok=True)
    p = os.path.join(ROOT, "leads/all_leads.csv"); new = not os.path.exists(p)
    with open(p, "a", newline="") as f:
        w = csv.DictWriter(f, COLS, extrasaction="ignore")
        if new: w.writeheader()
        w.writerows(out)

if __name__ == "__main__":
    main(*(sys.argv[1:] or [dt.date.today().isoformat()]))
