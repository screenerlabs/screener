#!/usr/bin/env python3
"""يجرّب takeovers.py على إفصاحات SEC الحقيقية من الرنر ويطبع اللي قراه. مش بيكتب أي ملف في الموقع.
usage: SEC_UA=... python3 ci/check_takeovers.py [TICKER ...]   من غير تكرات: عينة ديسمبر 2026"""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import takeovers  # noqa: E402
import us_screener as U  # noqa: E402

SAMPLE = "BILL LIND QGEN CCC ADT OPCH BWIN INSM PTC PAYO BRZE CZR BNY HON AAPL".split()
KNOWN = {"BILL": 63.25, "LIND": 41.0, "QGEN": 46.5}      # اتراجعوا من الإفصاح نفسه
NONE = ("BNY", "HON", "AAPL")
names = sys.argv[1:] or SAMPLE
U.sec_cik("AAPL")
deals, text = takeovers.Takeovers(tempfile.mkdtemp()), lambda u: U._sec_get(u, as_json=False)
for t in names:
    cik = U.SEC_TICKERS.get(t)
    if not cik:
        print(t, "no CIK")
        continue
    deals.note(t, U._sec_get("https://data.sec.gov/submissions/CIK%010d.json" % int(cik))["filings"]["recent"], cik)
deals.resolve(text, U._sec_get)
for t in names:
    print(t, json.dumps(deals.stocks.get(t)), "UNREAD" if t in deals.unread else "")
    for r in deals.seen.get(t, (0, []))[1]:
        if r["acc"] in deals.docs:
            print("    ", r["filed"], r["form"], r["items"], json.dumps(deals.docs[r["acc"]]))
if not sys.argv[1:]:
    bad = [t for t, p in KNOWN.items() if (deals.stocks.get(t) or {}).get("price") != p] + [t for t in NONE if t in deals.stocks]
    print("wrong:", bad)
    sys.exit(1 if bad or deals.unread else 0)
