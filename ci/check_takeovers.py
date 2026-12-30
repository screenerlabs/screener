#!/usr/bin/env python3
"""يجرّب takeovers.py على إفصاحات SEC الحقيقية من الرنر ويطبع اللي قراه. مش بيكتب أي ملف في الموقع.
usage: SEC_UA=... python3 ci/check_takeovers.py [--board] [TICKER ...]
من غير تكرات: عينة ديسمبر 2026، من كل الإفصاحات وبعدها من إفصاح يوم الإعلان (8-K) لوحده.
--board: كل أسهم اللوحة المنشورة (حوالي 6 دقايق)، عشان العلامات الغلط تبان"""
import json
import os
import sys
import tempfile
import urllib.request
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import takeovers  # noqa: E402
import us_screener as U  # noqa: E402

SAMPLE = "BILL LIND QGEN CCC ADT OPCH BWIN INSM PTC PAYO BRZE CZR RYTM RXO BNY HON AAPL".split()
KNOWN = {"BILL": 63.25, "LIND": 41.0, "QGEN": 46.5, "CCC": 7.75, "RYTM": 128.0, "RXO": None}      # اتراجعوا من الإفصاح نفسه
NONE = ("BNY", "HON", "AAPL")
LIVE = "https://screenerlabs.github.io/screener/data/api/scan.json"
args = [a for a in sys.argv[1:] if a != "--board"]
prices = {}
if "--board" in sys.argv:
    with urllib.request.urlopen(LIVE, timeout=30) as f:
        prices = {r["ticker"]: U.num(r.get("price")) for r in json.load(f)["stocks"]}
names = args or list(prices) or SAMPLE
U.sec_cik("AAPL")
recs = {}


def one(t):
    cik = U.SEC_TICKERS.get(t) or U.SEC_TICKERS.get(t.replace(".", "-"))
    try:
        return t, cik, U._sec_get("https://data.sec.gov/submissions/CIK%010d.json" % int(cik))["filings"]["recent"]
    except Exception as e:
        return t, None, str(e)[:80]


def run(title, only8k=False):
    deals = takeovers.Takeovers(tempfile.mkdtemp())
    for t, (cik, rec) in recs.items():
        deals.note(t, rec, cik)
        if only8k:
            deals.seen[t] = (int(cik), [r for r in deals.seen[t][1] if r["why"] != "deal"])
    for _ in range(6):               # MAX_DOCS في المرة، زي كذا رن ورا بعض
        deals.resolve(lambda u: U._sec_get(u, as_json=False), U._sec_get, prices=prices)
        if not deals.unread:
            break
    print("==", title, len(recs), "stocks, unread", list(deals.unread))
    for t in recs:
        rows = [r for r in deals.seen[t][1] if r["acc"] in deals.docs]
        if t in deals.stocks or (rows and not prices):
            v = deals.stocks.get(t)
            print(t, prices.get(t), json.dumps(v))
            for r in rows:
                print("    ", r["filed"], r["form"], r["items"], json.dumps(deals.docs[r["acc"]]))
    return deals


with ThreadPoolExecutor(max_workers=6) as ex:      # _sec_get نفسها بتحافظ على المسافة بين الطلبات
    for t, cik, rec in ex.map(one, names):
        if cik:
            recs[t] = (cik, rec)
        else:
            print(t, "not read:", rec)
deals = run("all filings")
if names is SAMPLE:
    bad = [t for t, p in KNOWN.items() if (deals.stocks.get(t) or {}).get("price") != p] + [t for t in NONE if t in deals.stocks]
    early = run("announcement 8-K only", True)
    for t, v in early.stocks.items():
        if v["price"] is not None and v["price"] != (deals.stocks.get(t) or {}).get("price"):
            print("differs from the proxy:", t, v["price"])
    print("wrong:", bad)
    sys.exit(1 if bad or deals.unread else 0)
