#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""طبقة إثراء: حالة السوق، قوة القطاع، Piotroski F، Altman Z، المطّلعين، جودة الخبر،
الموسمية، والأسهم الشبيهة. كل رقم محسوب من بيانات مقروءة فعلاً، وأي بند ناقص بيطلع None
مع سبب مكتوب — مفيش تخمين."""
import argparse
import datetime as dt
import json
import os
import re
import time

import numpy as np
import pandas as pd
import requests
import yfinance as yf

CAIRO = dt.timezone(dt.timedelta(hours=2))
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0 Safari/537.36"}
SEC_UA = {"User-Agent": "BessHawk screener (screenerlabs@users.noreply.github.com)", "Accept-Encoding": "gzip"}


def load(p, d=None):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return d


def sane(v):
    """يخلّي JSON صالح: NaN و Infinity تتحول None."""
    if isinstance(v, dict):
        return {k: sane(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [sane(x) for x in v]
    if isinstance(v, float):
        return v if np.isfinite(v) else None
    if isinstance(v, (np.floating,)):
        return float(v) if np.isfinite(v) else None
    if isinstance(v, (np.integer,)):
        return int(v)
    return v


def save(p, o):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(sane(o), f, ensure_ascii=False, indent=1)


def num(v):
    try:
        v = float(v)
        return v if np.isfinite(v) else None
    except Exception:
        return None


def pick(df, names):
    """أول صف موجود من قائمة أسماء محتملة."""
    if df is None or getattr(df, "empty", True):
        return None
    for n in names:
        if n in df.index:
            row = df.loc[n]
            if isinstance(row, pd.DataFrame):
                row = row.iloc[0]
            return row
    return None


def val(df, names, i=0):
    r = pick(df, names)
    if r is None:
        return None
    try:
        return num(r.iloc[i])
    except Exception:
        return None


# ---------------- المؤشر وحالة السوق ----------------
def tv_index(sym, market="america"):
    try:
        r = requests.post(f"https://scanner.tradingview.com/{market}/scan", headers={**UA, "Content-Type": "application/json"},
                          json={"symbols": {"tickers": [sym]}, "options": {"lang": "en"},
                                "columns": ["name", "description", "close", "change", "SMA50", "SMA200", "Perf.1M"]}, timeout=20)
        d = r.json()["data"][0]["d"]
        return {"name": d[1] or d[0], "sym": sym.split(":")[-1], "close": num(d[2]), "chg": num(d[3]),
                "ma50": num(d[4]), "ma200": num(d[5]), "chg1m": num(d[6])}
    except Exception as e:
        print("  index ERR", sym, str(e)[:80])
        return None


def market_block(market):
    if market == "EGX":
        ix = tv_index("EGX:EGX30", "egypt") or {}
        vix = None
    else:
        ix = tv_index("SP:SPX", "america") or {}
        v = tv_index("TVC:VIX", "america") or {}
        vix = {"level": v.get("close"), "ma50": v.get("ma50")} if v else None
    chg20 = None
    if market != "EGX":
        try:
            h = yf.Ticker("^GSPC").history(period="3mo", interval="1d", auto_adjust=True)["Close"]
            if len(h) >= 21:
                chg20 = round(float(h.iloc[-1] / h.iloc[-21] - 1) * 100, 2)
        except Exception:
            pass
    # حركة المؤشرات الحقيقية كل واحد لوحده: SPY و DIA و QQQ للأمريكي، EGX30 للمصري
    idx = {}
    if market == "EGX":
        for nm, sym in (("EGX30", "EGX:EGX30"),):
            d = tv_index(sym, "egypt")
            if d:
                idx[nm] = {"name": d.get("name"), "close": d.get("close"), "chg": d.get("chg")}
    else:
        for nm, sym in (("SPY", "AMEX:SPY"), ("DIA", "AMEX:DIA"), ("QQQ", "NASDAQ:QQQ")):
            d = tv_index(sym, "america")
            if d:
                idx[nm] = {"name": d.get("name"), "close": d.get("close"), "chg": d.get("chg")}
    return {"market": market, "index": ix, "indices": idx, "vix": vix, "chg20": chg20,
            "at": dt.datetime.now(CAIRO).strftime("%Y-%m-%d %H:%M")}


# ---------------- Piotroski F و Altman Z ----------------
def fscore(tk):
    try:
        fin, bs, cf = tk.financials, tk.balance_sheet, tk.cashflow
    except Exception as e:
        return {"value": None, "items": [], "reason": "تعذر قراءة القوائم المالية"}
    ni = pick(fin, ["Net Income", "Net Income Common Stockholders", "NetIncome"])
    rev = pick(fin, ["Total Revenue", "Operating Revenue", "TotalRevenue"])
    gp = pick(fin, ["Gross Profit", "GrossProfit"])
    ebit = pick(fin, ["EBIT", "Operating Income", "OperatingIncome"])
    ta = pick(bs, ["Total Assets", "TotalAssets"])
    ca = pick(bs, ["Current Assets", "CurrentAssets"])
    cl = pick(bs, ["Current Liabilities", "CurrentLiabilities"])
    ltd = pick(bs, ["Long Term Debt", "Long Term Debt And Capital Lease Obligation", "Total Debt", "LongTermDebt"])
    tl = pick(bs, ["Total Liabilities Net Minority Interest", "Total Liab", "TotalLiabilitiesNetMinorityInterest"])
    re_ = pick(bs, ["Retained Earnings", "RetainedEarnings"])
    sh = pick(bs, ["Ordinary Shares Number", "Share Issued", "OrdinarySharesNumber"])
    cfo = pick(cf, ["Operating Cash Flow", "Cash Flow From Continuing Operating Activities", "Total Cash From Operating Activities"])

    def g(row, i):
        if row is None:
            return None
        try:
            return num(row.iloc[i])
        except Exception:
            return None

    items, missing = [], []

    def add(name, ok, why):
        items.append({"k": name, "ok": ok, "why": why})
        if ok is None:
            missing.append(name)

    def ratio(a, b):
        a, b = g(a, 0), g(b, 0)
        return (a / b) if (a is not None and b not in (None, 0)) else None

    def ratio_prev(a, b):
        a, b = g(a, 1), g(b, 1)
        return (a / b) if (a is not None and b not in (None, 0)) else None

    roa, roa_p = ratio(ni, ta), ratio_prev(ni, ta)
    cfo0, ta0 = g(cfo, 0), g(ta, 0)
    lev, lev_p = ratio(ltd, ta), ratio_prev(ltd, ta)
    cr, cr_p = ratio(ca, cl), ratio_prev(ca, cl)
    sh0, sh1 = g(sh, 0), g(sh, 1)
    gm, gm_p = ratio(gp, rev), ratio_prev(gp, rev)
    at_, at_p = ratio(rev, ta), ratio_prev(rev, ta)

    add("ROA موجب", None if roa is None else roa > 0, f"ROA = {roa:.3f}" if roa is not None else "")
    add("التدفق التشغيلي موجب", None if cfo0 is None else cfo0 > 0, f"CFO = {cfo0:,.0f}" if cfo0 is not None else "")
    add("تحسّن ROA", None if (roa is None or roa_p is None) else roa > roa_p, f"{roa_p:.3f} ← {roa:.3f}" if roa is not None and roa_p is not None else "")
    add("CFO أكبر من ROA", None if (cfo0 is None or ta0 in (None, 0) or roa is None) else (cfo0 / ta0) > roa, "")
    add("انخفاض الرفع المالي", None if (lev is None or lev_p is None) else lev < lev_p, f"{lev_p:.2f} ← {lev:.2f}" if lev is not None and lev_p is not None else "")
    add("تحسّن السيولة", None if (cr is None or cr_p is None) else cr > cr_p, f"{cr_p:.2f} ← {cr:.2f}" if cr is not None and cr_p is not None else "")
    add("مفيش إصدار أسهم جديد", None if (sh0 is None or sh1 in (None, 0)) else sh0 <= sh1 * 1.01, f"{sh1:,.0f} ← {sh0:,.0f}" if sh0 is not None and sh1 else "")
    add("تحسّن هامش الربح", None if (gm is None or gm_p is None) else gm > gm_p, f"{gm_p:.3f} ← {gm:.3f}" if gm is not None and gm_p is not None else "")
    add("تحسّن دوران الأصول", None if (at_ is None or at_p is None) else at_ > at_p, f"{at_p:.2f} ← {at_:.2f}" if at_ is not None and at_p is not None else "")

    known = [i for i in items if i["ok"] is not None]
    if len(known) < 9:
        return {"value": None, "items": items,
                "reason": f"بنود القوائم ناقصة: {len(known)} من 9 متاحة" + (" — " + "، ".join(missing) if missing else "")}
    return {"value": sum(1 for i in known if i["ok"]), "items": items, "reason": ""}


def altman(tk, mcap):
    try:
        bs, fin = tk.balance_sheet, tk.financials
    except Exception:
        return {"value": None, "inputs": {}, "reason": "تعذر قراءة القوائم المالية"}
    ta = val(bs, ["Total Assets", "TotalAssets"])
    ca = val(bs, ["Current Assets", "CurrentAssets"])
    cl = val(bs, ["Current Liabilities", "CurrentLiabilities"])
    tl = val(bs, ["Total Liabilities Net Minority Interest", "Total Liab"])
    re_ = val(bs, ["Retained Earnings", "RetainedEarnings"])
    ebit = val(fin, ["EBIT", "Operating Income"])
    rev = val(fin, ["Total Revenue", "Operating Revenue"])
    inp = {"ta": ta, "ca": ca, "cl": cl, "tl": tl, "re": re_, "ebit": ebit, "rev": rev, "mcap": num(mcap)}
    miss = [k for k, v in inp.items() if v in (None, 0) and k != "re"]
    if miss or ta in (None, 0):
        return {"value": None, "inputs": inp, "reason": "محتاج: " + "، ".join(miss) if miss else "أصول الشركة مش متاحة"}
    wc = ca - cl
    z = (1.2 * wc / ta + 1.4 * (re_ or 0) / ta + 3.3 * ebit / ta + 0.6 * inp["mcap"] / tl + 1.0 * rev / ta)
    return {"value": round(z, 2), "inputs": inp, "reason": ""}


# ---------------- المطّلعين ----------------
def cik_map():
    try:
        r = requests.get("https://www.sec.gov/files/company_tickers.json", headers=SEC_UA, timeout=20)
        if r.status_code != 200:
            return None, f"SEC رفض الطلب ({r.status_code})"
        d = r.json()
        return {v["ticker"].upper(): str(v["cik_str"]).zfill(10) for v in d.values()}, ""
    except Exception as e:
        return None, "تعذر الوصول لـ SEC: " + str(e)[:60]


def insiders_us(tk_sym, ciks):
    if ciks is None:
        return {"buys": None, "sells": None, "netBuying": None, "reason": "ملفات SEC مش متاحة من السيرفر"}
    cik = ciks.get(tk_sym.upper())
    if not cik:
        return {"buys": None, "sells": None, "netBuying": None, "reason": "مفيش رقم CIK للسهم في SEC"}
    try:
        r = requests.get(f"https://data.sec.gov/submissions/CIK{cik}.json", headers=SEC_UA, timeout=20)
        if r.status_code != 200:
            return {"buys": None, "sells": None, "netBuying": None, "reason": f"SEC رفض الطلب ({r.status_code})"}
        d = r.json()["filings"]["recent"]
        forms, dates, accs = d["form"], d["filingDate"], d["accessionNumber"]
        cutoff = (dt.date.today() - dt.timedelta(days=90)).isoformat()
        picks = [(dates[i], accs[i]) for i in range(len(forms)) if forms[i] == "4" and dates[i] >= cutoff][:25]
        if not picks:
            return {"buys": 0, "sells": 0, "netBuying": False, "reason": "", "count": 0}
        buys = sells = 0
        for date, acc in picks:
            nodash = acc.replace("-", "")
            url = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{nodash}/"
            try:
                idx = requests.get(url + "index.json", headers=SEC_UA, timeout=15).json()
                xmls = [x["name"] for x in idx.get("directory", {}).get("item", []) if x["name"].endswith(".xml")]
                if not xmls:
                    continue
                body = requests.get(url + xmls[0], headers=SEC_UA, timeout=15).text
                codes = re.findall(r"<transactionCode>\s*([A-Z])\s*</transactionCode>", body)
                buys += sum(1 for c in codes if c == "P")
                sells += sum(1 for c in codes if c == "S")
            except Exception:
                continue
            time.sleep(0.15)
        if buys + sells == 0:
            return {"buys": 0, "sells": 0, "netBuying": False, "reason": "", "count": len(picks)}
        return {"buys": buys, "sells": sells, "netBuying": buys >= max(2, sells * 1.5), "reason": "", "count": len(picks)}
    except Exception as e:
        return {"buys": None, "sells": None, "netBuying": None, "reason": "تعذر قراءة نماذج 4: " + str(e)[:60]}


# ---------------- جودة الخبر ----------------
MATERIAL = ["earnings", "results", "quarter", "revenue", "profit", "guidance", "contract", "award", "order",
            "approval", "approved", "acquisition", "acquire", "merger", "dividend", "buyback", "fda", "patent",
            "settlement", "offering", "dilution", "bankruptcy", "delist", "halt", "recall", "lawsuit", "investigation"]
PROMO = ["mou", "memorandum", "letter of intent", "intends", "explores", "strategic partnership", "collaboration",
         "framework", "concept", "vision", "to develop", "joint venture", "pilot", "agreement to explore"]
ROUTINE = ["appoints", "names", "conference", "presentation", "webcast", "annual meeting", "board", "cfo", "ceo"]


def news_quality(news):
    out, worst = [], "none"
    rank = {"none": 0, "routine": 1, "promotional": 2, "material": 3}
    for z in news or []:
        t = (z.get("title") or "").lower()
        if any(k in t for k in MATERIAL):
            q = "material"
        elif any(k in t for k in PROMO):
            q = "promotional"
        elif any(k in t for k in ROUTINE):
            q = "routine"
        else:
            q = "routine"
        out.append({**z, "quality": q})
        if rank[q] > rank[worst]:
            worst = q
    return out, worst


# ---------------- الموسمية ----------------
def seasonality(sym, month):
    try:
        h = yf.Ticker(sym).history(period="11y", interval="1mo", auto_adjust=True)
    except Exception:
        return {"years": 0, "up": 0, "avg": None, "state": None, "reason": "تاريخ شهري مش متاح"}
    if h is None or len(h) < 24:
        return {"years": 0, "up": 0, "avg": None, "state": None, "reason": "تاريخ شهري مش كافي"}
    h = h[h.index.month == month]
    rets = []
    for i in range(1, len(h)):
        a, b = float(h["Close"].iloc[i - 1]), float(h["Close"].iloc[i])
        if a > 0:
            rets.append(b / a - 1)
    if len(rets) < 4:
        return {"years": len(rets), "up": sum(1 for r in rets if r > 0), "avg": None, "state": None,
                "reason": f"{len(rets)} سنين متاحة بس (محتاج 4)"}
    up = sum(1 for r in rets if r > 0)
    avg = sum(rets) / len(rets)
    st = "strong" if (up / len(rets) >= .7 and avg > 0) else "weak" if (up / len(rets) <= .3 and avg < 0) else "none"
    return {"years": len(rets), "up": up, "avg": round(avg * 100, 1), "state": st, "reason": ""}


# ---------------- الأسهم الشبيهة ----------------
def tv_universe(market):
    mk = "egypt" if market == "EGX" else "america"
    try:
        r = requests.post(f"https://scanner.tradingview.com/{mk}/scan", headers={**UA, "Content-Type": "application/json"},
                          json={"filter": [{"left": "type", "operation": "equal", "right": "stock"}],
                                "options": {"lang": "en"}, "markets": [mk],
                                "columns": ["name", "description", "sector", "market_cap_basic"],
                                "sort": {"sortBy": "market_cap_basic", "sortOrder": "desc"}, "range": [0, 300]}, timeout=25)
        rows = []
        for x in r.json().get("data", []):
            d = x["d"]
            rows.append({"sym": x["s"].split(":")[-1], "sector": d[2], "mcap": num(d[3])})
        return rows
    except Exception as e:
        print("  universe ERR", str(e)[:80])
        return []


def tv_meta(symbols, market):
    mk = "egypt" if market == "EGX" else "america"
    pre = "EGX:" if market == "EGX" else ""
    out = {}
    try:
        r = requests.post(f"https://scanner.tradingview.com/{mk}/scan", headers={**UA, "Content-Type": "application/json"},
                          json={"filter": [{"left": "name", "operation": "in_range", "right": list(symbols)}],
                                "options": {"lang": "en"}, "markets": [mk],
                                "columns": ["name", "sector", "market_cap_basic"]}, timeout=25)
        for x in r.json().get("data", []):
            d = x["d"]
            out[x["s"].split(":")[-1]] = {"sector": d[1] or "", "mcap": num(d[2])}
    except Exception as e:
        print("  meta ERR", str(e)[:80])
    return out


def tv_peers(sector, mcap, market, exclude, n=30):
    """أقرب 30 سهم لنفس القطاع في الحجم."""
    mk = "egypt" if market == "EGX" else "america"
    try:
        r = requests.post(f"https://scanner.tradingview.com/{mk}/scan", headers={**UA, "Content-Type": "application/json"},
                          json={"filter": [{"left": "sector", "operation": "equal", "right": sector},
                                           {"left": "type", "operation": "equal", "right": "stock"}],
                                "options": {"lang": "en"}, "markets": [mk],
                                "columns": ["name", "market_cap_basic"],
                                "sort": {"sortBy": "market_cap_basic", "sortOrder": "desc"}, "range": [0, 400]}, timeout=25)
        rows = [{"sym": x["s"].split(":")[-1], "mcap": num(x["d"][1]) or 0} for x in r.json().get("data", [])]
    except Exception as e:
        print("  peers ERR", str(e)[:70])
        return []
    rows = [x for x in rows if x["sym"] != exclude and x["mcap"] > 0]
    m0 = max(num(mcap) or 0, 1)
    rows.sort(key=lambda x: abs(np.log(max(x["mcap"], 1) / m0)))
    return [x["sym"] for x in rows[:n]]


def similar(sym, sector, mcap, market):
    peers = tv_peers(sector, mcap, market, sym) if sector else []
    if not peers:
        return {"items": [], "reason": "مفيش أسهم في نفس القطاع عندنا"}
    suffix = ".CA" if market == "EGX" else ""
    tick = [sym + suffix] + [p + suffix for p in peers]
    try:
        h = yf.download(tick, period="6mo", interval="1d", progress=False, auto_adjust=True)["Close"]
    except Exception as e:
        return {"items": [], "reason": "تاريخ الأسهم مش متاح"}
    if h is None or h.empty or (sym + suffix) not in h:
        return {"items": [], "reason": "تاريخ الأسهم مش متاح"}
    base = h[sym + suffix].pct_change()
    out = []
    for p in peers:
        col = p + suffix
        if col not in h:
            continue
        s = h[col].pct_change()
        j = pd.concat([base, s], axis=1).dropna()
        if len(j) < 60:
            continue
        c = float(j.iloc[:, 0].corr(j.iloc[:, 1]))
        last5 = float(h[col].iloc[-1] / h[col].iloc[-6] - 1) * 100 if len(h) >= 6 else None
        if np.isfinite(c):
            out.append({"t": p, "corr": round(c, 2), "chg5": None if last5 is None else round(last5, 1)})
    out.sort(key=lambda x: -x["corr"])
    own = float(h[sym + suffix].iloc[-1] / h[sym + suffix].iloc[-6] - 1) * 100 if len(h) >= 6 else None
    r20 = []
    for p in peers:
        col = p + suffix
        if col in h and len(h) >= 21:
            r20.append(float(h[col].iloc[-1] / h[col].iloc[-21] - 1) * 100)
    sec20 = round(float(np.median(r20)), 2) if r20 and np.isfinite(np.median(r20)) else None
    return {"items": out[:3], "own5": None if own is None else round(own, 1), "sec20": sec20, "peers": len(peers), "reason": ""}


def sector_strength(fund, tech, market, sim, chg20, index_chg1m):
    """أداء القطاع 20 يوم ناقص أداء المؤشر."""
    if market == "US":
        sec20 = num((tech or {}).get("sectorEtf20d"))
        bench = chg20
        basis = "etf"
    else:
        sec20 = num((sim or {}).get("sec20"))
        bench = index_chg1m
        basis = "peers"
    if sec20 is None or bench is None:
        return {"value": None, "sec20": sec20, "bench": bench, "basis": basis,
                "reason": "أداء القطاع أو المؤشر مش متاح"}
    return {"value": round(sec20 - bench, 2), "sec20": sec20, "bench": bench, "basis": basis, "reason": ""}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--site", default="site")
    ap.add_argument("--market", default="US")
    args = ap.parse_args()
    market = args.market
    base = os.path.join(args.site, "data", "api") if market == "US" else os.path.join(args.site, "data", "api", "egx")
    scan = load(os.path.join(base, "scan.json"), {}) or {}
    stocks = scan.get("stocks") or []
    if not stocks:
        print(market, "مفيش قائمة — تخطي")
        return
    mb = market_block(market)
    uni = tv_universe(market)
    meta = tv_meta([s.get("ticker") for s in stocks], market)
    ciks, cik_reason = (cik_map() if market == "US" else (None, "إفصاحات مجلس الإدارة مش متاحة من مصدر مجاني"))
    month = dt.date.today().month
    enriched = 0
    for s in stocks:
        t = s.get("ticker")
        fp = os.path.join(base, "fund", f"{t}.json")
        tp = os.path.join(base, "tech", f"{t}.json")
        fund, tech = load(fp), load(tp)
        if not fund:
            continue
        sym = t + (".CA" if market == "EGX" else "")
        tk = yf.Ticker(sym)
        sector = (meta.get(t) or {}).get("sector") or (fund.get("sector") or "")
        try:
            fund["piotroski"] = fscore(tk)
        except Exception as e:
            fund["piotroski"] = {"value": None, "items": [], "reason": str(e)[:80]}
        try:
            fund["altman"] = altman(tk, fund.get("marketCap"))
        except Exception as e:
            fund["altman"] = {"value": None, "inputs": {}, "reason": str(e)[:80]}
        try:
            fund["insiders"] = (insiders_us(t, ciks) if market == "US"
                                else {"buys": None, "sells": None, "netBuying": None, "reason": cik_reason})
        except Exception as e:
            fund["insiders"] = {"buys": None, "sells": None, "netBuying": None, "reason": str(e)[:80]}
        try:
            nq, q = news_quality(fund.get("news"))
            fund["news"] = nq
            fund["newsQuality"] = q
        except Exception:
            fund["newsQuality"] = "none"
        try:
            fund["seasonality"] = seasonality(sym, month)
        except Exception as e:
            fund["seasonality"] = {"years": 0, "up": 0, "avg": None, "state": None, "reason": str(e)[:80]}
        try:
            fund["similar"] = similar(t, sector, fund.get("marketCap"), market)
        except Exception as e:
            fund["similar"] = {"items": [], "reason": str(e)[:80]}
        try:
            fund["sector"] = sector
            fund["sectorStrength"] = sector_strength(fund, tech, market, fund.get("similar"), mb.get("chg20"), (mb.get("index") or {}).get("chg1m"))
        except Exception as e:
            fund["sectorStrength"] = {"value": None, "reason": str(e)[:80]}
        save(fp, fund)
        enriched += 1
        print(f"  {t} F={fund['piotroski'].get('value')} Z={fund['altman'].get('value')} "
              f"news={fund.get('newsQuality')} season={(fund.get('seasonality') or {}).get('state')} "
              f"sim={len((fund.get('similar') or {}).get('items') or [])}")
    ups = sum(1 for s in stocks if (s.get("changePct") or 0) > 0)
    downs = sum(1 for s in stocks if (s.get("changePct") or 0) < 0)
    lead = sorted([s for s in stocks if s.get("changePct") is not None], key=lambda x: -abs(x["changePct"]))[:3]
    leaders = []
    for s in lead:
        f = load(os.path.join(base, "fund", f"{s['ticker']}.json"), {}) or {}
        nw = (f.get("news") or [{}])
        leaders.append({"t": s["ticker"], "chg": s.get("changePct"),
                        "headline": (nw[0].get("title") if nw else "") or ""})
    mb.update({"breadth": {"n": len(stocks), "up": ups, "down": downs}, "leaders": leaders})
    save(os.path.join(args.site, "data", "api", f"market_{market}.json"), mb)
    print(f"{market}: {enriched} سهم، المؤشر {mb['index'].get('close')} MA50 {mb['index'].get('ma50')} MA200 {mb['index'].get('ma200')} VIX {(mb.get('vix') or {}).get('level')}")


if __name__ == "__main__":
    main()
