#!/usr/bin/env python3
"""هامش الربح والنمو اللي بنحسبهم من SEC مقابل القوائم السنوية في ياهو، على أسهم اللوحة المنشورة.

بيشتغل بإيد من workflow «probe» (قراءة بس، مفيش نشر). بيطبع كل سهم الفرق فيه كبير، مع الرقم المنشور حالياً.

  python3 ci/check_sec_margins.py [--sample 100]
"""
import argparse
import datetime
import json
import os
import random
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import us_screener as U  # noqa: E402

BOARD = "https://screenerlabs.github.io/screener/data/api/scan.json"
YAHOO = ("https://query1.finance.yahoo.com/ws/fundamentals-timeseries/v1/finance/timeseries/%s"
         "?type=annualTotalRevenue,annualOperatingRevenue,annualNetIncome&period1=1500000000&period2=%d")


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def yahoo(sym):
    """(آخر سنة، الهامش، نمو الإيرادات) أو None."""
    try:
        res = get(YAHOO % (sym, int(time.time())))["timeseries"]["result"]
    except Exception as e:
        print("  yahoo %s: %s" % (sym, e))
        return None
    d = {}
    for r in res:
        k = r["meta"]["type"][0]
        d[k] = {x["asOfDate"]: x["reportedValue"]["raw"] for x in r.get(k) or [] if x}
    rev, ni = d.get("annualTotalRevenue") or d.get("annualOperatingRevenue") or {}, d.get("annualNetIncome") or {}
    both = sorted(set(rev) & set(ni))
    if not both or not rev[both[-1]]:
        return None
    return both[-1], ni[both[-1]] / rev[both[-1]], U._yearly_growth(rev)


def far(a, b):
    return a is not None and b is not None and abs(a - b) > max(0.03, 0.25 * abs(b))


def ends(facts):
    """آخر فترة لكل وسم إيرادات أو ربح، عشان سبب الهامش الناقص يبان."""
    out = []
    for ns, tag in U.SEC_REV + U.SEC_NI + U.SEC_DEPOSITS:
        for unit, rows in ((facts.get(ns, {}).get(tag) or {}).get("units") or {}).items():
            r = max(rows, key=lambda x: x.get("end") or "")
            out.append("%s[%s] %s..%s %s" % (tag[:40], unit, r.get("start"), r.get("end"), r.get("form")))
    cut = str(datetime.date.today() - datetime.timedelta(days=U.SEC_MAX_AGE_DAYS))
    known = {t for _ns, t in U.SEC_REV + U.SEC_NI + U.SEC_DEPOSITS}
    for ns, tags in facts.items():
        for tag, v in tags.items():
            if "Revenue" in tag and tag not in known and any(
                    (r.get("end") or "") >= cut and r.get("form") in U.SEC_ANNUAL_FORMS
                    for rows in v.get("units", {}).values() for r in rows):
                out.append("other:" + tag)
    return "; ".join(out) or "no tags"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sample", type=int, default=100)
    a = ap.parse_args()
    rows = [s for s in get(BOARD)["stocks"] if s.get("finSource") == "sec"]
    ab = [s for s in rows if s.get("grade") in ("A", "B")]
    rest = [s for s in rows if s.get("grade") not in ("A", "B")]
    random.seed(1)
    U.sec_cik("AAPL")                    # قايمة الـCIK مرة واحدة قبل الخيوط
    for name, part in (("A/B", ab), ("sample", random.sample(rest, min(a.sample, len(rest))))):
        with ThreadPoolExecutor(4) as ex:
            res = list(ex.map(lambda s: (s, U.sec_fundamentals(s["ticker"]) or {}, yahoo(s["ticker"])), part))
        got = [r for r in res if r[2]]
        bad = [r for r in got if far(r[1].get("pm"), r[2][1])]
        was = sum(far((s.get("fundamentals") or {}).get("profitMargin"), y[1]) for s, _f, y in got)
        print("%s: %d compared | margin far from Yahoo: now %d, published board %d | no margin now: %d | no SEC data: %d"
              % (name, len(got), len(bad), was, sum(r[1].get("pm") is None for r in got), sum(not r[1] for r in got)))
        for s, f, y in bad:
            print("  %-6s %s sec %.3f yahoo %.3f (%s) published %s" % (
                s["ticker"], s.get("grade"), f["pm"], y[1], y[0], (s.get("fundamentals") or {}).get("profitMargin")))
            facts = U.sec_facts(s["ticker"]) or {}
            for t in U.SEC_REV + U.SEC_NI + U.SEC_NET_INTEREST + U.SEC_NONINTEREST:
                v = U._fact_series(facts, [t], True, datetime.date.today())
                if v:
                    print("         %s %s" % (t[1], {e: round(v[e] / 1e6, 1) for e in sorted(v)[-3:]}))
        for s, f, y in got:
            if f.get("pm") is None:
                print("  no margin: %-6s published %s yahoo %.3f | %s" % (
                    s["ticker"], (s.get("fundamentals") or {}).get("profitMargin"), y[1], ends(U.sec_facts(s["ticker"]) or {})))
        g = [(s["ticker"], round(f["rg"], 3), round(y[2], 3)) for s, f, y in got
             if f.get("rg") is not None and y[2] is not None and abs(f["rg"] - y[2]) > 0.1]
        print("  revenue growth off by more than 10 points: %d %s" % (len(g), g[:15]))


if __name__ == "__main__":
    main()
