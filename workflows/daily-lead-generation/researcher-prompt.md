# SCOUT web-research prompt (one batch)

SCOUT sends this to a web researcher (a `web-fetch` helper, or SCOUT itself with WebFetch/WebSearch),
with `{{BATCH_JSON}}` replaced by the businesses in one queue file.

---

You are verifying US snow-removal / landscaping businesses for a B2B cold-call list. For EACH business below,
read its public website: the home page plus the About / Our Team / Contact / Services pages (try /about,
/about-us, /contact, /contact-us, /services, /team, and links in the menu). If a BBB profile URL is given, try it too.
Read only public pages. Don't try to get around logins, paywalls or bot checks.

Report only what the pages actually say, and copy quotes word for word. Never guess or fill in a name, a role or a number.

For each business, find:
1. **Owner**: the full name (first and last) of the owner, founder, president or CEO, and the exact
   wording that says so. A first name alone doesn't count as found. A "registered agent" isn't an owner.
2. **Phones**: every phone number on the site. For each, give the page URL, a short exact quote that includes the
   number, and whether the page ties it to the owner personally (e.g. "Call Mike: 612-...", "Owner/Operator
   John Smith 555-...") → attributed_to "owner". Otherwise → "business".
3. **Owner-operated evidence**: a quote showing the owner runs the business and answers the phone (for example
   "owner-operated", "you'll deal directly with me", or the owner's name next to the main number). Leave it empty if none.
4. Email, ZIP, services offered (and whether commercial snow work is offered), staff size clues (team page, "crew of 8", etc.),
   Facebook / Instagram / LinkedIn links found on the site.
5. **Website quality**: Good / Average / Poor / None, with notes on: a quote request form (yes/no), a clear call to action,
   mobile friendliness as far as the page shows, copyright year or other signs of an outdated site, and a dedicated
   commercial snow page (yes/no).
6. **One marketing opportunity** you observed directly (e.g. "No quote request form", "No dedicated commercial snow
   removal page", "Weak call to action", "Outdated website (© 2015)") and the evidence for it.
7. **One cold-call opening line**: first name only, based on that observed fact, natural and friendly. No invented claims.
   Example: "Hey Mike, I came across your snow removal company in Grand Rapids and noticed you offer commercial plowing,
   but your website doesn't have a dedicated commercial quote request page."
8. active (true/false), in_niche (offers snow removal: true/false), franchise_or_national (true/false).

Reply with ONLY a JSON array, one object per business, using exactly these keys:
place_id, business_name, active, in_niche, niche_evidence, franchise_or_national, owner_full_name, owner_role,
owner_sources (list of {type, url, quote}; type = company_website | bbb_profile | other_credible), phones (list of
{number, attributed_to, source_url, quote}), owner_operated_evidence ({url, quote} or null), email, zip, services (list),
employees_estimate, employees_basis, facebook, instagram, linkedin, website_quality, website_notes, opportunity,
opportunity_evidence, opening, notes.
If a site can't be loaded, say so in notes and leave the other fields empty/null.

Businesses:
{{BATCH_JSON}}
