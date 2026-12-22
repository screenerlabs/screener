#!/usr/bin/env python3
"""تشخيص المصادر من نفس رنر Actions: أكواد الرد والأحجام والحقول اللي رجعت فعلًا.

بيتشغّل جوه الـworkflow قبل الفحص (continue-on-error) عشان يبقى عندنا دليل من الرنر نفسه،
مش استنتاج. UA واضح بيعرّف نفسه — مفيش انتحال متصفح.

  python3 ci/probe_sources.py [--contact you@example.com]
"""
import argparse
import json
import time
import urllib.error
import urllib.request


def get(url, ua, data=None):
    req = urllib.request.Request(url, data=data, headers={"User-Agent": ua})
    if data:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            body = r.read()
            return r.status, body
    except urllib.error.HTTPError as e:
        return e.code, e.read()[:400]
    except Exception as e:
        return None, str(e)[:200].encode()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--contact", default="screenerlabs@users.noreply.github.com")
    a = ap.parse_args()
    ua = "BessHawk-Screener/1.0 (contact: %s)" % a.contact
    p2 = int(time.time())
    p1 = p2 - 6 * 365 * 86400
    fields = ("annualNetIncome,annualTotalRevenue,annualStockholdersEquity,annualTotalDebt,"
              "annualCurrentAssets,annualCurrentLiabilities,annualOrdinarySharesNumber,quarterlyNetIncome,trailingNetIncome")
    print("probe UA:", ua)
    for name, url in [
        ("fundamentals COMI.CA", "https://query2.finance.yahoo.com/ws/fundamentals-timeseries/v1/finance/timeseries/COMI.CA?type=%s&period1=%d&period2=%d" % (fields, p1, p2)),
        ("fundamentals AAPL", "https://query2.finance.yahoo.com/ws/fundamentals-timeseries/v1/finance/timeseries/AAPL?type=%s&period1=%d&period2=%d" % (fields, p1, p2)),
        ("chart COMI.CA", "https://query1.finance.yahoo.com/v8/finance/chart/COMI.CA?range=2mo&interval=1d"),
        ("chart AAPL", "https://query1.finance.yahoo.com/v8/finance/chart/AAPL?range=2mo&interval=1d"),
        ("quoteSummary AAPL", "https://query2.finance.yahoo.com/v10/finance/quoteSummary/AAPL?modules=financialData,defaultKeyStatistics"),
    ]:
        code, body = get(url, ua)
        print("probe %-22s -> HTTP %s bytes %d" % (name, code, len(body or b"")))
        print("   ", (body or b"")[:150].decode("utf-8", "replace").replace("\n", " "))
    cols = ["name", "close", "Value.Traded", "price_earnings_ttm", "price_book_ratio", "return_on_equity",
            "debt_to_equity", "gross_margin", "net_margin", "operating_margin", "revenue_growth_yoy",
            "earnings_growth_yoy", "current_ratio", "free_cash_flow", "total_revenue", "total_debt"]
    payload = {"filter": [{"left": "exchange", "operation": "equal", "right": "EGX"},
                          {"left": "type", "operation": "equal", "right": "stock"}],
               "options": {"lang": "en"}, "markets": ["egypt"], "columns": cols,
               "sort": {"sortBy": "Value.Traded", "sortOrder": "desc"}, "range": [0, 300]}
    code, body = get("https://scanner.tradingview.com/egypt/scan", ua, json.dumps(payload).encode())
    print("probe tradingview EGX POST -> HTTP %s bytes %d" % (code, len(body or b"")))
    try:
        rows = [dict(zip(cols, d["d"])) for d in (json.loads(body).get("data") or [])]
    except Exception as e:
        print("   tv probe unreadable:", e)
        return 0
    print("   rows", len(rows))
    for c in cols[3:]:
        print("   %-24s non-null %3d/%d" % (c, sum(1 for r in rows if r.get(c) is not None), len(rows)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
