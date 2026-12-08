# SCOUT BBB-profile reader prompt (one batch of up to 6 profiles)

SCOUT sends this to a `web-fetch` helper with `{{PROFILES_JSON}}` replaced by a list of
`{"place_id": ..., "bbb_url": ...}` taken from a queue file (only entries with a `bbb_url`).
The helper's JSON answer is saved to a file and converted with
`python3 scripts/lead-research/bbb_to_research.py <file> --name bNN`.

---

Read each BBB business profile URL below (public pages on www.bbb.org). For each one, report only what the page says, quote it word for word, and never guess or fill in a value.

From each profile, extract:
- the business name on BBB, the address, and whether BBB marks the business as out of business or closed
- "Business Management" entries (name and title, word for word, e.g. "Mr. Jeff Sneller, President/Co-Owner")
- "Principal Contacts" and "Customer Contacts" entries (name and title, word for word)
- every phone number shown, labelled the way the page labels it (Phone / Other Phone / Fax)
- the website(s) and social media links shown
- the business start date, the number of employees if shown, the BBB rating, and whether it is accredited (yes/no)
- the business description, categories, or products and services text (a short quote)

Return ONLY a JSON array, one object per URL, with these keys: place_id, bbb_url, loaded (true/false), bbb_business_name,
address, out_of_business (true/false/null), business_management (list of word-for-word strings), principal_contacts (list),
customer_contacts (list), phones (list of {label, number}), websites (list), social (list), business_started, employees,
rating, accredited, description_quote, categories (list), notes.

Profiles:
{{PROFILES_JSON}}
