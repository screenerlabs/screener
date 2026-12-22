#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""تبويب قبل/بعد السوق: أكبر 8 أسهم حركة بره الجلسة الرسمية.

المصدر: TradingView scanner (premarket_volume / postmarket_volume وأسعارهما).
مفيش Alpaca. لو المصدر مش بيرد: البيانات مش متاحة، ومفيش أرقام مخترعة.
"""
import datetime as dt
import json
import os
import re
import sys
import urllib.request
from zoneinfo import ZoneInfo

import bh_session

ET = ZoneInfo("America/New_York")
UA = "Mozilla/5.0 (compatible; BessHawk/1.0; +https://screenerlabs.github.io/screener/)"
TOP = 8

COLS = ["name", "description", "close", "change", "volume",
        "premarket_volume", "premarket_change", "premarket_close", "premarket_gap",
        "postmarket_volume", "postmarket_change", "postmarket_close",
        "market_cap_basic", "sector", "exchange"]


def tv_scan(limit=250):
    body = {"filter": [{"left": "exchange", "operation": "in_range", "right": ["NASDAQ", "NYSE", "AMEX"]},
                       {"left": "close", "operation": "in_range", "right": [0.3, 100]},
                       {"left": "typespecs", "operation": "has", "right": ["common"]}],
            "options": {"lang": "en"},
            "columns": COLS,
            "sort": {"sortBy": "volume", "sortOrder": "desc"},
            "range": [0, limit]}
    req = urllib.request.Request("https://scanner.tradingview.com/america/scan",
                                 data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", "User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        d = json.load(r)
    rows = []
    for row in d.get("data", []) or []:
        v = row.get("d") or []
        if len(v) < len(COLS):
            continue
        rows.append(dict(zip(COLS, v)))
    return rows


def session_now(now_et):
    t = now_et.time()
    if dt.time(4, 0) <= t < dt.time(9, 30):
        return "pre", "قبل الافتتاح"
    if dt.time(16, 0) <= t < dt.time(20, 0):
        return "post", "بعد الإغلاق"
    return "closed", "السوق مقفول"


SEC_UA = os.environ.get("SEC_UA") or ""
SEC_FORMS = {"S-1", "S-1/A", "F-1", "S-3", "S-3/A", "F-3", "424B2", "424B3", "424B4", "424B5", "424B7", "424B8"}
_CIK = None


def sec_cik_map():
    global _CIK
    if _CIK is not None:
        return _CIK
    _CIK = {}
    if not SEC_UA:
        return _CIK
    req = urllib.request.Request("https://www.sec.gov/files/company_tickers.json",
                                 headers={"User-Agent": SEC_UA, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            j = json.load(r)
        for o in j.values():
            _CIK[str(o["ticker"]).upper()] = str(o["cik_str"]).zfill(10)
    except Exception as e:
        print("SEC tickers:", e)
    return _CIK


def sec_dilution(sym, days=90):
    """إيداعات طرح في آخر 90 يوم من SEC. بيرجع None لو المصدر مش متاح."""
    if not SEC_UA:
        return None
    cik = sec_cik_map().get(sym.upper())
    if not cik:
        return None
    req = urllib.request.Request("https://data.sec.gov/submissions/CIK%s.json" % cik,
                                 headers={"User-Agent": SEC_UA, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            j = json.load(r)
    except Exception as e:
        print("SEC submissions", sym, e)
        return None
    rec = (j.get("filings") or {}).get("recent") or {}
    forms = rec.get("form") or []
    dates = rec.get("filingDate") or []
    acc = rec.get("accessionNumber") or []
    docs = rec.get("primaryDocument") or []
    cutoff = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=days)).strftime("%Y-%m-%d")
    out = []
    for i, f in enumerate(forms):
        if i >= len(dates) or dates[i] < cutoff:
            continue
        if f not in SEC_FORMS:
            continue
        out.append({"form": f, "date": dates[i],
                    "url": "https://www.sec.gov/Archives/edgar/data/%s/%s/%s" % (cik.lstrip("0"), str(acc[i]).replace("-", ""), docs[i] if i < len(docs) else "")})
        if len(out) >= 10:
            break
    return out


def yahoo_news(sym, n=5):
    url = "https://query1.finance.yahoo.com/v1/finance/search?q=%s&newsCount=%d&quotesCount=1" % (sym, n)
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            d = json.load(r)
        return [str(x.get("title") or "") for x in (d.get("news") or [])][:n]
    except Exception:
        return []


def classify(titles):
    """تصنيف عناوين الأخبار بقواعد الكلمات — مفيش نموذج لغة هنا."""
    txt = " ".join(titles).lower()
    promo = bool(re.search(r"surge|soar|rocket|skyrocket|jump|rally|moon|hype|viral|best.?performer|explode", txt))
    real = bool(re.search(r"earnings|revenue|guidance|contract|partnership|approval|fda|merger|acquisition|results|beats|wins", txt))
    offering = bool(re.search(r"offering|dilut|shelf|registered direct|private placement|\batm\b|warrant|stock sale", txt))
    neg = bool(re.search(r"miss|cut|downgrade|lawsuit|probe|investigation|halt|delay|warns|slump|plunge", txt))
    kind = "offering" if offering else ("negative" if neg and not real else ("real" if real else ("promotional" if promo else "neutral")))
    return {"kind": kind, "promo": promo, "real": real, "offering": offering, "neg": neg, "n": len(titles)}


def verdict(row, side):
    """حكم ملوّن من العناصر الثابتة: الخبر، المالية، التخفيف."""
    news = (row.get("news") or "").lower()
    promo = bool(re.search(r"surge|soar|rocket|skyrocket|jumps|rally|moon|hype|viral", news))
    real = bool(re.search(r"earnings|revenue|guidance|contract|partnership|approval|fda|merger|acquisition|results", news))
    offering = bool(re.search(r"offering|dilut|shelf|registered direct|private placement|atm|warrant", news))
    neg = bool(re.search(r"miss|cut|downgrade|lawsuit|probe|investigation|halt|delay", news))
    strong = row.get("score") is not None and row.get("score") >= 60
    if offering or (neg and not real):
        return "red", "الحركة مربوطة بطرح أسهم أو خبر سلبي، غالباً هتتعكس"
    if real and strong:
        return "green", "خبر حقيقي وشركة ماليتها قوية، تابعه عند الفتح"
    return "yellow", "محتاج تأكيد"


def main():
    site = sys.argv[1] if len(sys.argv) > 1 else "site"
    now_et = dt.datetime.now(ET)
    state, label = session_now(now_et)
    out = {"asOf": now_et.strftime("%Y-%m-%d %H:%M") + " ET", "session": state, "sessionLabel": label,
           "source": "TradingView scanner", "stocks": [], "note": ""}
    try:
        rows = tv_scan()
    except Exception as e:
        out["note"] = "البيانات مش متاحة دلوقتي — المصدر مش بيرد"
        out["error"] = str(e)[:160]
        rows = []
    picked = []
    for r in rows:
        px = r.get("close")
        if state == "pre":
            vol = r.get("premarket_volume") or 0
            chg = r.get("premarket_change")
            last = r.get("premarket_close")
        elif state == "post":
            vol = r.get("postmarket_volume") or 0
            chg = r.get("postmarket_change")
            last = r.get("postmarket_close")
        else:
            vol, chg, last = 0, None, None
        if not vol or chg is None or not last:
            continue
        dollar = vol * (last or px or 0)
        picked.append({"t": r.get("name"), "name": r.get("description"), "price": last, "chg": chg,
                       "vol": vol, "dollar": dollar, "exchange": r.get("exchange"), "sector": r.get("sector"),
                       "regClose": px, "regChg": r.get("change")})
    picked.sort(key=lambda z: (-(z["dollar"]), -abs(z["chg"] or 0)))
    picked = picked[:TOP]
    # أرجل الحكم: الخبر، المالية، التخفيف
    scan = {}
    try:
        scan_path = os.path.join(site, "data", "api", "scan.json")
        if os.path.exists(scan_path):
            sd = json.load(open(scan_path, encoding="utf-8"))
            scan = {x.get("ticker"): x for x in sd.get("stocks", [])}
    except Exception:
        scan = {}
    for p in picked:
        titles = yahoo_news(p["t"])
        cls = classify(titles)
        fin = scan.get(p["t"])
        if fin:
            finLeg = {"k": "المالية", "status": "ok",
                      "value": "درجة %s · F %s · Z %s" % (fin.get("score", "—"), fin.get("fScore", "—"), fin.get("altmanZ", "—")),
                      "reason": ""}
            strong = (fin.get("score") or 0) >= 60
        else:
            finLeg = {"k": "المالية", "status": "na", "value": "—",
                      "reason": "السهم مش في الفحص التفصيلي المنشور، فالدرجة و F و Z مش متاحين"}
            strong = False
        newsLeg = {"k": "الخبر", "status": "ok" if titles else "na",
                   "value": {"real": "خبر حقيقي", "promotional": "دعائي", "offering": "طرح أسهم",
                             "negative": "سلبي", "neutral": "عادي"}.get(cls["kind"], "عادي") if titles else "—",
                   "reason": "" if titles else "مفيش عناوين من Yahoo دلوقتي",
                   "titles": titles[:3]}
        filings = sec_dilution(p["t"])
        if filings is None:
            dilLeg = {"k": "التخفيف (SEC)", "status": "na", "value": "—",
                      "reason": "مفتاح SEC_UA مش متاح للسكربت، فمش بنقدر نسأل SEC"}
        elif filings:
            dilLeg = {"k": "التخفيف (SEC)", "status": "warn",
                      "value": "%d إيداع طرح في 90 يوم (%s)" % (len(filings), filings[0]["form"]),
                      "reason": "", "filings": filings[:5]}
        else:
            dilLeg = {"k": "التخفيف (SEC)", "status": "ok", "value": "مفيش إيداعات طرح في 90 يوم", "reason": ""}
        if (filings or []) and not cls["real"]:
            v, why = "red", "فيه إيداع طرح في آخر 90 يوم، غالباً هتتعكس"
        elif cls["offering"] or (cls["neg"] and not cls["real"]):
            v, why = "red", "الحركة مربوطة بطرح أسهم أو خبر سلبي، غالباً هتتعكس"
        elif cls["real"] and strong:
            v, why = "green", "خبر حقيقي وشركة ماليتها قوية، تابعه عند الفتح"
        elif cls["real"]:
            v, why = "yellow", "خبر حقيقي بس المالية مش مؤكدة، محتاج تأكيد"
        else:
            v, why = "yellow", "محتاج تأكيد: مفيش خبر مادي واضح"
        p["verdict"] = v
        p["verdictWhy"] = why
        p["legs"] = [newsLeg, finLeg, dilLeg]
        p["newsKind"] = cls["kind"]
    out["stocks"] = picked
    out["count"] = len(picked)
    out.update(generated_at=bh_session.iso(dt.datetime.now(dt.timezone.utc)), dataSession=bh_session.block("US", *bh_session.current("US")))
    os.makedirs(os.path.join(site, "data", "api"), exist_ok=True)
    with open(os.path.join(site, "data", "api", "extended.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print("extended: %s · %d سهم · %s" % (state, len(picked), out["asOf"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
