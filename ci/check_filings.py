#!/usr/bin/env python3
"""يجرّب filings_feed.py على SEC الحقيقية من الرنر ويطبع اللي رجع. مش بيكتب أي ملف في الموقع.
usage: SEC_UA=... python3 ci/check_filings.py [TICKER ...]"""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import filings_feed  # noqa: E402
import us_screener as U  # noqa: E402

site = tempfile.mkdtemp()
feed = filings_feed.Feed(site)
full = feed.read_market(U._sec_get, lambda u: U._sec_get(u, as_json=False))
U.sec_cik("AAPL")
movers = U.movers_now()
feed.refresh(movers[:200], [], set(), U.SEC_TICKERS.get, U._sec_get)
feed.save(U.write_json)
path = os.path.join(site, filings_feed.FILE)
doc = json.load(open(path))
print("size", os.path.getsize(path), "market.at", doc["market"]["at"], "days", doc["market"]["days"])
by = doc["market"]["byCik"]
forms = {}
for v in by.values():
    for f, _, items in v:
        forms[f] = forms.get(f, 0) + 1
print("forms", forms)
print("8-K sample", [v for v in by.values() if any(x[0].startswith("8-K") for x in v)][:5])
# المقارنة: السهم اللي SEC بتقول عنده طرح لازم الفهرس يلاقيه
miss = hit = 0
for t, v in doc["stocks"].items():
    a = {r["form"] for r in v["rows"] if filings_feed.OFFER.match(r["form"])}
    b = {x[0] for x in by.get(str(U.SEC_TICKERS.get(t)), [])}
    hit += len(a & b)
    miss += len(a - b)
    if a or t in sys.argv[1:]:
        print(t, "submissions", sorted(a), "index", sorted(b))
print("offering forms matched", hit, "missed", miss)
# والعكس: عينة من شركات الفهرس، نفس النموذج لازم يكون في ملفها عند SEC
wrong = 0
sample = [c for c, v in sorted(by.items()) if any(filings_feed.OFFER.match(x[0]) for x in v)][::max(1, len(by) // 25)]
for c in sample:
    rec = U._sec_get("https://data.sec.gov/submissions/CIK%010d.json" % int(c))["filings"]["recent"]
    have = set(zip(rec["form"], rec["filingDate"]))
    bad = [x for x in by[c] if filings_feed.OFFER.match(x[0]) and (x[0], x[1]) not in have]
    wrong += len(bad)
    if bad:
        print("not in submissions:", c, bad)
print("index sample", len(sample), "companies, not confirmed", wrong)
sys.exit(0 if full and not miss else 1)
