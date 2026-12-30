#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
سكرينر الأسهم الأمريكية — النسخة 2
===================================
فحص أسهم NYSE و NASDAQ فقط، داخل نطاق سعر وحجم نسبي، ثم تحليل مالي وأخبار ودعوم ومقاومات.
المصدر: Yahoo Finance عبر yfinance. لا يحتاج مفتاح API.

التشغيل:
    python us_screener.py --mode quick --site site
    python us_screener.py --mode full  --site site
    python us_screener.py --mode full --site site --ticker AAPL   (تحليل سهم واحد)

تنبيه: أداة فحص وتصفية فقط، وليست توصية بالشراء أو البيع.
"""

import argparse
import datetime as dt
import json
import time
import math
import re
import os
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import yfinance as yf

import bh_regime
import bh_session
import econ_calendar
import bh_yahoo as _bh_yahoo

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

ET = ZoneInfo("America/New_York")

CONFIG = {
    "MIN_PRICE": 2.0,        # قاعدة المستخدم: السعر ≥ 2 دولار — مفيش سقف سعري
    "TOP_N": 1200,           # مفيش سقف: بننشر كل سهم مطابق لقاعدته (300 كان حد أدنى)
    "DEEP_N": 12,            # عدد الأسهم ذات التحليل الكامل
    "MIN_REL_VOLUME": 0.0,   # مفيش شرط حجم نسبي في الخادم (الصفحة بتفلتر بنفسها)
    "LONG_SCORE": 65,
    "SHORT_SCORE": 35,
    "MIN_DOLLAR_VOLUME": 5_000_000,   # متوسط حجم التداول بالدولار على 20 جلسة
    "NEWS_DAYS": 3,
    # الورق: مخاطرة ثابتة لكل سهم، وسقف لعدد المراكز، وتكاليف معلنة
    "BOOK_CAPITAL": 1000.0, "RISK_PER_NAME": 50.0, "MAX_OPEN_ALLA": 2, "MAX_POS_PCT": 0.5,
    "STOP_FLOOR_PCT": 0.02,
    # IBKR Tiered cash: 0.0035/share with a 0.35 minimum per order, charged on entry and exit; 10 bps slippage each side
    "COMMISSION_PER_SHARE": 0.0035, "COMMISSION_MIN": 0.35, "SLIPPAGE_BPS": 10,
    "COST_NOTE": ("IBKR Tiered: 0.0035 a share with a 0.35 minimum an order, charged on entry and exit, plus 10 bps of "
                  "slippage each side. On a 500 dollar position that is about 0.35% of the position, dominated by the order minimum; "
                  "it falls to about 0.15% at 2,000 dollars a position. The cost is charged in the paper books, not estimated here"),
    "LEVELS_PER_SIDE": 3,
    "WORKERS": 4,
    "UNIVERSE_SIZE": 1500,  # حجم بركة المرشحين قبل الترتيب بحجم الدولار
    "CLAUDE_MODEL": os.environ.get("CLAUDE_MODEL", "claude-sonnet-5-5"),
}

ALLOWED_EXCHANGES = {"NYQ", "NMS", "NGM", "NCM", "ASE"}   # NYSE و NASDAQ
# أي اسم فيه إشارة إلى ETF أو ETN أو warrant أو right أو unit أو OTC → مستبعد.
# كلمة كاملة بس: "unit" كجزء من كلمة كانت بتشيل United (UNH وUPS وUAL)، و"etf" كانت بتشيل Netflix.
BAD_NAME = re.compile(r"(?<![a-z0-9])(?:etfs?|e\.t\.f|etns?|warrants?|rights?|units?|funds?|index|notes due|"
                      r"preferred|depositary|adrs?|otc)(?![a-z0-9])")
TRUST_NAME = re.compile(r"(?<![a-z0-9])trusts?(?![a-z0-9])")


def num(x):
    try:
        if x is None:
            return None
        v = float(x)
        return None if (math.isnan(v) or math.isinf(v)) else v
    except (TypeError, ValueError):
        return None


def r2(x, d=2):
    v = num(x)
    return None if v is None else round(v, d)


def log(msg):
    print(f"[{dt.datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


# ============================================================
# 1) اختيار الأسهم
# ============================================================
def _screen_call(query, size, **kw):
    for key in ("size", "count"):
        try:
            return yf.screen(query, **{key: size}, **kw)
        except TypeError:
            continue
    return yf.screen(query, **kw)


def fetch_universe(cfg):
    """أسهم أمريكية من NYSE/NASDAQ فوق الحد السعري، ببركة كبيرة من المرشحين."""
    quotes = {}
    try:
        from yfinance import EquityQuery as EQ
        q = EQ("and", [
            EQ("eq", ["region", "us"]),
            EQ("gte", ["intradayprice", cfg["MIN_PRICE"]]),
            # متوسط 3 شهور مش حجم النهارده: حجم أول دقايق بعد الفتح كان بيطلّع 429 سهم بدل 1,200
            EQ("gt", ["avgdailyvol3m", 100000]),
        ])
        want = int(cfg["UNIVERSE_SIZE"])
        got = 0
        while got < want:
            page = min(250, want - got)
            try:
                res = _screen_call(q, page, offset=got, sortField="avgdailyvol3m", sortAsc=False)
            except TypeError:
                res = _screen_call(q, page, sortField="avgdailyvol3m", sortAsc=False)
            qs = (res or {}).get("quotes", [])
            if not qs:
                break
            before = len(quotes)
            for qt in qs:
                if qt.get("symbol"):
                    quotes[qt["symbol"]] = qt
            got += len(qs)
            if len(quotes) == before:
                break
        log(f"الاستعلام أعاد {len(quotes)} سهم مرشح")
    except Exception as e:
        log(f"تعذر الاستعلام المخصص ({e})")

    if len(quotes) < 40:
        for name in ("most_actives", "day_gainers", "day_losers", "small_cap_gainers"):
            try:
                res = _screen_call(name, 100)
                for qt in (res or {}).get("quotes", []):
                    quotes.setdefault(qt.get("symbol"), qt)
            except Exception as e:
                log(f"تعذر جلب قائمة {name}: {e}")
    return list(quotes.values())


def avg_dollar_20(quotes, cfg):
    """متوسط حجم التداول بالدولار على آخر 20 جلسة لكل مرشح — القاعدة اللي المستخدم طلبها."""
    syms = [q.get("symbol") for q in quotes if q.get("symbol")]
    out = {}
    if not syms:
        return out
    step = 150
    for i in range(0, len(syms), step):
        chunk = syms[i:i + step]
        try:
            df = yf_retry(lambda: yf.download(chunk, period="2mo", interval="1d", progress=False,
                                              auto_adjust=False, threads=True, group_by="column"),
                          what="حجم التداول")
            if df is None or len(df) == 0:
                continue
            vol = df["Volume"] if "Volume" in df.columns.get_level_values(0) else None
            if vol is None:
                continue
            if hasattr(vol, "columns"):
                cols = list(vol.columns)
                for sym in cols:
                    ser = vol[sym].dropna()
                    if len(ser) < 5:
                        continue
                    out[sym] = float(ser.tail(20).mean())
            else:
                ser = vol.dropna()
                if len(ser) >= 5 and len(chunk) == 1:
                    out[chunk[0]] = float(ser.tail(20).mean())
        except Exception as e:
            log(f"تعذر حساب متوسط الحجم لمجموعة ({len(chunk)} سهم): {e}")
        log(f"  متوسط الحجم: {min(i + step, len(syms))}/{len(syms)}")
    return out


def is_plain_equity(q):
    """يرفض ETF و ETN و warrants و rights و units و OTC."""
    if (q.get("quoteType") or "EQUITY").upper() != "EQUITY":
        return False
    if (q.get("exchange") or "").upper() not in ALLOWED_EXCHANGES:
        return False
    sym = (q.get("symbol") or "").upper()
    if not sym or len(sym) > 5:
        return False
    if any(ch in sym for ch in ".-^="):
        return False
    name = (q.get("longName") or q.get("shortName") or "").lower()
    if BAD_NAME.search(name):
        return False
    # Trust ممكن يكون شركة (Digital Realty وNorthern Trust) أو وعاء دهب/فضة، وياهو بيسمّي الاتنين EQUITY.
    # الشركة بس اللي ليها توقعات أرباح.
    return not TRUST_NAME.search(name) or num(q.get("epsForward")) is not None


def build_table(quotes, cfg, avgvol20=None):
    """قاعدة المستخدم: السعر ≥ 2$ ومتوسط حجم الدولار على 20 جلسة ≥ 5 مليون، والترتيب بحجم الدولار."""
    avgvol20 = avgvol20 or {}
    rows = []
    for q in quotes:
        if not is_plain_equity(q):
            continue
        price = num(q.get("regularMarketPrice"))
        vol = max(num(q.get("regularMarketVolume")) or 0, 0)     # لسه ما اتداولش النهارده = صفر، مش سبب لاستبعاده
        avg = num(q.get("averageDailyVolume3Month")) or num(q.get("averageDailyVolume10Day"))
        mcap = num(q.get("marketCap"))
        if price is None or price < cfg["MIN_PRICE"]:
            continue
        v20 = num(avgvol20.get(q.get("symbol")))
        basis = "20d"
        if not v20:
            v20 = avg
            basis = "avg3m"
        if not v20 or v20 <= 0:
            continue
        dollar20 = price * v20
        if dollar20 < cfg.get("MIN_DOLLAR_VOLUME", 0):
            continue
        rel = (vol / avg) if avg else None
        rows.append({
            "t": q.get("symbol").upper(),
            "name": q.get("longName") or q.get("shortName") or q.get("symbol"),
            "price": r2(price), "chg": r2(q.get("regularMarketChangePercent")),
            "vol": int(vol), "avg": int(v20), "rel": r2(rel),
            "hi": r2(q.get("regularMarketDayHigh")), "lo": r2(q.get("regularMarketDayLow")),
            "mcap": mcap, "dollar": dollar20, "dollarBasis": basis,
            "dollarToday": price * vol,
            # جلسة السعر والنسبة من وقت السعر عند Yahoo نفسه، مش من ساعة التشغيل
            "priceAt": num(q.get("regularMarketTime")),
        })
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    df = df.drop_duplicates("t")
    df = df.sort_values(["dollar", "vol"], ascending=False)
    total = len(df)
    out = df.head(int(cfg["TOP_N"])).reset_index(drop=True)
    out.attrs["universe_total"] = total
    return out


def pct_rank(vals, v):
    """نفس دالة الصفحة بالحرف: متوسط رتبة مئوية."""
    a = [z for z in vals if z is not None]
    if v is None or len(a) < 5:
        return None
    return (sum(1 for z in a if z < v) + (sum(1 for z in a if z == v) + 1) / 2) / len(a)


def one_year_stats(sym):
    """شموع سنة: أعلى 52 أسبوع و ATR14."""
    try:
        h = yf.Ticker(sym).history(period="1y", auto_adjust=False)
        if h is None or len(h) < 20:
            return None
        highs = [float(x) for x in h["High"].tolist()]
        lows = [float(x) for x in h["Low"].tolist()]
        closes = [float(x) for x in h["Close"].tolist()]
        trs = []
        for i in range(len(closes)):
            pc = closes[i - 1] if i > 0 else closes[i]
            trs.append(max(highs[i] - lows[i], abs(highs[i] - pc), abs(lows[i] - pc)))
        atr = sum(trs[-14:]) / min(14, len(trs))
        ma50 = sum(closes[-50:]) / len(closes[-50:]) if len(closes) >= 50 else None
        ma200 = sum(closes[-200:]) / len(closes[-200:]) if len(closes) >= 200 else None
        last = closes[-1]
        above = None
        if ma50 is not None and ma200 is not None:
            above = int(last > ma50) + int(last > ma200)
        bars = []
        for i in range(len(closes)):
            o_, c_, v_ = float(h["Open"].iloc[i]), closes[i], float(h["Volume"].iloc[i])
            if any(math.isnan(z) or math.isinf(z) for z in (o_, highs[i], lows[i], c_)):
                continue
            bars.append([str(h.index[i])[:10], o_, highs[i], lows[i], c_, (None if math.isnan(v_) else v_)])
        return {"high52": max(highs[-252:]), "low52": min(lows[-252:]), "atr": atr, "above": above, "bars": bars[-260:]}
    except Exception:
        return None


EARN_DATES = {}


def next_earnings_date(info):
    """تاريخ النتايج الجاية من نفس info اللي الدرجة بتستخدمه — من غير أي طلب زيادة للمصدر.
    بيرجع None لو المصدر ماعندهوش تاريخ، أو لو التاريخ اللي عنده فات خلاص (يبقى مش «جاي»)."""
    try:
        ts = None
        for k in ("earningsTimestampStart", "earningsTimestamp"):
            v = (info or {}).get(k)
            if isinstance(v, (int, float)) and v > 0:
                ts = v
                break
        if ts is None:
            return None
        d = dt.datetime.fromtimestamp(ts, dt.timezone.utc).astimezone(ET).date()
        if d < dt.datetime.now(ET).date():
            return None
        return d.isoformat()
    except Exception:
        return None


def light_score(sym, above=None):
    """الدرجة المالية من نفس بنود الصفحة، بدون الأخبار ولا الـ SEC."""
    try:
        # الأساسيات: محاولة واحدة سريعة. مفيش انتظار طويل هنا — السهم اللي ملهوش
        # بيانات مالية بيتشال من قايمة التقييم بدل ما يعلّق الفحص كله.
        info = yf.Ticker(sym).info or {}
    except Exception:
        return None
    try:
        EARN_DATES[str(sym).upper()] = next_earnings_date(info)
    except Exception:
        pass
    m = {
        "pm": num(info.get("profitMargins")), "rg": num(info.get("revenueGrowth")),
        "eg": num(info.get("earningsGrowth")),
        "de": (num(info.get("debtToEquity")) / 100.0) if num(info.get("debtToEquity")) is not None else None,
        "cr": num(info.get("currentRatio")), "fcf": num(info.get("freeCashflow")),
        "ocf": num(info.get("operatingCashflow")),
        "pe": num(info.get("trailingPE")), "pb": num(info.get("priceToBook")),
        "roe": num(info.get("returnOnEquity")), "cash": num(info.get("totalCash")),
        "egFwd": num(info.get("earningsQuarterlyGrowth")) if num(info.get("earningsGrowth")) is None else None,
        "rec": num(info.get("recommendationMean")),
        "above": above, "rsSpy": None,
    }
    fwd, trl = num(info.get("forwardEps")), num(info.get("trailingEps"))
    if m["egFwd"] is None and fwd is not None and trl not in (None, 0) and trl > 0:
        m["egFwd"] = fwd / trl - 1
    core = [m.get(k) for k in ("pm", "rg", "eg", "de", "cr", "fcf", "ocf")]
    if all(v is None for v in core):
        log(f"  {sym}: مفيش بيانات مالية من المصدر — مش هيتدرّج")
        return None
    sc, _items, _got, _tot = score_metrics(m)
    return sc, m


SEC_TICKERS = {}


def sec_cik(sym):
    """CIK من ملف SEC الرسمي (مرة واحدة في الجلسة)."""
    global SEC_TICKERS
    if not SEC_TICKERS:
        try:
            req = urllib.request.Request("https://www.sec.gov/files/company_tickers.json",
                                         headers={"User-Agent": SEC_UA_HEADER})
            data = json.load(urllib.request.urlopen(req, timeout=25))
            SEC_TICKERS = {v["ticker"].upper(): int(v["cik_str"]) for v in data.values()}
        except Exception as e:
            log(f"  تعذر تحميل قائمة CIK من SEC: {e}")
            return None
    return SEC_TICKERS.get(sym.upper())


def _days_between(a, b):
    try:
        import datetime as _dt
        return (_dt.date.fromisoformat(str(b)[:10]) - _dt.date.fromisoformat(str(a)[:10])).days
    except Exception:
        return None


SEC_ANNUAL_FORMS = ("10-K", "10-K/A", "10-KT", "20-F", "20-F/A", "40-F", "40-F/A")
SEC_MAX_AGE_DAYS = 550         # نفس حد bh-rules.js: سنة مالية أقدم من كده = مش متاح
SEC_REV = [("us-gaap", "Revenues"), ("us-gaap", "RevenueFromContractWithCustomerExcludingAssessedTax"),
           ("us-gaap", "SalesRevenueNet"), ("us-gaap", "RevenueFromContractWithCustomerIncludingAssessedTax"),
           ("ifrs-full", "Revenue"), ("ifrs-full", "RevenueFromContractsWithCustomers"),
           ("us-gaap", "RegulatedAndUnregulatedOperatingRevenue"), ("us-gaap", "RevenuesNetOfInterestExpense")]
SEC_DEPOSITS = [("us-gaap", "Deposits")]          # ودايع عملاء = بنك
SEC_NET_INTEREST = [("us-gaap", "InterestIncomeExpenseNet")]
SEC_NONINTEREST = [("us-gaap", "NoninterestIncome")]
# شركات كتير بطّلت NetIncomeLoss (CF من 2012، VTR من 2011): نصيب المساهمين الأول، وبعده الربح الكلي
SEC_NI = [("us-gaap", "NetIncomeLoss"), ("us-gaap", "NetIncomeLossAvailableToCommonStockholdersBasic"),
          ("us-gaap", "ProfitLoss"), ("ifrs-full", "ProfitLoss")]
SEC_OCF = [("us-gaap", "NetCashProvidedByUsedInOperatingActivities"),
           ("ifrs-full", "CashFlowsFromUsedInOperatingActivities")]
SEC_CAPEX = [("us-gaap", "PaymentsToAcquirePropertyPlantAndEquipment"),
             ("ifrs-full", "PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities")]
SEC_EQUITY = [("us-gaap", "StockholdersEquity"), ("ifrs-full", "Equity")]
SEC_CUR_ASSETS = [("us-gaap", "AssetsCurrent"), ("ifrs-full", "CurrentAssets")]
SEC_CUR_LIAB = [("us-gaap", "LiabilitiesCurrent"), ("ifrs-full", "CurrentLiabilities")]
SEC_LIAB = [("us-gaap", "Liabilities"), ("ifrs-full", "Liabilities")]
SEC_CASH = [("us-gaap", "CashAndCashEquivalentsAtCarryingValue"),
            ("us-gaap", "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"),
            ("ifrs-full", "CashAndCashEquivalents")]


def _fact_series(facts, tags, annual, today):
    """{نهاية الفترة: القيمة} من الوسم اللي آخر فترة فيه هي الأحدث، من التقارير السنوية بس.

    الشركات بتغيّر الوسم مع السنين (META بطّلت Revenues بعد 2017)، فأول وسم موجود مش بالضرورة الحالي.
    annual=True: فترات 350–380 يوم بس، عشان ربع منشور في نفس الـ10-K ما يتاخدش على إنه السنة.
    نفس الفترة منشورة أكتر من مرة = آخر تقديم. آخر فترة أقدم من الحد = مفيش بيانات.
    """
    best = {}
    for ns, tag in tags:
        got = {}
        for r in ((facts.get(ns, {}).get(tag) or {}).get("units") or {}).get("USD") or []:
            if r.get("form") not in SEC_ANNUAL_FORMS or r.get("val") is None or not r.get("end"):
                continue
            if annual:
                d = _days_between(r.get("start"), r["end"])
                if d is None or not 350 <= d <= 380:
                    continue
            filed = r.get("filed") or ""
            if r["end"] not in got or filed >= got[r["end"]][0]:
                got[r["end"]] = (filed, float(r["val"]))
        if got and (not best or max(got) > max(best)):
            best = got
    if not best or (_days_between(max(best), today.isoformat()) or 0) > SEC_MAX_AGE_DAYS:
        return {}
    return {end: v for end, (_f, v) in best.items()}


def _yearly_growth(series):
    """نمو آخر سنة على السنة اللي قبلها بالظبط. سنة ناقصة في النص = مفيش رقم."""
    if not series:
        return None
    last = max(series)
    prev = [e for e in series if 350 <= (_days_between(e, last) or 0) <= 380]
    base = series[max(prev)] if prev else None
    return series[last] / base - 1 if base and base > 0 else None


def fundamentals_from_facts(facts, today=None):
    """الأرقام من companyfacts بالحرف. أي نسبة: البسط والمقام من نفس الفترة، وإلا الرقم مش موجود."""
    today = today or dt.datetime.now(dt.timezone.utc).date()
    get = lambda tags, annual: _fact_series(facts, tags, annual, today)
    # البنوك: وسم «إيرادات من عقود العملاء» جزء من الإيراد بس (من غير الفوايد)، فالربح كان بيطلع أكبر منه (COLB 311%)
    bank = bool(get(SEC_DEPOSITS, False))
    rev = get([t for t in SEC_REV if not (bank and "FromContract" in t[1])], True)
    if bank and not rev:                                # إيراد البنك = صافي الفوايد + الدخل من غير الفوايد
        nii, other = get(SEC_NET_INTEREST, True), get(SEC_NONINTEREST, True)
        rev = {e: nii[e] + other[e] for e in set(nii) & set(other)}
    ni, ocf, capex = (get(t, True) for t in (SEC_NI, SEC_OCF, SEC_CAPEX))
    eq, ca, cl, liab, cash = (get(t, False) for t in (SEC_EQUITY, SEC_CUR_ASSETS, SEC_CUR_LIAB, SEC_LIAB, SEC_CASH))
    last = lambda x: x[max(x)] if x else None
    out = {}
    both = max(set(rev) & set(ni), default=None)        # آخر سنة منشور فيها الاتنين
    if both and rev[both] and (_days_between(both, today.isoformat()) or 0) <= SEC_MAX_AGE_DAYS:
        out["pm"] = ni[both] / rev[both]
    for k, v in (("ni", last(ni)), ("eq", last(eq) or None), ("liab", last(liab)), ("cash", last(cash)),
                 ("rg", _yearly_growth(rev)), ("eg", _yearly_growth(ni))):
        if v is not None:
            out[k] = v
    shares = [r for r in ((facts.get("dei", {}).get("EntityCommonStockSharesOutstanding") or {}).get("units") or {}).get("shares") or []
              if r.get("val") and r.get("end")]
    if shares:
        out["shares"] = float(max(shares, key=lambda r: (r["end"], r.get("filed") or ""))["val"])
    if ca and cl and ca[max(ca)] and cl.get(max(ca)):
        out["cr"] = ca[max(ca)] / cl[max(ca)]
    if ocf:
        out["ocf"] = last(ocf)
        out["fcf"] = last(ocf) - capex.get(max(ocf), 0.0)
    return out or None


def sec_facts(sym):
    """companyfacts الخام من SEC، أو None."""
    cik = sec_cik(sym)
    if not cik:
        return None
    try:
        req = urllib.request.Request("https://data.sec.gov/api/xbrl/companyfacts/CIK%010d.json" % cik,
                                     headers={"User-Agent": SEC_UA_HEADER})
        return json.load(urllib.request.urlopen(req, timeout=30)).get("facts", {})
    except Exception:
        return None


def sec_fundamentals(sym):
    """الأرقام اللي نقدر نستخرجها بالحرف من XBRL بتاع 20-F/10-K — بدون أي تخمين."""
    facts = sec_facts(sym)
    return fundamentals_from_facts(facts) if facts else None


def rules_bridge(stocks, spy20d, top_n=12):
    """يشغّل bh-rules.js نفسه (نفس الملف اللي في الصفحة) عبر node، ويرجّع النتيجة."""
    import subprocess, tempfile
    here = os.path.dirname(os.path.abspath(__file__))
    script = os.path.join(here, "rules_bridge.js")
    if not os.path.exists(script):
        return None
    try:
        def _clean(o):
            if isinstance(o, dict):
                return {k: _clean(v) for k, v in o.items()}
            if isinstance(o, (list, tuple)):
                return [_clean(v) for v in o]
            if isinstance(o, float) and (math.isnan(o) or math.isinf(o)):
                return None
            return o
        payload = json.dumps({"spy20d": spy20d, "stocks": _clean(stocks), "top": top_n}, allow_nan=False)
        p = subprocess.run(["node", script], input=payload,
                           capture_output=True, text=True, timeout=600)
        if p.returncode != 0:
            log(f"  rules_bridge فشل: {(p.stderr or '')[:200]}")
            return None
        return json.loads(p.stdout)
    except Exception as e:
        log(f"  rules_bridge استثناء: {e}")
        return None


def _sec_metrics(f, price, above):
    """أرقام الملف المالي من XBRL: النسب اللي الكارت بيعرضها، من نفس المصدر اللي منه الدرجة.
    مفيش أي رقم بيتحسب من بره الملف — اللي مش موجود في XBRL بيفضل None."""
    ni, eq, liab = f.get("ni"), f.get("eq"), f.get("liab")
    shares, px = f.get("shares"), num(price)
    mcap = (px * shares) if (px and shares) else None
    def _div(a, b):
        try:
            if a is None or b in (None, 0):
                return None
            return a / b
        except Exception:
            return None
    roe = _div(ni, eq) if (eq and eq > 0) else None
    de = _div(liab, eq) if (eq and eq > 0) else None
    pe = _div(mcap, ni) if (mcap and ni and ni > 0) else None
    pb = _div(mcap, eq) if (mcap and eq and eq > 0) else None
    # de/eg للعرض بس: مدخلات الدرجة المالية تفضل زي ما كانت (de وeg = None) عشان
    # التقدير ما يتغيرش في فترة التجميد — كانت بترفع/تنزّل fin لـ1,018 سهم من 1,167.
    return {"pm": f.get("pm"), "rg": f.get("rg"), "eg": None, "de": None, "cr": f.get("cr"),
            "fcf": f.get("fcf"), "ocf": f.get("ocf"), "egFwd": None, "rec": None,
            "pe": pe, "pb": pb, "roe": roe, "cash": f.get("cash"),
            "deDisp": de, "egDisp": f.get("eg"),
            "above": above, "rsSpy": None}


SCORE_INPUT_KEYS = ("pm", "rg", "eg", "de", "cr", "fcf", "ocf", "egFwd", "rec")


def _facts_count(m):
    """عدد مدخلات الدرجة المالية اللي كانت موجودة فعلاً في نفس القاموس اللي الدرجة اتحسبت منه.

    الفكرة: لو التغطية اتغيّرت بين جلسة وجلسة، الرقم ده بيتغيّر — فمقارنة العائد بعد 20 جلسة
    تقدر تفصل الأسهم اللي تغطيتها ثابتة وتقيس عليها وحدها.
    """
    return sum(1 for k in SCORE_INPUT_KEYS if (m or {}).get(k) is not None)


MA_RULE = {"minPrice": 2.0, "minDollar20": 150e6, "minRel": 1.0, "minAbsChg": 3.0,
           # حجم الصفقة: 25$ خسارة عند الستوب وبحد 500$، متقرب لأعلى سهم صحيح. أقل من 100$ = الستوب بعيد،
           # والتقريب لو وصّل الخسارة لأكتر من 50$ أو الصفقة لأكتر من 1000$ = مفيش خطة (نفس BHMA.RULES)
           "maxLoss": 25.0, "size": 500.0, "minPos": 100.0, "hardLoss": 50.0, "hardSize": 1000.0,
           # الهدف: أقرب مقاومة معتبرة (levels.dR) لو مكسبها بين 50$ و100$. أبعد من كده أو مفيش = مكسب 50$، وقبل الـ50$ = مفيش خطة
           "gain": 50.0, "gainMax": 100.0}


def _ma_candidate(r):
    """نفس شروط «الأكثر نشاطاً» اللي في الصفحة (BHMA.RULES) — عرض بس.

    بيدخل بس عشان المستويات تتنشر لأسهم الكارت ده كمان. مش بيدخل التقدير ولا الخطة ولا الدرجة.
    """
    px = num(r.get("price"))
    # الأكبر من متوسط 20 جلسة وقيمة الجلسة نفسها، زي BHMA.dollarMax
    dv = max((v for v in (num(r.get("dollar")), num(r.get("dollarToday"))) if v is not None), default=None)
    rel = num(r.get("rel"))
    ch = abs(num(r.get("chg")) or 0.0)
    return bool(px is not None and px >= MA_RULE["minPrice"]
                and dv is not None and dv >= MA_RULE["minDollar20"]
                and rel is not None and rel >= MA_RULE["minRel"]
                and ch >= MA_RULE["minAbsChg"])


def _plan_size(price, dist, cfg, max_loss=None):
    """حجم الصفقة: سقف نص الكتاب (صفقتين بالكتير)، بأسهم كسرية زي IBKR، والتكلفة التقديرية رايح جاي.
    max_loss («الأكثر نشاطاً» بس): العدد على خسارة الرقم ده عند الستوب، والسقف MA_RULE["size"]، ومتقرب لأعلى سهم صحيح."""
    if not (price and dist):
        return None
    sh, by = round(cfg["MAX_POS_PCT"] * cfg["BOOK_CAPITAL"] / price, 4), "cap"
    if max_loss:
        cap, risk = MA_RULE["size"] / price, max_loss / dist
        sh, by = math.ceil(min(cap, risk) - 1e-6), "risk" if risk < cap else "cap"
    pos = round(sh * price, 2)
    cost = 2 * max(cfg["COMMISSION_MIN"], cfg["COMMISSION_PER_SHARE"] * sh) + pos * (2 * cfg["SLIPPAGE_BPS"] / 10000.0)
    return {"shares": sh, "risk": round(sh * dist, 2), "capital": pos, "by": by, "maxOpen": cfg["MAX_OPEN_ALLA"],
            "est_round_trip_cost": round(cost, 2), "est_cost_pct": round(cost / pos * 100, 2) if pos else None}


def ma_plan(price, levels, cfg):
    """خطة «الأكثر نشاطاً» (قرار 26 ديسمبر): دخول بالسعر الحالي، والستوب عند أول دعم يومي تحته، والهدف أقرب مقاومة يومي معتبرة
    (أبعد من 1 ATR) لو مكسبها بين 50$ و100$. مفيش مقاومة لحد الـ100$ = الهدف مكسب 50$، ومقاومة قبل الـ50$ = مفيش خطة.
    أقل مكسب بيبقى ضعف الخسارة لو تقريب الأسهم وصّلها لأكتر من 25$.
    الحجم: خسارة 25$ وبحد 500$، لأعلى سهم صحيح. ستوب بعيد لدرجة إن الصفقة تبقى أقل من 100$ = مفيش خطة، والسهم فاضل في القايمة.
    بترجع (الخطة، None) أو (None، السبب)."""
    sup = [v for v in (num(z[0]) for z in ((levels or {}).get("dS") or [])) if v and price and v < price]
    if not sup:
        return None, "مفيش دعم يومي تحت السعر نحط عنده الستوب"
    stop = max(sup)
    if MA_RULE["maxLoss"] / (price - stop) * price < MA_RULE["minPos"] - 1e-6:
        return None, "الستوب بعيد: أول دعم يومي %.2f تحت السعر بـ%.1f%%، وبخسارة %d$ الصفقة هتبقى أقل من %d$" % (
            stop, (price - stop) / price * 100, MA_RULE["maxLoss"], MA_RULE["minPos"])
    size = _plan_size(price, price - stop, cfg, MA_RULE["maxLoss"])
    if size["risk"] > MA_RULE["hardLoss"] or size["capital"] > MA_RULE["hardSize"]:
        return None, "السهم غالي على حجم الصفقة: سهم واحد بـ%.2f$ وخسارته عند الستوب %.2f$" % (size["capital"], size["risk"])
    target = math.ceil((price + max(MA_RULE["gain"], 2 * size["shares"] * (price - stop)) / size["shares"]) * 100 - 1e-6) / 100
    res = min((v for v in (num(z[0]) for z in ((levels or {}).get("dR") or [])) if v and v > price), default=None)
    if res and res < target:
        return None, "مقاومة قبل الهدف: %.2f، وأقل هدف (مكسب %d$) عند %.2f" % (res, MA_RULE["gain"], target)
    at_res = bool(res and (res - price) * size["shares"] <= MA_RULE["gainMax"] + 0.005)
    if at_res:
        target = res
    return {"entry": price, "stop": stop, "target": target, "riskPerShare": price - stop,
            "rr": round((target - price) / (price - stop), 2), "targetRule": "gain50-100", "targetFrame": "1d" if at_res else None, "maxDays": 20,
            "stopFloor": "daily support", "riskBudget": MA_RULE["maxLoss"], "capital": MA_RULE["size"], "size": size}, None


def rank_pool(rows, cfg):
    """يرتّب كل أسهم القائمة بـ newScore: الدرجة المالية + التذبذب (ATR%) + القرب من أعلى 52 أسبوع."""
    syms = [r["t"] for r in rows]
    stats, scores = {}, {}
    with ThreadPoolExecutor(max_workers=8) as ex:
        fs = {ex.submit(one_year_stats, t): ("s", t) for t in syms}
        fs.update({ex.submit(light_score, t): ("f", t) for t in syms})
        for i, f in enumerate(as_completed(fs), 1):
            kind, t = fs[f]
            try:
                v = f.result()
            except Exception:
                v = None
            (stats if kind == "s" else scores)[t] = v
            if i % 50 == 0:
                log(f"  ترتيب: {i}/{len(fs)}")
    # تمريرة تانية: اللي درجته المالية رجعت None بسبب نقص التغطية، نعيدها واتجاه السعر محسوب من الشموع
    finm = {}
    for t, v in list(scores.items()):
        if isinstance(v, tuple):
            scores[t] = v[0]
            finm[t] = v[1]
    for r in rows:
        st = stats.get(r["t"]) or {}
        if scores.get(r["t"]) is None and st.get("above") is not None:
            got = light_score(r["t"], st.get("above"))
            if isinstance(got, tuple):
                scores[r["t"]] = got[0]
                finm[r["t"]] = got[1]
    # SEC هو المصدر الأساسي للدرجة المالية (نفس مصدر الباكتست، وحدود معدله أوسع بكتير من ياهو).
    # بنجيب SEC لكل القايمة، واللي SEC ماردش عليه بيفضل على أرقام ياهو.
    def _sec_row(r):
        f = sec_fundamentals(r["t"])
        if not f:
            return r["t"], None, None
        m = _sec_metrics(f, r.get("price"), (stats.get(r["t"]) or {}).get("above"))
        sc, _i, _g, _t = score_metrics(m)
        return r["t"], sc, m
    sec_hits = {}
    with ThreadPoolExecutor(max_workers=6) as ex:
        for t, sc, m in ex.map(_sec_row, rows):
            if sc is not None:
                sec_hits[t] = (sc, m)
    for t, (sc, m) in sec_hits.items():
        scores[t] = sc
        finm[t] = m
    _fin_src = {t: "sec" for t in sec_hits}
    log(f"  SEC (أساسي): درجة مالية لـ {len(sec_hits)} من {len(rows)}")
    for r in rows:
        r["finSource"] = "sec" if r["t"] in sec_hits else ("yahoo" if scores.get(r["t"]) is not None else None)

    # تمريرة تالتة: اللي لسه من غير درجة مالية وبيقدّم 20-F/10-K — الأرقام من XBRL بتاع SEC بالحرف
    still = [r for r in rows if scores.get(r["t"]) is None]
    if still:
        log(f"  محاولة SEC XBRL لـ {len(still)} سهم من غير درجة مالية")
        def _sec(r):
            f = sec_fundamentals(r["t"])
            if not f:
                return r["t"], None, None
            m = _sec_metrics(f, r.get("price"), (stats.get(r["t"]) or {}).get("above"))
            sc, _i, _g, _t = score_metrics(m)
            return r["t"], sc, m
        with ThreadPoolExecutor(max_workers=6) as ex:
            for t, sc, m in ex.map(_sec, still):
                if sc is not None:
                    scores[t] = sc
                    finm[t] = m          # من غير ده bh-rules بيشوف fin فاضي ويرجّع صفر ترتيب
        got = sum(1 for r in still if scores.get(r["t"]) is not None)
        log(f"  SEC XBRL رجّع درجة مالية لـ {got} من {len(still)}")
    # الترتيب والتقدير من bh-rules.js نفسه (نفس الملف اللي الصفحة بتحمّله)
    payload = []
    for r in rows:
        st = stats.get(r["t"]) or {}
        m = finm.get(r["t"]) or {}
        payload.append({
            "t": r["t"], "price": num(r["price"]), "chg": num(r["chg"]),
            "bars": st.get("bars") or [],
            "fin": {"pm": m.get("pm"), "rg": m.get("rg"), "eg": m.get("eg"), "de": m.get("de"),
                    "cr": m.get("cr"), "fcf": m.get("fcf"), "ocf": m.get("ocf"),
                    "F": None, "Z": None},
            "week52High": st.get("high52"),
            "dilution": bool(r.get("dilution")) or bool((r.get("m") or {}).get("dilution")),
            "newsNegative": bool(r.get("newsNegative")),
        })
    def _apply_bridge(br):
        if not (br and br.get("stocks")):
            return
        bymap = {z["t"]: z for z in br["stocks"]}
        for r in rows:
            z = bymap.get(r["t"])
            if not z:
                continue
            r["newScore"] = z.get("newScore")
            r["newRank"] = z.get("newRank")
            r["grade"] = z.get("grade")
            r["gradeWhy"] = z.get("gradeWhy") or []
            r["plan"] = z.get("plan")
            # الدرجة المالية موجودة على x.fin في مخرج bh-rules — كانت بتتقرا من المستوى الغلط فكانت دايمًا None
            _zx = z.get("x") or {}
            r["rulesFin"] = z.get("fin") if z.get("fin") is not None else _zx.get("fin")
            r["finParts"] = _zx.get("finParts")
            if z.get("atr") is not None:
                r["atr"] = z.get("atr")
            if z.get("hi52") is not None:
                r["hi52"] = z.get("hi52")
    bridge = rules_bridge(payload, _spy20(), int(cfg["DEEP_N"]))
    _apply_bridge(bridge)
    if bridge and bridge.get("stocks"):
        log(f"  bh-rules: اترتب {sum(1 for r in rows if r.get('newScore') is not None)} سهم · أفضل 12: {', '.join(bridge.get('top') or [])}")
    # فحص الطرح (زيادة الأسهم) والخبر السلبي لكل سهم اتقيّم A أو B، وبعدها إعادة التقييم بنفس الملف
    _chk = check_picks(rows, cfg)
    if _chk:
        _by = {p["t"]: p for p in payload}
        for r in rows:
            p = _by.get(r["t"])
            if p is None:
                continue
            p["dilution"] = bool(r.get("dilution")) or bool((r.get("m") or {}).get("dilution"))
            p["newsNegative"] = bool(r.get("newsNegative"))
        _apply_bridge(rules_bridge(payload, _spy20(), int(cfg["DEEP_N"])))
        log(f"  فحص الطرح/الخبر لـ {_chk} سهم من قايمة A/B — التقييم اتحسب تاني بنفس الملف")
    # مستويات الدعم/المقاومة للاختيارات: نفس الدالة ونفس المصدر اللي اللوحة الكاملة بتستخدمه،
    # عشان كارت ما قبل الفتح يعرض «قريب من دعم يومي … (بعيد x%)» بدل ما السطر يختفي.
    for r in rows:
        # A/B للاختيارات، ومرشحو «الأكثر نشاطاً» كمان (عرض بس: المستويات مش مدخل تقدير ولا خطة)
        if r.get("levels") or (r.get("grade") not in ("A", "B") and not _ma_candidate(r)):
            continue
        st = stats.get(r["t"]) or {}
        px = num(r.get("price"))
        df = _bars_df(st.get("bars") or [])
        if df is None or not px:
            continue
        try:
            dS, dR = support_resistance(df, px, 3, 0.02, int(cfg["LEVELS_PER_SIDE"]))
            r["levels"] = {"dS": dS, "dR": dR, "wS": [], "wR": []}
        except Exception:
            continue
    # سبب مكتوب لكل سهم من غير خطة: جملة محددة بالأرقام، مفيش سطر عام ومفيش null
    for r in rows:
        if r.get("grade") not in ("A", "B"):
            continue
        if (r.get("plan") or {}).get("target") is not None:
            continue
        px = num(r.get("price"))
        A = num(r.get("atr"))
        lv = r.get("levels") or {}
        dR = [num(p_) for p_, _c in (lv.get("dR") or []) if num(p_)]
        if not dR:
            why = "مفيش مستويات مقاومة محسوبة للسهم ده (الشموع مش كفاية) — مفيش هدف ولا خطة"
        else:
            above = sorted([v for v in dR if px and v > px])
            if not above:
                why = "مفيش مقاومة معتبرة فوق السعر (أبعد من 1 ATR و0.5%) في المدى — مفيش هدف ولا خطة"
            else:
                near = above[0]
                dist = (near - px) / px * 100 if px else None
                # نفس دالة الستوب بتاعة الخطة — كانت max(px-2ATR, 0.98·px) = سقف 2% مش أرضية، فالـrr كان بيطلع أكبر من الحقيقي
                risk = stop_distance(px, A, cfg["STOP_FLOOR_PCT"]) if (px and A) else None
                if risk and risk > 0:
                    rr = (near - px) / risk
                    why = ("أقرب مقاومة يومي %.2f بعيدة %.1f%% وبتدي 1:%.2f بس — أقل من 1:2، فمفيش خطة"
                           % (near, dist, rr))
                else:
                    why = ("أقرب مقاومة يومي %.2f بعيدة %.1f%% — مفيش ستوب صالح، فمفيش خطة"
                           % (near, dist))
        r["planWhy"] = why
        r["noTarget"] = why
    _pick_tk = [r["t"] for r in rows if r.get("grade") in ("A", "B")]
    _intr = {}
    if _pick_tk:
        for _name, _kw, _w, _tol in FRAME_ORDER[1:]:
            _intr[_name] = _frame_panel(_pick_tk, _kw)
        log(f"  فريمات الهدف (ساعة/نص/ربع/5 دقايق) لـ {len(_pick_tk)} سهم")
    for r in rows:
        st = stats.get(r["t"]) or {}
        P = num(r["price"])
        r["_fund"] = fund_pub(finm.get(r["t"]))   # النسب المالية من نفس مصدر الدرجة (finm محلي هنا)
        # مصدر الدرجة المالية وعدد مدخلاتها — بيتكتبوا في السجل عشان نقيس تغطية ثابتة بعد 20 جلسة
        r["finSource"] = _fin_src.get(r["t"]) or ("yahoo" if scores.get(r["t"]) is not None else "none")
        r["finFacts"] = _facts_count(finm.get(r["t"]))
        r["nextEarnings"] = EARN_DATES.get(str(r["t"]).upper())   # النتايج الجاية — بتتنشر مع الصف
        r["atr"] = st.get("atr")
        r["high52"], r["low52"] = st.get("high52"), st.get("low52")
        r["atrPct"] = (r["atr"] / P * 100) if (r["atr"] and P) else None
        r["hi52"] = (P / r["high52"]) if (r["high52"] and P) else None
        r["score"] = scores.get(r["t"])
        if num(r.get("price")) and 1 <= num(r["price"]) <= 20:
            r["_bars"] = st.get("bars") or []
        # المتوسطات من شموع السنة اليومية اللي اتجابت لكل سهم في الترتيب — لكل صف على اللوحة،
        # مش بس الأسهم اللي بين 1 و20 دولار (كان 412 من 1200 بس)
        r["_sma"] = daily_sma(st.get("bars"))
        # آخر 40 شمعة لكل صف على اللوحة، عشان ملف الشموع المنشور (data/api/tech/<t>.json) يغطي كل كارت
        # الصفحة بتفتحه، مش الأسهم العميقة بس (SHOP مثلًا كان مالوش ملف شموع خالص)
        r["_hist40"] = (st.get("bars") or [])[-40:]
        r["_year"] = st.get("bars") or []      # لحساب دقة السكرينر (plan_accuracy.py): مش بيتنشر
        # الخطة: الستوب = الأكبر بين 2 ATR و2% من السعر (أرضية ضد الستوبات الضيقة)، والهدف أول مقاومة تحقق 1:2
        A = num(r.get("atr"))
        if P and A and P > 0:
            dist = stop_distance(P, A, cfg["STOP_FLOOR_PCT"])
            base = dict(r.get("plan") or {})
            _fr = {"1d": _bars_df(st.get("bars"))}
            if r.get("grade") in ("A", "B"):
                for _name, _kw, _w, _tol in FRAME_ORDER[1:]:
                    _x = (_intr.get(_name) or {}).get(r["t"])
                    if _x is not None:
                        _fr[_name] = _x
            _hit = target_from_frames(P, P - dist, _fr)
            if not _hit:
                r["plan"] = None
                r["noTarget"] = "مفيش مقاومة بتحقق 1:2 على أي فريم"
                continue
            base.update({"entry": P, "stop": P - dist, "target": _hit["target"], "riskPerShare": dist,
                         "rr": _hit["rr"], "targetFrame": _hit["frame"], "maxDays": base.get("maxDays") or 20,
                         "stopFloor": "2% of price" if cfg["STOP_FLOOR_PCT"] * P > 2 * A else "2 ATR",
                         "riskBudget": cfg["RISK_PER_NAME"], "capital": cfg["BOOK_CAPITAL"]})
            # فيه خطة = مفيش «سبب عدم وجود خطة»
            r["planWhy"] = r["noTarget"] = None
            base["size"] = _plan_size(P, dist, cfg)
            if base["size"]:
                base.pop("excluded", None)
            r["plan"] = base
    # خطة «الأكثر نشاطاً» لوحدها (r["plan"] بتاعة Long زي ما هي): الستوب عند أول دعم يومي، والهدف مكسب 50$ لـ100$
    for r in rows:
        if _ma_candidate(r):
            r["maPlan"], r["maWhy"] = ma_plan(num(r.get("price")), r.get("levels"), cfg)
    fin = [r["score"] for r in rows]
    atrp = [(-r["atrPct"] if r["atrPct"] is not None else None) for r in rows]
    hi = [r["hi52"] for r in rows]
    for i, r in enumerate(rows):
        parts = [pct_rank(fin, fin[i]), pct_rank(atrp, atrp[i]), pct_rank(hi, hi[i])]
        parts = [v for v in parts if v is not None]
        r["newScore"] = round(sum(parts) / 3 * 100) if len(parts) == 3 else None
    ns = [r["newScore"] for r in rows]
    for r in rows:
        r["newRank"] = pct_rank(ns, r["newScore"])
        miss = []
        if r["score"] is None:
            miss.append("درجة مالية")
        if r["atrPct"] is None:
            miss.append("شموع/ATR")
        if r["hi52"] is None:
            miss.append("أعلى 52 أسبوع")
        r["missing"] = miss
    ranked = [r for r in rows if r["newScore"] is not None]
    ranked.sort(key=lambda r: -(r["newScore"] or 0))
    unranked = [{"t": r["t"], "missing": r["missing"]} for r in rows if r["newScore"] is None]
    # مفيش درجة مالية = مفيش تصنيف. السهم اللي بياناته المالية ناقصة بيتشال من
    # قايمة A/B وياخد السبب مكتوب، بدل ما ياخد A أو B على الشموع لوحدها.
    _nofund = 0
    for r in rows:
        if r.get("grade") in ("A", "B") and r.get("rulesFin") is None:
            miss = [str(m) for m in (r.get("missing") or []) if m]
            r["grade"] = None
            r["noFund"] = True
            r["noFundWhy"] = ("مفيش درجة مالية: ناقص " + "، ".join(miss[:4])) if miss else "مفيش درجة مالية: مفيش بيانات مالية محسوبة للسهم"
            r["gradeWhy"] = [r["noFundWhy"]]
            _nofund += 1
    if _nofund:
        log(f"  {_nofund} سهم اتشال من قايمة A/B: مفيش درجة مالية")
    return ranked, unranked, (bridge.get("top") if bridge else None)


# ============================================================
# 2) الدرجة المالية — قواعد محددة، والبند الناقص يُستبعد ولا يُحسب صفراً
# ============================================================
def tier(v, steps):
    """steps: [(حد, درجة)] تنازلياً؛ يطبق «>». يعيد None لو القيمة ناقصة."""
    if v is None:
        return None
    for th, sc in steps:
        if v > th:
            return sc
    return 0.0


def score_metrics(m):
    """m: قيم خام. يعيد (الدرجة أو None، البنود المستخدمة، إجمالي الأوزان المتاحة)."""
    items = []  # (الاسم، الدرجة 0..1 أو None، الوزن)
    items.append(("هامش الربح", tier(m.get("pm"), [(0.15, 1), (0.05, .7), (0, .4)]), 1.5))
    items.append(("نمو الإيرادات", tier(m.get("rg"), [(0.15, 1), (0.05, .7), (0, .4)]), 1.5))
    items.append(("نمو الأرباح", tier(m.get("eg"), [(0.15, 1), (0.05, .7), (0, .4)]), 1.0))
    de = m.get("de")
    items.append(("الدين/حقوق الملكية",
                  None if de is None else (1 if de < 0.5 else .7 if de < 1 else .4 if de < 2 else 0.0), 1.5))
    items.append(("نسبة التداول", tier(m.get("cr"), [(2, 1), (1.5, .8), (1, .5)]), 1.0))
    fcf = m.get("fcf")
    items.append(("التدفق النقدي الحر", None if fcf is None else (1.0 if fcf > 0 else 0.0), 1.5))
    ocf = m.get("ocf")
    items.append(("التدفق التشغيلي", None if ocf is None else (1.0 if ocf > 0 else 0.0), 1.0))
    above = m.get("above")  # عدد المتوسطات (50/200) اللي السعر فوقها
    items.append(("اتجاه السعر", None if above is None else (1.0 if above == 2 else .5 if above == 1 else 0.0), 1.0))
    rs = m.get("rsSpy")
    items.append(("القوة النسبية مقابل SPY", None if rs is None else (1.0 if rs > 0 else 0.0), 0.5))
    if m.get("dilution"):
        items.append(("خطر زيادة عدد الأسهم", 0.0, 1.0))

    total_w = sum(w for _, _, w in items)
    avail = [(n, s, w) for n, s, w in items if s is not None]
    got_w = sum(w for _, _, w in avail)
    if not avail or got_w < 0.4 * total_w:
        return None, items, got_w, total_w
    score = round(sum(s * w for _, s, w in avail) / got_w * 100)
    return score, items, got_w, total_w


def classify(score, long_t, short_t):
    if score is None:
        return "بيانات ناقصة", "na"
    if score >= long_t:
        return "استثمار طويل الأجل", "long"
    if score <= short_t:
        return "بيع على المكشوف", "short"
    return "مراقبة", "watch"


# ============================================================
# 3) الأخبار
# ============================================================
NEG = [
    (["bankruptcy", "chapter 11", "insolven"], "خطر على استمرار الشركة وقد تُمحى حقوق المساهمين", "ضغط هبوطي شديد مع تذبذب عنيف"),
    (["delist"], "خطر الشطب يقلل السيولة والثقة", "ضغط هبوطي"),
    (["offering", "dilut", "private placement", "warrant", "at-the-market", "shelf registration", "registered direct"],
     "زيادة عدد الأسهم = تخفيف ملكية المساهمين مع إضافة سيولة للشركة", "ضغط هبوطي عادةً"),
    (["reverse split", "reverse stock split"], "لا يغيّر قيمة الشركة وغالباً علامة ضعف السعر", "ضغط هبوطي بعد التنفيذ"),
    (["going concern"], "شك في قدرة الشركة على الاستمرار", "ضغط هبوطي حاد"),
    (["downgrade", "cuts price target", "lowers price target"], "خفض توقعات المحللين يضعف صورة الأرباح القادمة", "ضغط على السعر"),
    (["miss", "below estimates", "cuts guidance", "lowers guidance", "weak outlook", "shortfall"],
     "أرباح أو توقعات أضعف من المنتظر", "ضغط هبوطي"),
    (["lawsuit", "investigation", "probe", "subpoena", "recall", "class action", "fraud", "sec charges"],
     "مخاطر قانونية وتكاليف محتملة", "ضغط هبوطي وعدم يقين"),
    (["layoff", "restructuring", "default", "impairment"], "إشارة ضعف تشغيلي أو مالي", "ضغط هبوطي"),
]
POS = [
    (["beat", "tops estimates", "above estimates", "raises guidance", "record revenue", "record quarter", "surges past"],
     "نتائج أو توقعات أفضل من المنتظر تحسن الربحية المتوقعة", "دعم صعودي"),
    (["upgrade", "raises price target", "initiates coverage with buy"], "رفع تقييم المحللين", "دعم صعودي"),
    (["to be acquired", "acquired by", "takeover", "buyout", "merger agreement", "definitive agreement"],
     "صفقة استحواذ قد تقرّب السعر من سعر الصفقة", "قفزة سعرية غالباً ثم ثبات"),
    (["fda approval", "fda approves", "met primary endpoint", "positive data", "clearance", "approval"],
     "فتح باب إيرادات جديدة لمنتج", "دعم صعودي قوي غالباً"),
    (["contract", "order", "partnership", "collaboration", "agreement", "deal", "award"],
     "إيرادات مستقبلية محتملة", "دعم صعودي"),
    (["buyback", "repurchase"], "تقليل عدد الأسهم يرفع ربحية السهم", "دعم صعودي"),
    (["dividend"], "توزيعات تعكس ثقة في التدفقات النقدية", "دعم صعودي محدود"),
    (["repay", "debt reduction", "refinanc", "pay down"], "خفض الديون أو تكلفتها يحسن الميزانية", "دعم صعودي"),
    (["sale of", "divest", "sells its"], "بيع أصل يوفر سيولة", "إيجابي غالباً"),
]

try:
    from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer
    _VADER = SentimentIntensityAnalyzer()
except Exception:
    _VADER = None


def parse_news(t, days):
    try:
        items = t.news or []
    except Exception:
        return []
    cutoff = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=days)
    out = []
    for it in items:
        c = it.get("content", it) if isinstance(it, dict) else {}
        title = c.get("title")
        if not title:
            continue
        pub = c.get("pubDate") or c.get("displayTime") or it.get("providerPublishTime")
        try:
            when = (dt.datetime.fromtimestamp(pub, dt.timezone.utc) if isinstance(pub, (int, float))
                    else pd.to_datetime(pub, utc=True).to_pydatetime())
        except Exception:
            when = None
        if when and when < cutoff:
            continue
        prov = c.get("provider") or {}
        provider = prov.get("displayName") if isinstance(prov, dict) else it.get("publisher")
        url = ((c.get("canonicalUrl") or {}).get("url")
               or (c.get("clickThroughUrl") or {}).get("url") or it.get("link"))
        out.append({"title": title, "summary": c.get("summary") or c.get("description") or "",
                    "when": when, "provider": provider, "url": url})
    return out


def classify_news_item(n):
    """يعيد (الاتجاه، أثر مالي، أثر سعري) لخبر واحد."""
    text = f"{n.get('title','')} {n.get('summary','')}".lower()
    fin, prc = [], []
    polarity = 0
    for words, f_imp, p_imp in NEG:
        if any(w in text for w in words):
            polarity = -1
            fin.append(f_imp)
            prc.append(p_imp)
            break
    if polarity == 0:
        for words, f_imp, p_imp in POS:
            if any(w in text for w in words):
                polarity = 1
                fin.append(f_imp)
                prc.append(p_imp)
                break
    if polarity == 0 and _VADER:
        c = _VADER.polarity_scores(n.get("title", ""))["compound"]
        polarity = 1 if c > 0.15 else -1 if c < -0.15 else 0
    verdict = "positive" if polarity > 0 else "negative" if polarity < 0 else "neutral"
    return verdict, (" | ".join(fin[:2]) if fin else ""), (" | ".join(prc[:2]) if prc else "")


def dilution_risk(news):
    text = " ".join(f"{n['title']} {n['summary']}" for n in news).lower()
    hits = [w for w in ("offering", "dilut", "at-the-market", "warrant", "shelf registration",
                        "private placement", "registered direct", "going concern", "reverse split")
            if w in text]
    return (len(hits) > 0), hits


def check_picks(rows, cfg, cand=None):
    """فحص الطرح (زيادة الأسهم) والخبر السلبي لكل سهم في قايمة A/B — مش للـ 12 العميقة بس.
    اللي مفيش له أخبار خالص بياخد newsChecked=False، ومش بنقول عليه نضيف."""
    cand = [r for r in rows if r.get("grade") in ("A", "B")] if cand is None else cand
    if not cand:
        return 0
    def one(r):
        try:
            news = parse_news(yf.Ticker(r["t"]), cfg["NEWS_DAYS"])
        except Exception:
            return r["t"], None
        if not news:
            return r["t"], None
        dil, hits = dilution_risk(news)
        neg = any(classify_news_item(n)[0] == "negative" for n in news)
        return r["t"], {"dil": dil, "hits": hits, "neg": neg, "n": len(news)}
    got = {}
    with ThreadPoolExecutor(max_workers=8) as ex:
        for t, v in ex.map(one, cand):
            got[t] = v
    k = 0
    for r in cand:
        v = got.get(r["t"])
        r["newsChecked"] = v is not None
        if v is None:
            continue
        r["dilution"] = bool(v["dil"])
        r["dilutionHits"] = v["hits"]
        r["newsNegative"] = bool(v["neg"])
        r["newsCount"] = v["n"]
        k += 1
    return k


def find_more_news(sym, name, cfg):
    """لما السهم يتحرك أكتر من 20% بحجم عالي: دور على خبر إضافي بالاسم والرمز."""
    found = []
    try:
        s = yf.Search(f"{name} {sym} stock", news_count=10)
        for it in (getattr(s, "news", None) or []):
            c = it.get("content", it) if isinstance(it, dict) else {}
            title = c.get("title")
            if not title:
                continue
            pub = c.get("pubDate") or c.get("displayTime") or it.get("providerPublishTime")
            try:
                when = (dt.datetime.fromtimestamp(pub, dt.timezone.utc) if isinstance(pub, (int, float))
                        else pd.to_datetime(pub, utc=True).to_pydatetime())
            except Exception:
                when = None
            if when and when < dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=cfg["NEWS_DAYS"]):
                continue
            found.append({"title": title, "summary": c.get("summary") or "",
                          "when": when, "provider": (c.get("provider") or {}).get("displayName")
                          if isinstance(c.get("provider"), dict) else it.get("publisher"),
                          "url": ((c.get("canonicalUrl") or {}).get("url") or it.get("link"))})
    except Exception:
        pass
    return found


# ============================================================
# 4) الدعوم والمقاومات من القمم والقيعان الحقيقية
# ============================================================
def pivots(df, window):
    if df is None or len(df) < 2 * window + 1:
        return []
    h, l = df["High"].to_numpy(), df["Low"].to_numpy()
    out = []
    for i in range(window, len(df) - window):
        seg_h = h[i - window:i + window + 1]
        seg_l = l[i - window:i + window + 1]
        if h[i] == seg_h.max():
            out.append(h[i])
        if l[i] == seg_l.min():
            out.append(l[i])
    return out


def cluster(levels, tol):
    groups = []
    for v in sorted(levels):
        if groups and abs(v - np.mean(groups[-1])) / max(np.mean(groups[-1]), 1e-9) <= tol:
            groups[-1].append(v)
        else:
            groups.append([v])
    return [(float(np.mean(g)), len(g)) for g in groups]


FRAME_ORDER = [("1d", dict(period="6mo", interval="1d"), 3, 0.02),
               ("1h", dict(period="1mo", interval="60m"), 3, 0.015),
               ("30m", dict(period="1mo", interval="30m"), 3, 0.015),
               ("15m", dict(period="5d", interval="15m"), 3, 0.01),
               ("5m", dict(period="5d", interval="5m"), 3, 0.01)]


def yf_new_session():
    return _bh_yahoo.yf_new_session(log)


def yf_retry(fn, tries=3, wait=25, what=""):
    """سياسة Yahoo الوحيدة في bh_yahoo.py — هنا غلاف بس عشان log."""
    return _bh_yahoo.yf_retry(fn, tries=tries, wait=wait, what=what, log=log)


def _frame_panel(tickers, kw):
    """شموع فريم واحد لكل الأسهم في طلب واحد."""
    out = {}
    try:
        d = yf_retry(lambda: yf.download(tickers, progress=False, group_by="ticker", auto_adjust=False, threads=True, **kw),
                     what="فريم " + str(kw.get("interval")))
    except Exception:
        return out
    if d is None or len(d) == 0:
        return out
    if isinstance(d.columns, pd.MultiIndex):
        for tk in tickers:
            try:
                if tk in d.columns.get_level_values(0):
                    x = d[tk].dropna(how="all")
                    if len(x):
                        out[tk] = x
            except Exception:
                pass
    else:
        out[tickers[0]] = d
    return out


def stop_distance(price, atr, floor_pct=None):
    """قاعدة الستوب الوحيدة للسوقين: الأكبر بين 2 ATR و2% من السعر (أرضية ضد الستوب الضيق).
    الأمريكي والمصري بيستوردوها من هنا، والبوابة بتفحصها بنفس المعادلة على الملفين."""
    floor_pct = CONFIG["STOP_FLOOR_PCT"] if floor_pct is None else floor_pct
    return max(2 * atr, floor_pct * price)


def daily_sma(bars):
    """إقفال آخر جلسة وSMA20/SMA50 من شموع يومية [date,o,h,l,c,v]. None لو الشموع أقل من 20."""
    try:
        cl = [float(b[4]) for b in (bars or []) if isinstance(b, (list, tuple)) and len(b) > 4 and num(b[4]) is not None]
    except Exception:
        return None
    if len(cl) < 20:
        return None
    return {"close": round(cl[-1], 2), "sma20": round(sum(cl[-20:]) / 20, 2),
            "sma50": (round(sum(cl[-50:]) / 50, 2) if len(cl) >= 50 else None)}


def _bars_df(bars):
    """قائمة الشموع المنشورة -> DataFrame بأعمدة High/Low."""
    try:
        if not bars:
            return None
        df = pd.DataFrame(bars, columns=["date", "Open", "High", "Low", "Close", "Volume"])
        df = df.dropna(subset=["High", "Low"])
        return df if len(df) else None
    except Exception:
        return None


def target_from_frames(entry, stop, frames):
    """هدف اللونج = أقرب مقاومة تحقق 1:2 على الترتيب: يومي ثم ساعة ثم نص ساعة ثم ربع ساعة ثم 5 دقايق.
    الفريم اللي أقرب مقاومة فيه أقل من 1:2 بيتخطى، ولو مفيش فريم حقق 1:2 مفيش هدف."""
    if not entry or not stop or stop >= entry:
        return None
    risk = entry - stop
    for name, kw, win, tol in FRAME_ORDER:
        df = (frames or {}).get(name)
        if df is None or len(df) == 0:
            continue
        for lv in sorted([z[0] for z in cluster(pivots(df, win), tol) if z[0] > entry])[:8]:
            rr = (lv - entry) / risk
            if rr >= 2.0:
                return {"frame": name, "target": round(float(lv), 2), "rr": round(float(rr), 2)}
    return None


RES_MIN_PCT = 0.005   # مقاومة معتبرة: بعيدة 0.5% على الأقل من السعر
RES_MIN_ATR = 1.0     # و1 ATR على الأقل من فريمها
LEVELS_RULE = "dR>=max(1ATR,0.5%)"
# نسخة القواعد اللي الملف المنشور ماشي عليها — verify_page.py بيمنع النشر بقواعد النسخة دي على الملف اللي بيعلنها.
# 2 = ستوب واحد للسوقين (أرضية 2%) + المقاومة المعتبرة بتتفلتر في المصدر
RULES_VERSION = 2   # بيتكتب في الملف المنشور: البوابة بتمنع النشر لو مقاومة قريبة عدّت


def frame_atr(df, n=14):
    """ATR وايلدر 14 من نفس الشموع اللي المستويات اتحسبت منها — نفس atrOf في الصفحة."""
    try:
        h = [float(x) for x in df["High"].tolist()]
        lo = [float(x) for x in df["Low"].tolist()]
        c = [float(x) for x in df["Close"].tolist()]
    except Exception:
        return None
    rows = [(a, b, d) for a, b, d in zip(h, lo, c) if not any(math.isnan(z) for z in (a, b, d))]
    if len(rows) < n + 1:
        return None
    a = None
    for i in range(1, len(rows)):
        hi, low, _cl = rows[i]
        pc = rows[i - 1][2]
        tr = max(hi - low, abs(hi - pc), abs(low - pc))
        a = tr if a is None else a + (tr - a) / n
    return a if a and a > 0 else None


def support_resistance(df, price, window, tol, n, atr=None):
    """الدعوم والمقاومات. المقاومة اللي جوه الضوضاء (أقل من 1 ATR من فريمها أو أقل من 0.5% من السعر)
    بتتشال هنا في المصدر، مش وقت العرض: الملف المنشور نفسه ما يحملش مستوى مش معتبر."""
    zones = cluster(pivots(df, window), tol)
    sup = sorted([z for z in zones if z[0] < price], key=lambda z: -z[0])[:n]
    a = atr if atr else frame_atr(df)
    gap = max(RES_MIN_PCT * price, RES_MIN_ATR * a) if a else RES_MIN_PCT * price
    res = sorted([z for z in zones if z[0] >= price + gap], key=lambda z: z[0])[:n]
    return [(round(p, 2), c) for p, c in sup], [(round(p, 2), c) for p, c in res]


def premarket_range(t):
    try:
        intr = t.history(interval="5m", prepost=True, **bh_session.yf_span(days=5))
    except Exception:
        return None, None
    if intr is None or intr.empty:
        return None, None
    idx = intr.index.tz_convert(ET) if intr.index.tz is not None else intr.index.tz_localize(ET)
    intr = intr.set_axis(idx)
    day = intr[intr.index.date == intr.index[-1].date()]
    pm = day.between_time("04:00", "09:29")
    if pm.empty:
        return None, None
    return r2(pm["High"].max()), r2(pm["Low"].min())



# ============================================================
# 4ب) فحوصات إضافية: SEC EDGAR، مصدر ثانٍ، متوسطات، ATR، VWAP، قوة نسبية، نتائج، splits
# ============================================================
import urllib.request

UA = {"User-Agent": os.environ.get("SEC_UA") or "BessHawk screener (contact through the repository)", "Accept-Encoding": "gzip, deflate"}
SEC_UA_HEADER = os.environ.get("SEC_UA") or "BessHawk screener (contact through the repository)"
SEC_FORMS = {"S-1", "S-1/A", "S-3", "S-3/A", "424B3", "424B4", "424B5", "F-3", "F-3/A", "8-K", "10-Q", "10-K"}


def _http_json(url, headers=None, timeout=12):
    try:
        req = urllib.request.Request(url, headers={**UA, **(headers or {})})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = r.read()
            try:
                import gzip
                data = gzip.decompress(data)
            except Exception:
                pass
            return json.loads(data.decode("utf-8", "replace"))
    except Exception:
        return None


_CIK_CACHE = {}


def cik_for(sym):
    global _CIK_CACHE
    if not _CIK_CACHE:
        d = _http_json("https://www.sec.gov/files/company_tickers.json")
        if isinstance(d, dict):
            for v in d.values():
                if isinstance(v, dict) and v.get("ticker"):
                    _CIK_CACHE[v["ticker"].upper()] = str(v["cik_str"]).zfill(10)
    return _CIK_CACHE.get(sym.upper())


def sec_filings(sym, days=90):
    """مستندات EDGAR في آخر 90 يوم: طرح أو shelf أو ATM أو 8-K."""
    cik = cik_for(sym)
    if not cik:
        return None
    d = _http_json(f"https://data.sec.gov/submissions/CIK{cik}.json")
    if not d:
        return None
    rec = d.get("filings", {}).get("recent", {}) or {}
    forms = rec.get("form", []) or []
    dates = rec.get("filingDate", []) or []
    accs = rec.get("accessionNumber", []) or []
    docs = rec.get("primaryDocument", []) or []
    cutoff = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=days)).date()
    out = []
    for i, form in enumerate(forms):
        try:
            fd = dt.date.fromisoformat(dates[i])
        except Exception:
            continue
        if fd < cutoff:
            continue
        if form not in SEC_FORMS:
            continue
        acc = (accs[i] or "").replace("-", "")
        url = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc}/{docs[i]}" if acc and i < len(docs) else \
              f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={cik}&type={form}"
        out.append({"form": form, "date": fd.isoformat(), "url": url})
    return out


def second_source(sym):
    """قراءة ثانية للسعر والحجم من نقطة نهاية مختلفة عند Yahoo (لرصد التضارب)."""
    try:
        fi = yf.Ticker(sym).fast_info
        return {"price": num(fi.get("lastPrice")), "vol": num(fi.get("lastVolume")), "source": "Yahoo fast_info"}
    except Exception:
        return None


def tech_block(t, daily, sym, cfg):
    """متوسطات 50/200، ATR(14)، VWAP اليوم، القوة النسبية مقابل SPY وقطاعه."""
    out = {"dma50": None, "dma200": None, "trend": None, "atr": None, "atrPct": None,
           "vwap": None, "rs20": None, "rsSpy": None, "rsSector": None, "sectorEtf": None, "rsi14": None}
    if daily is not None and not daily.empty and len(daily) >= 50:
        close = daily["Close"]
        if len(close) >= 50:
            out["dma50"] = r2(float(close.tail(50).mean()))
        if len(close) >= 200:
            out["dma200"] = r2(float(close.tail(200).mean()))
        hi, lo, cl = daily["High"], daily["Low"], daily["Close"]
        tr = pd.concat([(hi - lo), (hi - cl.shift()).abs(), (lo - cl.shift()).abs()], axis=1).max(axis=1)
        if len(tr) >= 14:
            atr = float(tr.tail(14).mean())
            out["atr"] = r2(atr)
            last = float(cl.iloc[-1])
            if last:
                out["atrPct"] = r2(atr / last * 100, 1)
        if len(close) >= 21:
            out["rs20"] = r2((float(close.iloc[-1]) / float(close.iloc[-21]) - 1) * 100, 1)
        if len(close) >= 15:
            d = close.diff()
            up = d.clip(lower=0).rolling(14).mean()
            dn = (-d.clip(upper=0)).rolling(14).mean()
            last_up, last_dn = float(up.iloc[-1]), float(dn.iloc[-1])
            if last_dn == 0:
                out["rsi14"] = 100.0 if last_up > 0 else 50.0
            else:
                out["rsi14"] = r2(100 - 100 / (1 + last_up / last_dn), 1)
    p = None
    try:
        info = t.info or {}
        p = num(info.get("currentPrice")) or num(info.get("regularMarketPrice"))
    except Exception:
        pass
    if out["dma50"] and out["dma200"] and p:
        above = (p > out["dma50"]) + (p > out["dma200"])
        out["trend"] = "صاعد" if above == 2 else "هابط" if above == 0 else "عرضي"
    # VWAP اليوم من بيانات 5 دقائق
    try:
        intr = t.history(period="1d", interval="5m", prepost=False)
        if intr is not None and not intr.empty:
            tp = (intr["High"] + intr["Low"] + intr["Close"]) / 3
            v = intr["Volume"].replace(0, np.nan)
            if v.notna().any():
                out["vwap"] = r2(float((tp * v).sum() / v.sum()))
    except Exception:
        pass
    # القوة النسبية مقابل SPY والقطاع
    try:
        etf = sector_etf((t.info or {}).get("sector"))
        out["sectorEtf"] = etf
        tick = [sym, "SPY"] + ([etf] if etf else [])
        hist = yf.download(tick, period="2mo", interval="1d", progress=False, auto_adjust=True)["Close"]
        if not hist.empty and len(hist) >= 21:
            def ret(c):
                try:
                    return float(c.iloc[-1] / c.iloc[-21] - 1) * 100
                except Exception:
                    return None
            r_sym = ret(hist[sym]) if sym in hist else None
            r_spy = ret(hist["SPY"]) if "SPY" in hist else None
            r_sec = ret(hist[etf]) if etf and etf in hist else None
            if r_sym is not None and r_spy is not None:
                out["rsSpy"] = r2(r_sym - r_spy, 1)
            if r_sym is not None and r_sec is not None:
                out["rsSector"] = r2(r_sym - r_sec, 1)
    except Exception:
        pass
    return out


SECTOR_ETF = {"Technology": "XLK", "Healthcare": "XLV", "Financial Services": "XLF", "Consumer Cyclical": "XLY",
              "Consumer Defensive": "XLP", "Energy": "XLE", "Industrials": "XLI", "Basic Materials": "XLB",
              "Utilities": "XLU", "Real Estate": "XLRE", "Communication Services": "XLC"}


def sector_etf(sector):
    return SECTOR_ETF.get(sector or "")


def earnings_block(t, info):
    out = {"nextEarnings": None, "daysToEarnings": None}
    ts = None
    for k in ("earningsTimestampStart", "earningsTimestamp"):
        v = info.get(k)
        if isinstance(v, (int, float)) and v > 0:
            ts = v
            break
    if ts is None:
        try:
            cal = t.calendar
            ed = None
            if isinstance(cal, dict):
                ed = cal.get("Earnings Date")
            if isinstance(ed, list) and ed:
                ed = ed[0]
            if ed is not None:
                d = pd.to_datetime(ed).date()
                out["nextEarnings"] = d.isoformat()
                out["daysToEarnings"] = (d - dt.datetime.now(ET).date()).days
                return out
        except Exception:
            pass
    if ts:
        d = dt.datetime.fromtimestamp(ts, dt.timezone.utc).astimezone(ET).date()
        out["nextEarnings"] = d.isoformat()
        out["daysToEarnings"] = (d - dt.datetime.now(ET).date()).days
    return out


def recent_split(t, days=30):
    """آخر سبليت أو ريفرس سبليت في آخر 30 يوم من سجل التوزيعات (سجل البورصة عن طريق المزوّد)."""
    try:
        s = t.splits
    except Exception:
        return None
    if s is None or len(s) == 0:
        return None
    cutoff = pd.Timestamp.now(tz="UTC") - pd.Timedelta(days=days)
    recent = s[s.index >= cutoff]
    if len(recent) == 0:
        return None
    idx = recent.index[-1]
    ratio = float(recent.iloc[-1])
    if not ratio or ratio <= 0:
        return None
    return {"kind": "reverse" if ratio < 1 else "split", "ratio": round(ratio, 6), "date": idx.strftime("%Y-%m-%d")}


def splits_block(t):
    """Reverse split في آخر 12 شهر."""
    try:
        s = t.splits
    except Exception:
        return None
    if s is None or len(s) == 0:
        return None
    cutoff = pd.Timestamp.now(tz="UTC") - pd.Timedelta(days=365)
    recent = s[s.index >= cutoff]
    for idx, ratio in recent.items():
        if ratio and float(ratio) < 1:
            return {"date": idx.strftime("%Y-%m-%d"), "ratio": float(ratio)}
    return None


def halt_block(sym):
    """إيقاف تداول اليوم (حسب ما يوفره مصدر مجاني). None لو غير متاح."""
    d = _http_json("https://api.nasdaq.com/api/market-info/trade-halts",
                   headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"})
    if not d:
        return None
    rows = (((d or {}).get("data") or {}).get("tradeHalts") or {}).get("rows") or []
    today = dt.datetime.now(ET).date().isoformat()
    for r in rows:
        if (r.get("symbol") or "").upper() == sym.upper() and str(r.get("haltDate", "")).startswith(today):
            return {"reason": r.get("reasonCode") or "", "time": r.get("haltTime") or ""}
    return None

def rebound_score(rsi, price, support, pos52):
    """درجة الارتداد 0-100: تشبع بيعي + قرب السعر من دعم حقيقي + قربه من قاع السنة.
    البند الناقص يُستبعد ويعاد توزين الباقي (نفس قاعدة الدرجة المالية)."""
    parts = []
    if rsi is not None:
        v = 100.0 if rsi <= 25 else 0.0 if rsi >= 60 else (60 - rsi) / 35 * 100
        parts.append((v, 0.40))
    if price and support:
        dist = (price - support) / price * 100
        v = 100.0 if dist <= 1 else 0.0 if dist >= 10 else (10 - dist) / 9 * 100
        parts.append((v, 0.35))
    if pos52 is not None:
        v = 100.0 if pos52 <= 5 else 0.0 if pos52 >= 40 else (40 - pos52) / 35 * 100
        parts.append((v, 0.25))
    if not parts:
        return None
    w = sum(x[1] for x in parts)
    return round(sum(v * ww for v, ww in parts) / w)


# ============================================================
# 8) التوقعات والارتداد (الجزء الثاني)
# ============================================================
import random

SIM_PATHS = 1000
HORIZONS = (1, 5, 20)


def _ret_series(daily):
    """عوائد يومية بسيطة من الإغلاق."""
    if daily is None or daily.empty or len(daily) < 25:
        return None
    c = daily["Close"].astype(float)
    return c.pct_change().dropna()


def forecast_ranges(price, daily):
    """نطاق متوقع لبكرة وللأسبوع من ATR وتذبذب آخر 20 يوم.
    يفترض التوزيع الطبيعي القياسي: 68% داخل ±1σ و95% داخل ±2σ."""
    out = {"d1": None, "w1": None, "sigma1": None, "sigma5": None, "basis": "تذبذب 20 يوم و ATR14", "iv": None}
    if not price:
        return out
    r = _ret_series(daily)
    if r is None or len(r) < 20:
        return out
    sigma = float(r.tail(20).std())
    out["sigma1"] = r2(sigma * 100, 2)
    out["sigma5"] = r2(sigma * (5 ** 0.5) * 100, 2)
    s1, s5 = sigma, sigma * (5 ** 0.5)
    clamp = lambda v: max(0.01, v)
    out["d1"] = {"lo68": r2(clamp(price * (1 - s1))), "hi68": r2(price * (1 + s1)),
                 "lo95": r2(clamp(price * (1 - 2 * s1))), "hi95": r2(price * (1 + 2 * s1))}
    out["w1"] = {"lo68": r2(clamp(price * (1 - s5))), "hi68": r2(price * (1 + s5)),
                 "lo95": r2(clamp(price * (1 - 2 * s5))), "hi95": r2(price * (1 + 2 * s5))}
    return out


def monte_carlo_touch(price, daily, levels, paths=SIM_PATHS, seed=7):
    """احتمال لمس كل دعم/مقاومة خلال 5 و20 يوم بمحاكاة مسارات من التذبذب التاريخي."""
    res = {"paths": 0, "s": [], "r": []}
    r = _ret_series(daily)
    if not price or r is None or len(r) < 40:
        return res
    mu = float(r.tail(60).mean())
    sigma = float(r.tail(60).std())
    if sigma <= 0:
        return res
    rng = random.Random(seed)
    sup = [lv[0] for lv in (levels.get("dS") or [])][:3]
    rst = [lv[0] for lv in (levels.get("dR") or [])][:3]
    hit_s = {lv: {5: 0, 20: 0} for lv in sup}
    hit_r = {lv: {5: 0, 20: 0} for lv in rst}
    done = 0
    for _ in range(paths):
        p = price
        touched_s = {}
        touched_r = {}
        for d in range(1, 21):
            p *= (1 + rng.gauss(mu, sigma))
            for lv in sup:
                if lv not in touched_s and p <= lv:
                    touched_s[lv] = d
            for lv in rst:
                if lv not in touched_r and p >= lv:
                    touched_r[lv] = d
        done += 1
        for lv, d in touched_s.items():
            for h in (5, 20):
                if d <= h:
                    hit_s[lv][h] += 1
        for lv, d in touched_r.items():
            for h in (5, 20):
                if d <= h:
                    hit_r[lv][h] += 1
    if not done:
        return res
    res["paths"] = done
    res["s"] = [{"level": lv, "p5": round(hit_s[lv][5] / done * 100), "p20": round(hit_s[lv][20] / done * 100)} for lv in sup]
    res["r"] = [{"level": lv, "p5": round(hit_r[lv][5] / done * 100), "p20": round(hit_r[lv][20] / done * 100)} for lv in rst]
    return res


def _bounce_stats(daily, level, atr, lookback=120):
    """من تاريخ السهم نفسه: كم مرة قرب من المستوى وارتد 1 ATR قبل ما يكسره 0.5 ATR."""
    if daily is None or daily.empty or not atr or level is None:
        return None
    d = daily.tail(lookback)
    if len(d) < 30:
        return None
    hi = d["High"].to_numpy()
    lo = d["Low"].to_numpy()
    cl = d["Close"].to_numpy()
    near = abs(cl - level) <= atr
    bounces = breaks = 0
    i = 0
    n = len(cl)
    while i < n:
        if near[i]:
            j = i
            up = dn = False
            while j < n and abs(cl[j] - level) <= atr:
                if cl[j] >= level + atr:
                    up = True
                    break
                if cl[j] <= level - 0.5 * atr:
                    dn = True
                    break
                j += 1
            if up:
                bounces += 1
            elif dn:
                breaks += 1
            i = j + 1
        else:
            i += 1
    total = bounces + breaks
    return {"bounces": bounces, "breaks": breaks, "total": total,
            "rate": round(bounces / total * 100) if total else None}


def rebound_block(price, daily, weekly, levels, tech, atr, pos52, cfg):
    """ترتيب الارتداد من الدعم: المسافة بـ ATR، قوة الدعم، احتمال الارتداد، الهدف والإلغاء."""
    out = {"nearest": None, "distAtr": None, "distPct": None, "strength": None,
           "prob": None, "probOwn": None, "probOwnN": None, "target": None, "invalidate": None,
           "rr": None, "state": None, "signals": [], "score": None}
    sup = (levels or {}).get("dS") or []
    res = (levels or {}).get("dR") or []
    if not price or not sup or not atr:
        return out
    lv, touches = sup[0][0], sup[0][1]
    out["nearest"] = lv
    out["distAtr"] = r2((price - lv) / atr, 2)
    out["distPct"] = r2((price - lv) / price * 100, 2)
    out["target"] = res[0][0] if res else None
    out["invalidate"] = r2(lv - 0.5 * atr)
    if out["target"]:
        risk = price - out["invalidate"]
        out["rr"] = r2((out["target"] - price) / risk, 2) if risk > 0 else None

    # الحالة
    if out["distAtr"] is not None and out["distAtr"] < -0.5:
        out["state"] = "دعم مكسور"
    elif out["distAtr"] is not None and out["distAtr"] < 1:
        out["state"] = "قريب من الدعم"
    else:
        out["state"] = "بعيد عن الدعم"

    # قوة الدعم 0-100
    strength = 0.0
    strength += min(touches, 4) / 4 * 40                      # عدد اللمسات
    if tech.get("dma50") and abs(lv - tech["dma50"]) / lv < 0.02:
        strength += 15
    if tech.get("dma200") and abs(lv - tech["dma200"]) / lv < 0.02:
        strength += 15
    if abs(lv - round(lv)) / lv < 0.01:
        strength += 10                                        # رقم صحيح
    wl = (weekly.get("dS") if isinstance(weekly, dict) else None)
    if wl:
        strength += 20                                        # اتفاق اليومي والأسبوعي
    out["strength"] = round(min(strength, 100))

    # احتمال الارتداد من تاريخ السهم
    own = _bounce_stats(daily, lv, atr)
    if own and own["rate"] is not None:
        out["probOwn"] = own["rate"]
        out["probOwnN"] = own["total"]
        out["prob"] = own["rate"]

    # إشارات التأكيد
    sig = []
    rsi = tech.get("rsi14")
    if rsi is not None and rsi < 30:
        sig.append({"k": "up", "label": "RSI تحت 30"})
    if tech.get("vwap") and price > tech["vwap"]:
        sig.append({"k": "up", "label": "السعر فوق VWAP"})
    if tech.get("trend") == "هابط":
        sig.append({"k": "down", "label": "اتجاه هابط تحت المتوسطات"})
    out["signals"] = sig

    # درجة الارتداد = احتمال × قرب × قوة، معدّلة بالإشارات
    if out["prob"] is not None and out["distAtr"] is not None and (out.get("probOwnN") or 0) >= 30:
        prox = max(0.0, min(1.0, 1 - out["distAtr"])) if out["distAtr"] >= 0 else 0.0
        base = (out["prob"] / 100) * prox * (out["strength"] / 100)
        adj = base * (1 + 0.1 * sum(1 if s["k"] == "up" else -1 for s in sig))
        out["score"] = round(max(0.0, min(1.0, adj)) * 100)
    return out


# ============================================================
# 9) مُصدِّر الواجهة الجديدة (نفس شكل JSON اللي بيطلبه كود Claude)
# ============================================================
def fill_last_session(t, info, *frames, now=None):
    """وقت الجلسة وقبل الفتح Yahoo بيبعت شمعة آخر جلسة مقفولة فاضية (أو من غير إقفال)، فالمتوسطات والدعوم بتتحسب من غيرها.
    بنجمّعها من شموع الـ5 دقايق بتاعة نفس اليوم. لو مفيش شموع كفاية الجداول بترجع زي ما هي."""
    now = (now or dt.datetime.now(ET)).astimezone(ET)
    want, phase = bh_session.current("US", now)
    if phase == "open":
        want = bh_session.prev_session("US", want)
    if want >= now.date():          # جلسة النهارده خلصت: شمعتها من Yahoo نفسه
        return frames

    def ok(df):
        return df.empty or any(i.date() == want and num(c) is not None for i, c in df["Close"].tail(4).items())
    if all(ok(f) for f in frames):
        return frames
    try:
        b = t.history(period="5d", interval="5m", prepost=False, auto_adjust=False)
        b = b[[i.astimezone(ET).date() == want for i in b.index]].dropna(subset=["Open", "High", "Low", "Close"])
    except Exception:
        return frames
    if len(b) < 10:
        return frames
    close = float(b["Close"].iloc[-1])
    off, rt = num(info.get("regularMarketPreviousClose")), num(info.get("regularMarketTime"))
    if off and rt and dt.datetime.fromtimestamp(rt, ET).date() > want:   # قبل الفتح الرقم ده متأخر جلسة
        close = off
    row = {"Open": float(b["Open"].iloc[0]), "High": max(float(b["High"].max()), close), "Low": min(float(b["Low"].min()), close),
           "Close": close, "Volume": float(b["Volume"].sum())}
    out = []
    for df in frames:
        if not ok(df):
            df = df[[i.date() != want for i in df.index]]
            idx = pd.DatetimeIndex([pd.Timestamp(want)]).tz_localize(df.index.tz)
            df = pd.concat([df, pd.DataFrame([row], index=idx)]).sort_index()
        out.append(df)
    return tuple(out)


def _bars(daily, n=40):
    if daily is None or daily.empty:
        return []
    out = []
    for idx, r in daily.tail(n).iterrows():
        try:
            out.append([idx.strftime("%Y-%m-%d"), r2(float(r["Open"])), r2(float(r["High"])),
                        r2(float(r["Low"])), r2(float(r["Close"])), int(r["Volume"]) if num(r["Volume"]) else None])
        except Exception:
            continue
    return out


def _support_history(daily, level, atr):
    """touches / holds / breaks / lastTouch لمستوى دعم واحد."""
    if daily is None or daily.empty or not atr or level is None:
        return None
    d = daily.tail(130)
    hi, lo, cl = d["High"].to_numpy(), d["Low"].to_numpy(), d["Close"].to_numpy()
    dates = [x.strftime("%Y-%m-%d") for x in d.index]
    touches = holds = breaks = 0
    last = None
    i = 0
    while i < len(cl):
        if abs(cl[i] - level) <= 0.5 * atr:
            touches += 1
            last = dates[i]
            j, done = i, None
            while j < len(cl) and abs(cl[j] - level) <= atr:
                if cl[j] >= level + 0.5 * atr:
                    done = "hold"
                    break
                if cl[j] <= level - 0.5 * atr:
                    done = "break"
                    break
                j += 1
            if done == "hold":
                holds += 1
            elif done == "break":
                breaks += 1
            i = max(j, i) + 1
        else:
            i += 1
    return {"level": r2(level), "touches": touches, "holds": holds, "breaks": breaks, "lastTouch": last}


def _etf20(sector_etf):
    if not sector_etf:
        return None, None
    try:
        h = yf.download(sector_etf, period="2mo", interval="1d", progress=False, auto_adjust=True)["Close"]
        if len(h) >= 21:
            v = float(h.iloc[-1] / h.iloc[-21] - 1) * 100
            return r2(v, 1), r2(float(h.iloc[-1]))
    except Exception:
        pass
    return None, None


def _spy20():
    try:
        h = yf.download("SPY", period="2mo", interval="1d", progress=False, auto_adjust=True)["Close"]
        if len(h) >= 21:
            return r2(float(h.iloc[-1] / h.iloc[-21] - 1) * 100, 1)
    except Exception:
        pass
    return None


def us_regime():
    """حالة السوق الأمريكي من S&P 500 وVIX. None لو المصدر ما رجّعش: الصفحة بتقول مش معروفة، من غير تخمين."""
    try:
        closes = lambda s, p: [float(x) for x in yf.Ticker(s).history(period=p, interval="1d")["Close"].dropna()]
        try:
            vix = r2(closes("^VIX", "5d")[-1])
        except Exception:
            vix = None
        spx = closes("^GSPC", "1y")
        out = bh_regime.from_closes(spx, vix, note="من S&P 500 وVIX — بيانات Yahoo")
        if out:   # مربعات المؤشرات فوق الصفحة. ناسداك وداو للعرض بس، ومش داخلين في حساب الحالة
            tiles = [bh_regime.tile("S&P 500", spx, vix=vix)]
            for name, sym in (("NASDAQ", "^IXIC"), ("DOW", "^DJI")):
                try:
                    tiles.append(bh_regime.tile(name, closes(sym, "1y")))
                except Exception as e:
                    log(f"  مؤشر {name} مش متاح: {e}")
            out["indices"] = [t for t in tiles if t]
        return out
    except Exception as e:
        log(f"  مؤشر S&P 500 مش متاح: {e}")
        return None


CARD_FIN = (("pe", "pe"), ("pb", "pb"), ("roe", "roe"), ("profitMargin", "pm"), ("revenueGrowth", "rg"),
            ("earningsGrowth", "eg"), ("debtToEquity", "de"), ("currentRatio", "cr"), ("freeCashFlow", "fcf"),
            ("cash", "cash"))


def fund_pub(m):
    """شكل الحقول اللي الكارت بيطبعها، من نفس أرقام الدرجة. اللي مش عندنا بيفضل None — مفيش تخمين."""
    m = m or {}
    out = {}
    for k, src in CARD_FIN:
        v = m.get(src + "Disp") if (src + "Disp") in m else m.get(src)
        out[k] = float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None
    return out


def _attach_sessions(payload, rows, now_et):
    """كل صف: جلسة السعر وجلسة مرجع التغيّر — وما ينفعش سعر لحظي مع تغيّر على إقفال أقدم.

    بيشتغل على الصفوف اللي عندها شموع يومية بس (التحليل العميق + اللي شموعه من الترتيب)،
    وبيسيب الباقي زي ما هو لأننا مش عارفين مرجع تغيّره.
    """
    import session_px
    bars = {}
    for r in rows:
        b = r.get("_bars") or r.get("bars40") or r.get("_hist40")
        if b:
            bars[r.get("t")] = b
    fixed = 0
    for s in payload.get("stocks") or []:
        b = bars.get(s.get("ticker"))
        # وقت السعر من المصدر أدق من مقارنة السعر بآخر إقفال (فرق تقريب بيخلي إقفال أمس يتحسب سعر النهارده)
        if not b or s.get("priceAt"):
            continue
        bs = session_px.basis(s.get("price"), b, now_et)
        if not bs:
            continue
        s["pxSession"] = bs["pxSession"]
        s["chgRef"] = bs["chgRef"]
        if bs.get("chg") is not None:
            old = num(s.get("changePct"))
            if old is None or abs(old - bs["chg"]) > 0.5:
                s["changePct"] = bs["chg"]
                fixed += 1
    if fixed:
        log("  جلسة التغيّر: %d سهم اتصلّح تغيّره على إقفال آخر جلسة مكتملة" % fixed)
    return payload


def _row_session(r, date):
    """(وقت السعر ISO، تاريخ جلسته). صف من غير وقت سعر بياخد تاريخ جلسة الملف."""
    t = num(r.get("priceAt"))
    return (bh_session.iso(dt.datetime.fromtimestamp(t, dt.timezone.utc)) if t else None,
            bh_session.local_date("US", t) or date)


def _day_chg(r, date):
    """نسبة اليوم بس لو سعر السهم من جلسة الملف — سهم موقوف من يومين نسبته مش بتاعة النهارده."""
    return r.get("chg") if _row_session(r, date)[1] == date else None


def drop_not_trading(rows, now=None):
    """يشيل السهم اللي ما اتداولش في الجلسة: VRNS اتشترت الشركة ووقف تداولها، وفضلت على اللوحة بدرجة A.

    أول نص ساعة بنقارن بالجلسة اللي قبلها، لأن سهم ممكن يفتح متأخر. ولو القديم كتير فالعطل في المصدر مش في الأسهم، فبنسيبهم.
    """
    now = now or dt.datetime.now(dt.timezone.utc)
    cur, phase = bh_session.current("US", now)
    et = now.astimezone(ET)
    if phase == "open" and et.hour * 60 + et.minute < 10 * 60:
        cur = bh_session.prev_session("US", cur)
    gone = {r["t"] for r in rows if (bh_session.local_date("US", num(r.get("priceAt"))) or "9999") < cur.isoformat()}
    if not gone:
        return rows
    if len(gone) > max(5, len(rows) * 0.02):
        log(f"::warning::{len(gone)} من {len(rows)} سهم سعرهم أقدم من جلسة {cur} — عطل في المصدر، مفيش حد اتشال")
        return rows
    log(f"  اتشال من اللوحة (ما اتداولش من قبل جلسة {cur}): {', '.join(sorted(gone))}")
    return [r for r in rows if r["t"] not in gone]


def add_premarket_range(rows, now=None):
    """أعلى وأقل ما قبل فتح النهارده لأسهم A وB، من شموع 5 دقايق. سهم ما اتداولش قبل الفتح بيفضل من غير رقم."""
    import preopen_light
    now = now or dt.datetime.now(dt.timezone.utc)
    today = now.astimezone(ET).date()
    if not _is_session_day(today):
        return 0
    picks = [r for r in rows if r.get("grade") in ("A", "B") and r.get("pmH") is None]
    panel = _frame_panel([r["t"] for r in picks], dict(interval="5m", prepost=True, **bh_session.yf_span(now))) if picks else {}
    done = 0
    for r in picks:
        try:
            q = preopen_light.premarket_quote(panel.get(r["t"]), today)
        except Exception as e:
            log(f"  تحذير: ما قبل الفتح لـ {r['t']}: {e}")
            continue
        if q:
            r["pmH"], r["pmL"] = r2(q["pmHigh"]), r2(q["pmLow"])
            done += 1
    return done


def api_scan(rows, spy20, universe_total=None, detailed=None, unranked=None, ranked=None, detailed_tickers=None):
    """شكل scanPrompt: قائمة الأسهم + SPY 20 يوم."""
    now = dt.datetime.now(ET)
    state, note = session_state(now)
    # وقت البيانات اللي استُخدمت فعلاً، مش وقت توليد الملف
    _last = last_session_date(now)
    _stamp = (_last.strftime("%Y-%m-%d") + " 16:00") if state == "closed" else now.strftime("%Y-%m-%d %H:%M")
    _cur, _phase = bh_session.current("US", now)
    # تاريخ الجلسة من أوقات الأسعار نفسها: فحص جاب أسعاره 09:20 وكتب الملف 09:40 أسعاره لسه بتاعة أمس
    _dates = [d for d in (bh_session.local_date("US", num(r.get("priceAt"))) for r in rows) if d]
    _date = max(set(_dates), key=_dates.count) if _dates else _cur.isoformat()
    if _date < _cur.isoformat():
        _phase, state = "closed", ("premarket" if state == "premarket" else "closed")
        _last = dt.date.fromisoformat(_date)
        note = note if state == "premarket" else _session_label(_last)
        _stamp = _date + " 16:00" if state == "closed" else _stamp
    _times = [t for t in (num(r.get("priceAt")) for r in rows) if t]
    _pt = dt.datetime.fromtimestamp(max(_times), dt.timezone.utc) if _times else None
    # إجراءات مؤسسية: للأسهم اللي ممكن تدخل قايمة ما قبل الفتح (10%+ وسعر 1–20) بنجيب السبليت من مصدره
    _cand = [r for r in rows if not r.get("split") and (r.get("chg") or 0) >= 10 and 1 <= (r.get("price") or 0) <= 20]
    for _r in _cand[:30]:
        try:
            _sp = recent_split(yf.Ticker(_r["t"]))
        except Exception:
            _sp = None
        if _sp:
            _r["split"] = _sp
            log(f"  إجراء مؤسسي: {_r['t']} {_sp['kind']} {_sp['ratio']} نافذ {_sp['date']}")
    _payload = {
        "generated_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "rulesVersion": RULES_VERSION, "levelsRule": LEVELS_RULE,
        "asOf": _stamp + " ET — " + note,
        "session": state,
        # الأسعار هنا regularMarketPrice: قبل الفتح دي أسعار الجلسة اللي فاتت، والتاريخ بيقول كده
        "dataSession": bh_session.block("US", _date, "closed" if _phase == "premarket" else _phase, _pt),
        "spy20d": spy20,
        "regime": us_regime(),
        "universe": universe_total if universe_total is not None else len(rows),
        "published": len(rows),
        "detailed": detailed,
        "detailedTickers": detailed_tickers or [],
        "ranked": ranked,
        "unranked": unranked or [],
        "picks": [{
            "t": r["t"], "name": r.get("name") or "", "price": r.get("price"), "chg": _day_chg(r, _date),
            "priceDate": _row_session(r, _date)[1], "chgDate": _date,
            "grade": r.get("grade"), "newScore": r.get("newScore"), "newRank": r.get("newRank"),
            "atr": (r.get("plan") or {}).get("riskPerShare", 0) / 2 if r.get("plan") else r.get("atr"),
            "stop": (r.get("plan") or {}).get("stop"), "target": (r.get("plan") or {}).get("target"),
            "rr": (r.get("plan") or {}).get("rr"), "horizon": (r.get("plan") or {}).get("maxDays"),
            "targetFrame": (r.get("plan") or {}).get("targetFrame"), "capital": (r.get("plan") or {}).get("capital"),
            "size": (r.get("plan") or {}).get("size"), "rel": r.get("rel"), "dollar20": r.get("dollar"),
            # مستويات الدعم والمقاومة: نفس أرقام الخطة، عشان سطر القراءة يشتغل على كارت ما قبل الفتح
            "levels": {k: r.get("levels", {}).get(k) for k in ("dS", "dR", "wS", "wR")},
            "planWhy": r.get("planWhy"), "noTarget": r.get("noTarget"),
            "noData": r.get("rulesFin") is None, "newsChecked": bool(r.get("newsChecked")),
            "fin": r.get("rulesFin"), "noFundWhy": r.get("noFundWhy"),
            "dilution": bool(r.get("dilution")), "newsNegative": bool(r.get("newsNegative")),
        } for r in rows if r.get("grade") in ("A", "B")],
        "top5": [{
            "t": r["t"], "name": r.get("name") or "", "grade": r.get("grade"),
            "newScore": r.get("newScore"), "newRank": r.get("newRank"),
            "price": r.get("price"), "stop": (r.get("plan") or {}).get("stop"),
            "target": (r.get("plan") or {}).get("target"), "atr": r.get("atr"),
        } for r in sorted([x for x in rows if x.get("grade") in ("A", "B") and x.get("newsChecked")],
                          key=lambda x: (-(x.get("newRank") or 0), -(x.get("newScore") or 0)))[:5]],
        "stocks": [{
            "ticker": r["t"], "name": r["name"], "price": r["price"], "changePct": _day_chg(r, _date),
            "priceAt": _row_session(r, _date)[0], "priceDate": _row_session(r, _date)[1], "chgDate": _date,
            "pxSession": _row_session(r, _date)[1], "chgRef": bh_session.ref_session("US", _row_session(r, _date)[1]),
            "volume": r["vol"], "avgVolume": r["avg"], "relVolume": r["rel"], "marketCap": r["mcap"],
            "headline": "", "newsUrl": None,
            "newScore": r.get("newScore"), "newRank": r.get("newRank"), "score": r.get("score"),
            "grade": r.get("grade"), "fin": (r.get("rulesFin") if r.get("rulesFin") is not None else r.get("score")),
            "gradeWhy": r.get("gradeWhy") or [], "noData": r.get("rulesFin") is None,
            "atrPct": r.get("atrPct"), "hi52": r.get("hi52"), "dollar20": r.get("dollar"),
            "atr": r.get("atr"), "plan": r.get("plan"),
            **({"maPlan": r["maPlan"], "maWhy": r["maWhy"]} if "maPlan" in r else {}),
            "nextEarnings": r.get("nextEarnings"),
            "finSource": r.get("finSource"), "finFacts": r.get("finFacts"),
            # متوسطات السهم نفسه من تاريخه اليومي المنشور، عشان الكارت يعرض رقم منشور مش محسوب في الصفحة
            "close": (r.get("_sma") or {}).get("close"), "sma20": (r.get("_sma") or {}).get("sma20"),
            "sma50": (r.get("_sma") or {}).get("sma50"),
            # ما قبل الافتتاح: الكارت محتاجها عشان يعرض قايمة قبل الفتح من اللوحة نفسها
            "pmHigh": r.get("pmH"), "pmLow": r.get("pmL"), "split": r.get("split"),
            # مدى اليوم والسنة لكل صف: كانوا في ملف التحليل العميق بس (12 سهم)، والكارت بيقرا من اللوحة
            "dayHigh": r.get("hi"), "dayLow": r.get("lo"), "week52High": r2(r.get("high52")), "week52Low": r2(r.get("low52")),
            "levels": {k: (r.get("levels") or {}).get(k) for k in ("dS", "dR", "wS", "wR")},
            "planWhy": r.get("planWhy"),
            "avgVol10d": r.get("avg"), "session": r.get("session"),
            # النسب المالية اللي الكارت بيطبعها — من نفس مصدر الدرجة، مش محسوبة في الصفحة
            "fundamentals": (r.get("_fund") or fund_pub(None)),
        } for r in rows],
        "sources": [{"title": "Yahoo Finance", "url": "https://finance.yahoo.com/markets/most-active/"}],
    }
    return _attach_sessions(_payload, rows, now)


def api_fund(row):
    """شكل fundPrompt لسهم واحد من بياناتنا الحقيقية."""
    m = row.get("m") or {}
    tech = row.get("tech") or {}
    lv = row.get("levels") or {}
    news = row.get("news") or []
    verdict = "none"
    if news:
        vs = [x.get("verdict") for x in news]
        verdict = "negative" if "negative" in vs else "positive" if "positive" in vs else "neutral"
    rating = None
    rec = m.get("rec")
    if rec is not None:
        rating = "buy" if rec <= 2 else "hold" if rec <= 3.5 else "sell"
    sh = row.get("supportHistory")
    return {
        "name": row.get("name"),
        "priceA": {"value": row.get("price"), "source": "Yahoo Finance (quote)"},
        "priceB": {"value": (row.get("dual") or {}).get("otherPrice"), "source": "Yahoo Finance (fast_info)"},
        "changePct": row.get("chg"), "volume": row.get("vol"), "avgVolume": row.get("avg"),
        "dayHigh": row.get("dayH"), "dayLow": row.get("dayL"),
        "premarketHigh": row.get("pmH"), "premarketLow": row.get("pmL"),
        "week52High": row.get("h52"), "week52Low": row.get("l52"), "marketCap": row.get("mcap"),
        "float": row.get("floatShares"), "shortInterestPct": (row.get("shortPct") or None),
        "fundamentals": {
            "profitMargin": m.get("pm"), "revenueGrowth": m.get("rg"), "earningsGrowth": m.get("eg"),
            "debtToEquity": m.get("de"), "currentRatio": m.get("cr"), "freeCashFlow": m.get("fcf"),
            "operatingCashFlow": m.get("ocf"), "cash": m.get("cash"),
            "forwardEpsGrowth": m.get("egFwd"), "analystRating": rating,
        },
        "sec": {"dilution": bool(m.get("dilution")), "reverseSplit12m": bool(row.get("reverseSplit")),
                "haltedToday": bool(row.get("halt")),
                "filings": [{"form": f["form"], "date": f["date"], "url": f["url"], "note": ""} for f in (row.get("filings") or [])]},
        "nextEarnings": (row.get("earnings") or {}).get("nextEarnings"),
        "borrow": {"available": None, "feePct": None, "source": ""},
        "fundamentalNotes": "",
        "news": [{"title": x.get("title"), "date": (x.get("when") or "")[:10], "hoursAgo": x.get("hoursAgo"),
                  "url": x.get("url"), "sentiment": x.get("verdict"),
                  "impactFinancials": x.get("fin"), "impactPrice": x.get("prc")} for x in news],
        "newsVerdict": verdict,
        "newsImpactFinancials": " | ".join(sorted({x.get("fin") for x in news if x.get("fin")}))[:300],
        "newsImpactPrice": " | ".join(sorted({x.get("prc") for x in news if x.get("prc")}))[:300],
        "levels": {"dailySupport": [p for p, _ in (lv.get("dS") or [])],
                   "dailyResistance": [p for p, _ in (lv.get("dR") or [])],
                   "weeklySupport": [p for p, _ in (lv.get("wS") or [])],
                   "weeklyResistance": [p for p, _ in (lv.get("wR") or [])]},
        "levelsBasis": "قمم وقيعان حقيقية: يومي من آخر 6 شهور، أسبوعي من آخر 3 سنين",
        "supportHistory": sh,
        "sources": [{"title": "Yahoo Finance", "url": f"https://finance.yahoo.com/quote/{row.get('t')}"}],
    }


def api_tech(row, bars, spy20, etf, etf20):
    tech = row.get("tech") or {}
    return {
        "bars": bars, "ma50": tech.get("dma50"), "ma200": tech.get("dma200"),
        "vwapToday": tech.get("vwap"), "atr14": tech.get("atr"),
        "sectorEtf": etf or "", "sectorEtf20d": etf20, "spy20d": spy20, "impliedVol": None,
        "sources": [{"title": "Yahoo Finance historical", "url": f"https://finance.yahoo.com/quote/{row.get('t')}/history"}],
    }


# ============================================================
# 5) تحليل سهم واحد
# ============================================================
# عطل البورصة الأمريكية (NYSE) — أي يوم هنا مش جلسة تداول
US_HOLIDAYS = {
    "2025-01-01", "2025-01-20", "2025-02-17", "2025-04-18", "2025-05-26", "2025-06-19",
    "2025-07-04", "2025-09-01", "2025-11-27", "2025-12-25",
    "2026-01-01", "2026-01-19", "2026-02-16", "2026-04-03", "2026-05-25", "2026-06-19",
    "2026-07-03", "2026-09-07", "2026-11-26", "2026-12-25",
    "2027-01-01", "2027-01-18", "2027-02-15", "2027-03-26", "2027-05-31", "2027-06-18",
    "2027-07-05", "2027-09-06", "2027-11-25", "2027-12-24",
}
AR_WD = {0: "الاثنين", 1: "الثلاثاء", 2: "الأربعاء", 3: "الخميس", 4: "الجمعة", 5: "السبت", 6: "الأحد"}
AR_MO = {1: "يناير", 2: "فبراير", 3: "مارس", 4: "أبريل", 5: "مايو", 6: "يونيو",
         7: "يوليو", 8: "أغسطس", 9: "سبتمبر", 10: "أكتوبر", 11: "نوفمبر", 12: "ديسمبر"}


def _is_session_day(d):
    return d.weekday() < 5 and d.isoformat() not in US_HOLIDAYS


def last_session_date(now_et):
    """آخر جلسة تداول فعلية: النهارده لو يوم تداول وعدّى 9:30، وإلا آخر يوم تداول قبله."""
    d = now_et.date()
    if _is_session_day(d) and now_et.time() >= dt.time(9, 30):
        return d
    d -= dt.timedelta(days=1)
    while not _is_session_day(d):
        d -= dt.timedelta(days=1)
    return d


def _session_label(d):
    return f"آخر جلسة: {AR_WD[d.weekday()]} {d.day} {AR_MO[d.month]}"


def session_state(now_et):
    d = now_et.date()
    t = now_et.time()
    if not _is_session_day(d):
        return "closed", _session_label(last_session_date(now_et))
    if dt.time(4, 0) <= t < dt.time(9, 30):
        return "premarket", "بيانات جلسة ما قبل الافتتاح"
    # نص يوم (زي 24 ديسمبر) بيقفل 13:00، وكانت اللوحة بتقول «السوق مفتوح» لحد 16:00
    if t >= dt.time(9, 30) and t.hour * 60 + t.minute < bh_session.close_min("US", d):
        return "open", "السوق مفتوح — بيانات لحظية قد تتأخر ~15 دقيقة"
    return "closed", _session_label(last_session_date(now_et))


def analyze(sym, cfg, base=None):
    base = dict(base or {})
    t = yf.Ticker(sym)
    # إعادة محاولة بفاصل زمني قبل ما نستسلم: الحقول المالية كلها بتيجي من النداء ده
    try:
        info = yf_retry(lambda: (t.info or {}), tries=3, wait=8, what="info " + str(sym))
    except Exception:
        info = {}
    if not info:
        log(f"  ⚠️ info فاضي لـ {sym} بعد 3 محاولات — الحقول المالية هتطلع غير متاحة للسهم ده")
    price = num(base.get("price")) or num(info.get("currentPrice")) or num(info.get("regularMarketPrice"))

    m = {
        "pm": num(info.get("profitMargins")),
        "rg": num(info.get("revenueGrowth")),
        "eg": num(info.get("earningsGrowth")),
        "de": (num(info.get("debtToEquity")) / 100.0) if num(info.get("debtToEquity")) is not None else None,
        "cr": num(info.get("currentRatio")),
        "fcf": num(info.get("freeCashflow")),
        "ocf": num(info.get("operatingCashflow")),
        "cash": num(info.get("totalCash")),
        "egFwd": num(info.get("earningsQuarterlyGrowth")) if num(info.get("earningsGrowth")) is None else None,
        "rec": num(info.get("recommendationMean")),
        "target": num(info.get("targetMeanPrice")),
        "fwdEps": num(info.get("forwardEps")),
        "trlEps": num(info.get("trailingEps")),
    }
    if m["egFwd"] is None:
        fwd, trl = m["fwdEps"], m["trlEps"]
        if fwd is not None and trl not in (None, 0):
            m["egFwd"] = (fwd / trl - 1) if trl > 0 else None

    # الأخبار
    news = parse_news(t, cfg["NEWS_DAYS"])
    chg = num(base.get("chg"))
    rel = num(base.get("rel"))
    if (not news) and chg is not None and abs(chg) > 20 and (rel is None or rel >= cfg["MIN_REL_VOLUME"]):
        extra = find_more_news(sym, info.get("longName") or info.get("shortName") or sym, cfg)
        seen = {n["title"] for n in news}
        news += [n for n in extra if n["title"] not in seen]
    for n in news:
        v, fi, pi = classify_news_item(n)
        n["verdict"], n["fin"], n["prc"] = v, fi, pi

    dil, dil_hits = dilution_risk(news)
    m["dilution"] = dil

    # الأسعار والمستويات
    try:
        daily = t.history(period="6mo", interval="1d", auto_adjust=False)
        weekly = t.history(period="3y", interval="1wk", auto_adjust=False)
    except Exception:
        daily = weekly = pd.DataFrame()
    year = pd.DataFrame()
    try:
        year = t.history(period="1y", interval="1d", auto_adjust=False)
    except Exception:
        pass
    if price is None and not daily.empty:
        price = float(daily["Close"].iloc[-1])

    daily, year = fill_last_session(t, info, daily, year)

    levels = {"dS": [], "dR": [], "wS": [], "wR": []}
    if price:
        levels["dS"], levels["dR"] = support_resistance(daily, price, 3, 0.02, cfg["LEVELS_PER_SIDE"])
        levels["wS"], levels["wR"] = support_resistance(weekly, price, 2, 0.035, cfg["LEVELS_PER_SIDE"])

    h52 = l52 = pos = None
    src = year if not year.empty else daily
    if not src.empty:
        h52, l52 = r2(float(src["High"].max())), r2(float(src["Low"].min()))
        if price and h52 and l52 and h52 > l52:
            pos = r2((price - l52) / (h52 - l52) * 100, 1)

    day_h = num(base.get("hi"))
    day_l = num(base.get("lo"))
    if day_h is None and not daily.empty:
        day_h, day_l = r2(daily["High"].iloc[-1]), r2(daily["Low"].iloc[-1])
    pm_h, pm_l = premarket_range(t)

    # فحوصات إضافية تلقائية
    tech = tech_block(t, year if not year.empty else daily, sym, cfg)
    m["above"] = None
    if tech["dma50"] and tech["dma200"] and price:
        m["above"] = int(price > tech["dma50"]) + int(price > tech["dma200"])
    m["rsSpy"] = tech["rsSpy"]
    filings = sec_filings(sym, 90)
    offering_forms = [f for f in (filings or []) if f["form"].startswith(("S-1", "S-3", "424B", "F-3"))]
    if offering_forms:
        m["dilution"] = True
    earnings = earnings_block(t, info)
    splits = splits_block(t)
    halt = halt_block(sym)
    dual = second_source(sym)
    conflict = None
    if dual and price and dual.get("price"):
        diff = abs(dual["price"] - price) / price * 100
        conflict = {"otherPrice": r2(dual["price"]), "diffPct": r2(diff, 1), "source": dual.get("source", "Yahoo fast_info")}
    flt = num(info.get("floatShares"))
    short_pct = num(info.get("shortPercentOfFloat"))
    short_ratio = num(info.get("shortRatio"))

    score, items, got_w, total_w = score_metrics(m)
    cat, cat_key = classify(score, cfg["LONG_SCORE"], cfg["SHORT_SCORE"])

    badges = []
    if conflict and conflict["diffPct"] is not None and conflict["diffPct"] > 3:
        badges.append({"k": "conflict", "label": "بيانات متضاربة"})
    if flt is not None and flt < 20_000_000:
        badges.append({"k": "float", "label": "Float صغير"})
    if offering_forms:
        badges.append({"k": "sec", "label": "طرح/مستند SEC"})
    if splits:
        badges.append({"k": "split", "label": "Reverse split"})
    if halt:
        badges.append({"k": "halt", "label": "إيقاف تداول"})
    if earnings.get("daysToEarnings") is not None and 0 <= earnings["daysToEarnings"] < 7:
        badges.append({"k": "earn", "label": "نتايج قريبة"})

    hist = year if not year.empty else daily
    forecast = forecast_ranges(price, hist)
    mc = monte_carlo_touch(price, hist, levels)
    rebound = rebound_block(price, daily, {"dS": levels.get("wS") or []}, levels, tech,
                            tech.get("atr"), pos, cfg)
    bars40 = _bars(hist, 40)
    sup0 = (levels.get("dS") or [[None]])[0][0]
    sup_hist = _support_history(daily, sup0, tech.get("atr"))
    etf20, _ = _etf20(tech.get("sectorEtf"))

    now_et = dt.datetime.now(ET)
    state, note = session_state(now_et)
    as_of = None
    rt = info.get("regularMarketTime")
    if isinstance(rt, (int, float)):
        try:
            as_of = dt.datetime.fromtimestamp(rt, ET).strftime("%Y-%m-%d %H:%M")
        except Exception:
            as_of = None

    return {
        "t": sym.upper(),
        "name": info.get("longName") or info.get("shortName") or base.get("name") or sym,
        "sector": info.get("sector"),
        "exchange": info.get("exchange"),
        "price": r2(price), "chg": r2(chg), "vol": base.get("vol"), "avg": base.get("avg"), "rel": r2(rel),
        "mcap": base.get("mcap"),
        "pmH": pm_h, "pmL": pm_l, "dayH": r2(day_h), "dayL": r2(day_l),
        "h52": h52, "l52": l52, "pos": pos,
        "score": score, "cat": cat, "catKey": cat_key,
        "items": [[n, s, w] for n, s, w in items],
        "weightAvail": r2(got_w, 1), "weightTotal": r2(total_w, 1),
        "m": m,
        "news": [{"title": n["title"], "url": n["url"], "provider": n["provider"],
                  "when": n["when"].astimezone(ET).strftime("%Y-%m-%d %H:%M") if n["when"] else "",
                  "hoursAgo": r2((dt.datetime.now(dt.timezone.utc) - n["when"]).total_seconds() / 3600, 1) if n["when"] else None,
                  "verdict": n["verdict"], "fin": n["fin"], "prc": n["prc"]} for n in news],
        "dilutionHits": dil_hits,
        "levels": levels,
        "bars40": bars40, "supportHistory": sup_hist, "sectorEtf20d": etf20,
        "rebound": (rebound or {}).get("score"),
        "reboundDetail": rebound,
        "forecast": forecast,
        "mc": mc,
        "tech": tech, "filings": filings or [], "offeringForms": [f["form"] for f in offering_forms],
        "earnings": earnings, "reverseSplit": splits, "halt": halt, "dual": conflict,
        "floatShares": flt, "shortPct": short_pct, "shortRatio": short_ratio,
        "borrow": None, "badges": badges, "dollar": base.get("dollar"),
        "asOf": as_of, "session": state, "sessionNote": note,
        "sources": [{"label": "Yahoo Finance", "url": f"https://finance.yahoo.com/quote/{sym.upper()}"}],
    }


def write_excel(rows, path):
    """ملف Excel للتحليل الكامل (اختياري)."""
    try:
        flat = []
        for r in rows:
            m = r.get("m") or {}
            flat.append({
                "السهم": r["t"], "الشركة": r["name"], "القطاع": r.get("sector"), "السعر": r.get("price"),
                "التغير %": r.get("chg"), "الحجم النسبي": r.get("rel"), "الدرجة": r.get("score"),
                "التصنيف": r.get("cat"), "هامش الربح": m.get("pm"), "نمو الإيرادات": m.get("rg"),
                "نمو الأرباح": m.get("eg"), "الدين/حقوق الملكية": m.get("de"), "نسبة التداول": m.get("cr"),
                "التدفق النقدي الحر": m.get("fcf"), "التدفق التشغيلي": m.get("ocf"), "النقدية": m.get("cash"),
                "نمو الأرباح المتوقع": m.get("egFwd"), "رأي المحللين": m.get("rec"),
                "أعلى 52 أسبوع": r.get("h52"), "أقل 52 أسبوع": r.get("l52"), "موقع السعر %": r.get("pos"),
                "أعلى ما قبل الافتتاح": r.get("pmH"), "أقل ما قبل الافتتاح": r.get("pmL"),
                "عدد الأخبار": len(r.get("news") or []),
                "أحدث خبر": (r.get("news") or [{}])[0].get("title", "") if r.get("news") else "",
            })
        pd.DataFrame(flat).to_excel(path, index=False, sheet_name="التحليل الكامل")
    except Exception as e:
        log(f"تعذر كتابة ملف Excel ({e})")


def refresh_one_index(site):
    """يحافظ على ملفات الأسهم المحللة يدوياً بين التشغيلات (data/one/index.txt)."""
    d = os.path.join(site, "data", "one")
    os.makedirs(d, exist_ok=True)
    files = [f for f in os.listdir(d) if f.endswith(".json")]
    files.sort(key=lambda f: os.path.getmtime(os.path.join(d, f)), reverse=True)
    keep = files[:40]
    for f in files[40:]:
        try:
            os.remove(os.path.join(d, f))
        except OSError:
            pass
    with open(os.path.join(d, "index.txt"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(keep) + ("\n" if keep else ""))


def clean(v):
    if isinstance(v, dict):
        return {k: clean(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [clean(x) for x in v]
    if isinstance(v, (np.integer,)):
        return int(v)
    if isinstance(v, (np.floating, float)):
        return None if (math.isnan(v) or math.isinf(v)) else round(float(v), 4)
    if isinstance(v, (dt.datetime, pd.Timestamp)):
        return v.isoformat()
    if isinstance(v, (np.bool_, bool)):
        return bool(v)
    return v


def publish_json(path, payload, rows=None, min_rows=1, min_ratio=None, board=False):
    """نشر ذرّي: مفيش استبدال لملف منشور بملف فاضي أو بجلسة أقدم أو بلوحة أصغر.

    board=True لأي ملف هو لوحة الموقع (scan.json): لو الجديد جاي من جلسة ما قبل
    الافتتاح، أو عدد أسهمه أقل بكتير من المنشور، بيتكتب في ملف لوحده واللوحة
    المنشورة تفضل زي ما هي.
    """
    try:
        old = json.load(open(path, encoding="utf-8"))
    except Exception:
        old = None
    if rows is not None and len(rows) < min_rows:
        log(f"  مش بنستبدل {os.path.basename(path)}: مفيش صفوف كفاية ({len(rows)})")
        return False
    n_old = len((old or {}).get("stocks") or [])
    n_new = len(payload.get("stocks") or [])
    asof = str(payload.get("asOf") or "")
    if board and old and n_old >= 200:
        if "ما قبل الافتتاح" in asof or "premarket" in asof.lower():
            # البايلود ده أسعاره إغلاق أمس، فما بيتكتبش كملف ما قبل فتح: preopen_light.py هو الكاتب الوحيد له
            log(f"  فحص قبل الافتتاح: لوحة الجلسة المغلقة ({n_old} سهم) فضلت منشورة")
            return False
        if min_ratio is not None and n_new < n_old * min_ratio:
            side = path[:-5] + "_partial.json" if path.endswith(".json") else path + "_partial.json"
            write_json(side, payload)
            log(f"  مش بنستبدل {os.path.basename(path)}: {n_new} سهم مقابل {n_old} منشور — اتحفظت في {os.path.basename(side)}")
            return False
    new_d = asof[:10]
    old_d = str((old or {}).get("asOf") or "")[:10]
    if old and old_d and new_d and new_d < old_d:
        log(f"  مش بنستبدل {os.path.basename(path)}: الجديد ({new_d}) أقدم من المنشور ({old_d})")
        return False
    tmp = path + ".tmp"
    write_json(tmp, payload)
    os.replace(tmp, path)
    return True


def publish_ciks(site):
    """قايمة التكر ← CIK من ملف SEC اللي الفحص نزّله أصلاً: الـWorker بيقراها من الموقع لأن www.sec.gov بيرفضه."""
    if SEC_TICKERS:
        write_json(os.path.join(site, "data", "api", "cik.json"), {"ciks": SEC_TICKERS})


def movers_now():
    """تكرات قوايم الحركة عند Yahoo دلوقتي. قايمة وقعت بتتساب، والباقي بيكمل."""
    import filings_feed
    out = []
    for name in filings_feed.LISTS:
        try:
            for q in (_screen_call(name, 100) or {}).get("quotes", []):
                if q.get("symbol") and (q.get("quoteType") or "EQUITY") == "EQUITY":
                    out.append(q["symbol"].upper())
        except Exception as e:
            log(f"  إفصاحات SEC: قايمة {name} ما رجعتش ({str(e)[:80]})")
    return out


def filings_start(site, rows):
    """إفصاحات SEC لأسهم الحركة وأسهم اللوحة (filings_feed.py). أسهم Advanced بتتسجل من adv_scan بعدها."""
    global _FILINGS
    try:
        import filings_feed
        import takeovers
        _FILINGS = filings_feed.Feed(site, deals=takeovers.Takeovers(site))
        _FILINGS.read_market(_sec_get, lambda u: _sec_get(u, as_json=False), log=log)
        sec_cik("AAPL")          # بينزّل قايمة الـCIK لو لسه
        _FILINGS.refresh(movers_now() + [r["t"] for r in rows if r.get("grade") in ("A", "B")], [r["t"] for r in rows], {r["t"] for r in adv_pool(rows)},
                         lambda t: SEC_TICKERS.get(t) or SEC_TICKERS.get(t.replace(".", "-")), _sec_get, log=log)
    except Exception as e:
        log("  تحذير: إفصاحات SEC ما اتقرتش: %s" % e)


def takeovers_finish(rows):
    """علامة الاستحواذ (takeovers.py): بعد adv_scan، لما كل ردود SEC بتاعة الرن تكون اتسجلت. عطل هنا ما يوقفش النشر."""
    deals = _FILINGS.deals
    if deals is None:
        return
    try:
        deals.resolve(lambda u: _sec_get(u, as_json=False), _sec_get, log=log,
                      first=[r["t"] for r in rows if r.get("grade") in ("A", "B")],
                      prices={r["t"]: num(r.get("price")) for r in rows})
        deals.save(write_json)
    except Exception as e:
        log("::warning::علامات الاستحواذ ما اتحدثتش: %s" % e)


def accum_list(rows, cfg):
    """قايمة مود «تجميع» (accum.py) من شموع الترتيب نفسها. السهم اللي عليه خبر طرح أسهم بيخرج زي قايمة A/B."""
    import accum
    session, _ = accum.last_done("US")
    src = [{"t": r["t"], "name": r.get("name"), "bars": r.get("_year"), "fin": r.get("rulesFin"),
            "dilution": r.get("dilution")} for r in rows]
    out = accum.build(src, "US", session)
    out["recent"] = accum.recent(src, "US", session)
    by = {r["t"]: r for r in rows}
    check_picks(rows, cfg, [by[s["t"]] for s in out["stocks"] if "newsChecked" not in by[s["t"]]])
    out["stocks"] = [s for s in out["stocks"] if not by[s["t"]].get("dilution")]
    log(f"  تجميع: {len(out['stocks'])} سهم بدأ يطلع في جلسة {session} (من {out['checked']} سهم ليه شموع)")
    return out


def publish_board(site, scan, rows):
    """ينشر اللوحة، وبعدها بس يسجّل الجلسة في سجل التجميد: قايمة اترفضت ما تتسجلش."""
    if not publish_json(os.path.join(site, "data", "api", "scan.json"), scan, rows=rows, min_ratio=0.5, board=True):
        log("  سجل التجميد: مفيش تسجيل — اللوحة نفسها ما اتنشرتش")
        return False
    try:
        import freeze_log
        build = (os.environ.get("GITHUB_SHA") or "")[:7] or "local"
        # المخزن الدائم: data/freeze جوه الريبو (بيتكوميت على main بعد النشر) — مش مجلد الموقع
        store = freeze_log.default_store()
        if not freeze_log.index_files(store):
            n, skip, err = freeze_log.carry(store, os.environ.get("BH_LIVE_BASE") or freeze_log.LIVE_BASE)
            if err:
                log("  ::notice:: سجل التجميد: المخزن فاضي والنقل من الحي ما اشتغلش (%s)" % err)
            elif n or skip:
                log("  سجل التجميد: bootstrap — نقلت %d من الحي · تخطيت %d" % (n, len(skip)))
        path, why = freeze_log.write(site, scan, build)
        log("  سجل التجميد: %s" % (os.path.basename(path) if path else "مفيش تسجيل — %s" % why))
    except Exception as e:
        log("  تحذير: سجل التجميد ما اتكتبش: %s" % e)
    return True


def _plus_months(d, n=2):
    y = d.year + (d.month - 1 + n) // 12
    m = (d.month - 1 + n) % 12 + 1
    leap = (y % 4 == 0 and (y % 100 != 0 or y % 400 == 0))
    last = [31, 29 if leap else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m - 1]
    return dt.date(y, m, min(d.day, last))


# بيتغيّر لما مدخلات التقدير تتغيّر: السجل القديم بيتأرشف والقياس بيبدأ من جديد.
# sec-2 = هامش الربح والنمو من آخر سنة مالية فعلاً (قبل كده 17 من 48 سهم A/B هامشهم كان بعيد عن المنشور في ياهو)
BASELINE = "sec-2"


def _freeze(day):
    # الساعة بتبدأ من يوم أول تشغيل بمصدر SEC، مش من تاريخ الجلسة المسجلة
    d0 = dt.datetime.now(ET).date()
    return {"start": d0.isoformat(), "end": _plus_months(d0).isoformat(), "baseline": "SEC primary financials",
            "first_session_recorded": day,
            "note": ("two months with no change to the universe, the ranking, the filters, the exits or the sizing; only bug fixes "
                     "that cannot change which names are selected or how they are graded are allowed. The clock was restarted on the "
                     "switch to SEC as the primary financials source, because the backtest the rules came from was built on SEC data. "
                     "The earlier Yahoo-primary baseline (first session 2026-12-18) is recorded in data/api/paper_history.json; "
                     "no session produced under the old baseline is carried into these books")}


def _fetch_published(name):
    """السجل الورقي بيتبني تراكمي: كل تشغيل بيقرأ المنشور من الموقع قبل ما يضيف جلسة النهارده."""
    import urllib.request
    try:
        url = "https://screenerlabs.github.io/screener/data/api/" + name
        with urllib.request.urlopen(url, timeout=20) as f:
            return json.load(f)
    except Exception:
        return None


def _book_open(site, path, day, published_name=None):
    """بيفتح سجل ورقي: لو السجل القديم اتحسب بمصدر مالي تاني (ياهو)، بيتأرشف في paper_history.json والسجل يبدأ من جديد."""
    try:
        with open(path, encoding="utf-8") as f:
            logd = json.load(f)
    except Exception:
        logd = {"days": []}
    if not logd.get("days") and published_name:
        remote = _fetch_published(published_name)
        if remote and remote.get("days"):
            logd = remote
            log(f"  سجل الورق: قريت {len(remote['days'])} جلسة منشورة قبل الإضافة")
    if logd.get("days") and logd.get("baseline") != BASELINE:
        hist_path = os.path.join(site, "data", "api", "paper_history.json")
        try:
            with open(hist_path, encoding="utf-8") as f:
                hist = json.load(f)
        except Exception:
            hist = {"archives": []}
        hist.setdefault("archives", []).append({"file": os.path.basename(path), "archived_at": dt.datetime.now(ET).isoformat(),
                                                "why": "graded on an earlier financials baseline (%s)" % logd.get("baseline"), "log": logd})
        write_json(hist_path, hist)
        logd = {"days": []}
    logd["baseline"] = BASELINE
    if not logd.get("freeze"):            # بداية الفترة بتتكتب مرة واحدة — كانت بتتجدد كل تشغيل فالشهرين ما بيخلصوش
        logd["freeze"] = _freeze(day)
    return logd


def top5_log(site, rows, cfg=None):
    cfg = cfg or {}
    """سجل ورقي لأعلى 5 أسهم كل جلسة بالسيرفر — يتكتب مرة واحدة لكل جلسة، بعد الإغلاق بس."""
    now = dt.datetime.now(ET)
    state, _ = session_state(now)
    if state != "closed":
        return
    day = last_session_date(now).isoformat()
    # سجل فلتر التكلفة اتشال بقرار المستخدم — بنمسح الملف القديم لو موجود
    try:
        _old3 = os.path.join(site, "data", "api", "paper_costfilter.json")
        if os.path.exists(_old3):
            os.remove(_old3)
    except Exception:
        pass
    path = os.path.join(site, "data", "api", "paper_top5.json")
    logd = _book_open(site, path, day, "paper_top5.json")
    days = logd.get("days") or []
    if any(d.get("date") == day for d in days):
        write_json(path, logd)      # الجلسة مسجلة بالفعل — بننشر السجل زي ما هو، مش بنسيب الموقع من غيره
        log(f"  سجل الورق: جلسة {day} مسجلة بالفعل ({len(days)} جلسة)")
        return
    top = sorted([r for r in rows if r.get("grade") in ("A", "B") and r.get("newsChecked")],
                 key=lambda x: (-(x.get("newRank") or 0), -(x.get("newScore") or 0)))[:5]
    if not top:
        return
    _ranked = sum(1 for r in rows if r.get("newScore") is not None)
    _npick = sum(1 for r in rows if r.get("grade") in ("A", "B"))
    days.append({"date": day, "ranked": _ranked, "picks_published": _npick,
                 "basis": "top 5 by the server's own ranking at the close of this session, entry at the next open",
                 "capital_rule": {"book_capital": 1000.0, "max_concurrent_positions": 2,
                                  "max_position_pct_of_capital": 0.5, "risk_target": None,
                                  "selection": "first come by the server's rank"},
                 "costs": {"gross": "no cost applied",
                           "net": {"commission_per_share": 0.0035, "commission_min_per_order": 0.35,
                                   "charged": "entry and exit", "slippage_bps_each_side": 10,
                                   "broker": "IBKR Tiered cash"}},
                 "cost_caveat": cfg.get("COST_NOTE", ""),
                 "caveats": ["only names whose news was actually checked are eligible"],
                 "picks": [{"t": r["t"], "name": r.get("name") or "", "grade": r.get("grade"),
                            "newScore": r.get("newScore"), "newRank": r.get("newRank"),
                            "price": r.get("price"), "stop": (r.get("plan") or {}).get("stop"),
                            "target": (r.get("plan") or {}).get("target"), "atr": r.get("atr"),
                            "size": (r.get("plan") or {}).get("size")} for r in top]})
    logd["days"] = days[-260:]
    logd["updated"] = now.isoformat()
    write_json(path, logd)
    log(f"  سجل الورق: أعلى 5 لجلسة {day} — {', '.join(p['t'] for p in days[-1]['picks'])}")

    # سجل تاني بالتوازي: كل أسهم A المنشورة في الجلسة، نفس المخاطرة لكل سهم
    path2 = os.path.join(site, "data", "api", "paper_allA.json")
    log2 = _book_open(site, path2, day, "paper_allA.json")
    days2 = log2.get("days") or []
    if any(d.get("date") == day for d in days2):
        write_json(path2, log2)
        log(f"  سجل الورق: كل A لجلسة {day} مسجل بالفعل ({len(days2)} جلسة)")
        return
    allA = sorted([r for r in rows if r.get("grade") == "A"],
                  key=lambda x: (-(x.get("newRank") or 0), -(x.get("newScore") or 0)))
    if not allA:
        return
    _ranked2 = sum(1 for r in rows if r.get("newScore") is not None)
    _nA = sum(1 for r in rows if r.get("grade") == "A")
    days2.append({"date": day, "ranked": _ranked2, "a_names": _nA,
                  "basis": "every published A name at the close of this session, entry at the next open, same per-name risk as the top-5 plan",
                  "capital_rule": {"book_capital": 1000.0, "max_concurrent_positions": 2,
                                   "max_position_pct_of_capital": 0.5, "risk_target": None,
                                   "selection": "first come by the server's rank"},
                  "costs": {"gross": "no cost applied",
                            "net": {"commission_per_share": 0.0035, "commission_min_per_order": 0.35,
                                    "charged": "entry and exit", "slippage_bps_each_side": 10,
                                    "broker": "IBKR Tiered cash"}},
                  "cost_caveat": cfg.get("COST_NOTE", ""),
                  "caveats": ["364 of 1409 ranked names have no financial data, so the A list is biased toward names with complete data",
                              "entries are the signal close; the executable fill is the next open plus slippage"],
                  "picks": [{"t": r["t"], "name": r.get("name") or "", "grade": r.get("grade"),
                             "newScore": r.get("newScore"), "newRank": r.get("newRank"),
                             "price": r.get("price"), "stop": (r.get("plan") or {}).get("stop"),
                             "target": (r.get("plan") or {}).get("target"), "atr": r.get("atr"),
                             "size": (r.get("plan") or {}).get("size"),
                             "newsChecked": bool(r.get("newsChecked"))} for r in allA]})
    log2["days"] = days2[-260:]
    log2["updated"] = now.isoformat()
    write_json(path2, log2)
    log(f"  سجل الورق: كل A لجلسة {day} — {len(allA)} سهم")




# ============================================================
#  Advanced mode (bh-adv.js): نتايج أرباح + تجميع مطّلعين، سيرفر-سايد
# ============================================================
SEC_UA = os.environ.get("SEC_UA") or "BessHawk screener (contact through the repository)"
_ADV_LOCK = None
_ADV_LAST = [0.0]
_ADV_ERRS = []
_FILINGS = None          # filings_feed.Feed بتاع الرن الكامل: _adv_one بيسجّل فيه اللي جابه
ADV_OFFER_FORMS = ("424B1", "424B2", "424B3", "424B4", "424B5", "424B7", "424B8", "S-1", "S-3", "F-1", "F-3")


def _sec_get(url, as_json=True):
    import urllib.request, threading, time
    global _ADV_LOCK
    if _ADV_LOCK is None:
        _ADV_LOCK = threading.Lock()
    last = None
    for attempt in range(4):
        with _ADV_LOCK:
            wait = 0.26 - (time.time() - _ADV_LAST[0])
            if wait > 0:
                time.sleep(wait)
            _ADV_LAST[0] = time.time()
        try:
            req = urllib.request.Request(url, headers={"User-Agent": SEC_UA})
            with urllib.request.urlopen(req, timeout=20) as f:
                raw = f.read()
            break
        except Exception as e:
            last = e
            code = getattr(e, "code", None)
            if code in (429, 503, 502, 504):
                time.sleep(2 * (attempt + 1))
                continue
            raise
    else:
        raise last
    if not as_json:
        return raw.decode("utf-8", "replace")
    return json.loads(raw.decode("utf-8", "replace"))


def _sec_ticker_map():
    try:
        j = _sec_get("https://www.sec.gov/files/company_tickers.json")
        return {str(v.get("ticker", "")).upper(): int(v.get("cik_str")) for v in j.values()}
    except Exception as e:
        log(f"  Advanced: تعذر جلب company_tickers ({e})")
        return {}


def _adv_one(t, cik):
    """ملف سهم واحد لـ bh-adv: إيداعات 8-K (بند 2.02)، الطروحات، وشراء المطّلعين (Form 4 كود P)."""
    cik10 = str(cik).zfill(10)
    try:
        sub = _sec_get(f"https://data.sec.gov/submissions/CIK{cik10}.json")
    except Exception as e:
        global _ADV_ERRS
        try:
            if len(_ADV_ERRS) < 3:
                _ADV_ERRS.append(f"{t}: {type(e).__name__}: {str(e)[:120]}")
                log(f"  Advanced: فشل {t} — {type(e).__name__}: {str(e)[:120]}")
        except Exception:
            pass
        return None
    rec = sub.get("filings", {}).get("recent", {}) or {}
    if _FILINGS is not None:
        _FILINGS.note(t, rec, cik)
    forms = rec.get("form", []) or []
    dates = rec.get("filingDate", []) or []
    accs = rec.get("accessionNumber", []) or []
    docs = rec.get("primaryDocument", []) or []
    items = rec.get("items", []) or []
    earn, offers, f4 = [], [], []
    cutoff = dt.datetime.now(dt.timezone.utc).date() - dt.timedelta(days=180)
    for i, form in enumerate(forms):
        try:
            filed = dates[i]
            fd = dt.date.fromisoformat(filed)
        except Exception:
            continue
        if fd < cutoff:
            continue
        f = str(form or "").upper()
        if f == "8-K" and "2.02" in str(items[i] if i < len(items) else ""):
            earn.append(filed)
        elif f in ADV_OFFER_FORMS or f.startswith("424B"):
            offers.append({"form": f, "filed": filed})
        elif f == "4" and fd >= dt.datetime.now(dt.timezone.utc).date() - dt.timedelta(days=45):
            f4.append((filed, str(accs[i] if i < len(accs) else "").replace("-", ""), str(docs[i] if i < len(docs) else "")))
    buys = []
    for filed, acc, doc in f4[:12]:
        if not acc or not doc:
            continue
        try:
            xml = _sec_get(f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc}/{doc.split('/')[-1]}", as_json=False)
        except Exception:
            continue
        try:
            import re as _re
            owner = (_re.search(r"<rptOwnerName>(.*?)</rptOwnerName>", xml) or [None, ""])[1].strip()
            is_od = ("<isDirector>1</isDirector>" in xml) or ("<isOfficer>1</isOfficer>" in xml)
            shares = float((_re.search(r"<transactionShares>\s*<value>([0-9.]+)</value>", xml) or [None, 0])[1] or 0)
            price = float((_re.search(r"<transactionPricePerShare>\s*<value>([0-9.]+)</value>", xml) or [None, 0])[1] or 0)
            code = (_re.search(r"<transactionCode>(.*?)</transactionCode>", xml) or [None, ""])[1].strip()
        except Exception:
            continue
        if code == "P" and shares > 0 and price > 0 and is_od:
            buys.append({"owner": owner or "owner", "officerOrDirector": True, "filed": filed, "value": shares * price, "code": "P"})
    return {"t": t, "earnFilings": sorted(set(earn)), "offerings": offers, "insiderBuys": buys}


def adv_pool(rows):
    return [r for r in rows if num(r.get("price")) and 1 <= num(r["price"]) <= 20 and (num(r.get("dollar")) or 0) >= 1e6]


def adv_scan(site, rows, cfg):
    """سكان Advanced على السيرفر بنفس ملف القواعد، ويسجّل إشارات الجلسة في paper_advanced.json."""
    pool = adv_pool(rows)
    if not pool:
        return
    tmap = _sec_ticker_map()
    if not tmap:
        return
    work = [(r["t"], tmap.get(r["t"])) for r in pool if tmap.get(r["t"])]
    log(f"  Advanced: {len(work)} سهم في القايمة (1-20$، مليون$+) — بنجيب SEC")
    got = {}
    with ThreadPoolExecutor(max_workers=6) as ex:
        for res in ex.map(lambda x: _adv_one(*x), work):
            if res:
                got[res["t"]] = res
    stocks = []
    for r in pool:
        g = got.get(r["t"])
        if not g:
            continue
        stocks.append({"t": r["t"], "name": r.get("name") or "", "bars": r.get("_bars") or [],
                       "earnFilings": g["earnFilings"], "offerings": g["offerings"], "insiderBuys": g["insiderBuys"]})
    if not stocks:
        log("  Advanced: مفيش بيانات كفاية")
        return
    try:
        import subprocess
        here = os.path.dirname(os.path.abspath(__file__))
        pr = subprocess.run(["node", os.path.join(here, "adv_bridge.js")], input=json.dumps({"stocks": stocks}),
                            capture_output=True, text=True, timeout=180)
        res = json.loads(pr.stdout or "{}")
    except Exception as e:
        log(f"  Advanced: الجسر فشل ({e})")
        return
    sigs = res.get("signals") or []
    log(f"  Advanced: {len(sigs)} إشارة من {len(stocks)} سهم")

    now = dt.datetime.now(ET)
    state, _ = session_state(now)
    if state != "closed":
        return
    day = last_session_date(now).isoformat()
    path = os.path.join(site, "data", "api", "paper_advanced.json")
    logd = _book_open(site, path, day, "paper_advanced.json")
    days = logd.get("days") or []
    if any(d.get("date") == day for d in days):
        write_json(path, logd)
        return
    days.append({"date": day, "ranked": len(stocks), "signals": len(sigs),
                 "basis": "Advanced mode signals at the close of this session; entry at the next open, $500 a trade, 5% stop from the entry day, exit at the close of session 20, max 2 open",
                 "capital_rule": {"book_capital": 1000.0, "trade_size": 500.0, "max_open_positions": 2, "selection": "earnings signals first by two-session jump, then insiders by ticker"},
                 "costs": {"gross": "no cost applied",
                           "net": {"commission_per_share": 0.0035, "commission_min_per_order": 0.35, "charged": "entry and exit",
                                   "spread_pct_each_side": {"under_5_usd": 0.3, "from_5_usd": 0.15}, "broker": "IBKR Tiered"}},
                 "caveat": ("the rule set's own backtest is negative: 183 trades, -$1,820.12, mean -$9.95 a trade on $500 (-1.99%), "
                            "win rate 19.7%; earnings -$1,277 over 135 trades, insiders -$543 over 48; only 2021 (+$61) and 2024 (+$525) "
                            "were positive by year. This book exists to see whether that reverses, not because it is expected to"),
                 "picks": [{"t": x.get("t"), "type": x.get("type"), "price": x.get("price"),
                            "r2": x.get("r2"), "owners": x.get("owners"), "value": x.get("value"),
                            "plan": __plan_adv(x.get("price"))} for x in sigs]})
    logd["days"] = days[-260:]
    logd["updated"] = now.isoformat()
    write_json(path, logd)
    log(f"  سجل Advanced: {len(sigs)} إشارة لجلسة {day}")


def __plan_adv(price):
    p = num(price)
    if not p:
        return None
    sh = int(500 // p)
    return {"shares": sh, "cost": round(sh * p, 2), "stop": round(p * 0.95, 4), "maxDays": 20}


def _session_now(market):
    d, ph = bh_session.current(market)
    return d, ("closed" if ph == "premarket" else ph)


def write_json(path, payload):
    """كل ملف بيتنشر بيحمل generated_at. لو المنتج حط الختم بنفسه بنسيبه، ولو لأ بنختم بوقت الكتابة،
    عشان حاجز النشر والـwatchdog يقدروا يحكموا على أي ملف من غير ما كل كاتب يفتكر يختمه."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if isinstance(payload, dict) and not payload.get("generated_at"):
        payload = {"generated_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), **payload}
    # كل ملف بيقول هو من أنهي جلسة. اللي بيعرف جلسته (اللوحات) بيكتبها بنفسه، والباقي بياخد الجلسة الحالية لسوقه
    if isinstance(payload, dict) and not payload.get("dataSession"):
        _mk = "EGX" if "/egx/" in path.replace(os.sep, "/") else "US"
        payload = {**payload, "dataSession": bh_session.block(_mk, *_session_now(_mk))}
    # كتابة ذرّية: تشغيل اتقطع في النص ما بيسيبش ملف نصه مكتوب
    with open(path + ".part", "w", encoding="utf-8") as f:
        json.dump(clean(payload), f, ensure_ascii=False)
    os.replace(path + ".part", path)


def stamp():
    now = dt.datetime.now(ET)
    state, note = session_state(now)
    return {"updated": now.isoformat(), "updated_et": now.strftime("%Y-%m-%d %H:%M"),
            "session": state, "sessionNote": note}



# ============================================================
# 7) سجل الأداء
# ============================================================
def load_perf(site):
    path = os.path.join(site, "data", "perf_store.json")
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) and isinstance(d.get("rows"), list) else {"rows": []}
    except Exception:
        return {"rows": []}


def save_perf(site, store):
    write_json(os.path.join(site, "data", "perf_store.json"), store)


def perf_log(store, results):
    """يسجل كل سهم ظهر في الفحص: التاريخ والسعر والدرجة والتصنيف."""
    today = dt.datetime.now(ET).date().isoformat()
    have = {(r["d"], r["t"]) for r in store["rows"]}
    for r in results:
        if not r.get("price"):
            continue
        if (today, r["t"]) in have:
            continue
        fc = r.get("forecast") or {}
        rb = r.get("reboundDetail") or {}
        store["rows"].append({
            "d": today, "t": r["t"], "p": r["price"],
            "s": r.get("score"), "c": r.get("catKey") or "na",
            "f68lo": (fc.get("d1") or {}).get("lo68"), "f68hi": (fc.get("d1") or {}).get("hi68"),
            "w68lo": (fc.get("w1") or {}).get("lo68"), "w68hi": (fc.get("w1") or {}).get("hi68"),
            "prb": rb.get("prob"), "prbN": rb.get("probOwnN"), "rb": r.get("rebound"),
            "tgt": rb.get("target"), "inv": rb.get("invalidate"), "rr": rb.get("rr"),
        })
    cutoff = (dt.datetime.now(ET).date() - dt.timedelta(days=180)).isoformat()
    store["rows"] = [r for r in store["rows"] if r["d"] >= cutoff]


def _series(store):
    """سلسلة سعرية لكل سهم من السجل نفسه."""
    out = {}
    for r in store["rows"]:
        out.setdefault(r["t"], []).append((r["d"], r.get("p")))
    for t in out:
        out[t].sort(key=lambda x: x[0])
    return out


def _price_after(series, ticker, day, days):
    """أول سعر مسجل في هذا اليوم أو بعده."""
    target = (dt.date.fromisoformat(day) + dt.timedelta(days=days)).isoformat()
    for d, p in series.get(ticker, []):
        if d >= target and p:
            return p
    return None


def perf_stats(store):
    """أداء كل تصنيف، ونسبة بقاء السعر داخل النطاق المتوقع، ومعايرة احتمال الارتداد."""
    rows = store["rows"]
    series = _series(store)
    today = dt.datetime.now(ET).date()
    names = {"long": "استثمار طويل الأجل", "watch": "مراقبة", "short": "بيع على المكشوف", "na": "بيانات ناقصة"}
    buckets = {}
    inside = [0, 0]          # داخل النطاق المتوقع لبكرة
    cal = {}                 # شريحة الاحتمال → [نجاح، إجمالي]
    rb_hits = [0, 0]
    for r in rows:
        try:
            d0 = dt.date.fromisoformat(r["d"])
        except Exception:
            continue
        age = (today - d0).days
        if age < 1:
            continue
        p1 = _price_after(series, r["t"], r["d"], 1)
        p5 = _price_after(series, r["t"], r["d"], 5)
        p20 = _price_after(series, r["t"], r["d"], 20)
        b = buckets.setdefault(r["c"], {"r5": [], "r20": [], "hit": 0, "n": 0})
        if r.get("p"):
            if p5:
                b["r5"].append((p5 / r["p"] - 1) * 100)
            if p20:
                b["r20"].append((p20 / r["p"] - 1) * 100)
            if p5:
                b["n"] += 1
                if (r["c"] == "long" and p5 > r["p"]) or (r["c"] == "short" and p5 < r["p"]):
                    b["hit"] += 1
        # داخل النطاق المتوقع لبكرة
        if p1 and r.get("f68lo") is not None and r.get("f68hi") is not None:
            inside[1] += 1
            if r["f68lo"] <= p1 <= r["f68hi"]:
                inside[0] += 1
        # معايرة احتمال الارتداد: هل وصل الهدف قبل الإلغاء؟
        if r.get("prb") is not None and r.get("tgt") and r.get("inv") and r.get("p"):
            seq = [(d, p) for d, p in series.get(r["t"], []) if r["d"] < d <= (d0 + dt.timedelta(days=5)).isoformat()]
            if seq:
                hit = None
                for d, p in seq:
                    if p is None:
                        continue
                    if p >= r["tgt"]:
                        hit = True
                        break
                    if p <= r["inv"]:
                        hit = False
                        break
                if hit is not None:
                    k = int(min(90, (r["prb"] // 20) * 20))
                    cal.setdefault(k, [0, 0])
                    cal[k][1] += 1
                    if hit:
                        cal[k][0] += 1
                    rb_hits[1] += 1
                    if hit:
                        rb_hits[0] += 1
    out = []
    for k, b in buckets.items():
        if not b["n"]:
            continue
        out.append({"cat": k, "name": names.get(k, k), "n": b["n"],
                    "avg5": r2(sum(b["r5"]) / len(b["r5"]), 1) if b["r5"] else None,
                    "avg20": r2(sum(b["r20"]) / len(b["r20"]), 1) if b["r20"] else None,
                    "hit": r2(b["hit"] / b["n"] * 100, 0)})
    out.sort(key=lambda x: -x["n"])
    return {
        "cats": out,
        "inside68": {"hit": inside[0], "n": inside[1], "pct": r2(inside[0] / inside[1] * 100, 0) if inside[1] else None},
        "rebound": {"hit": rb_hits[0], "n": rb_hits[1], "pct": r2(rb_hits[0] / rb_hits[1] * 100, 0) if rb_hits[1] else None},
        "calibration": [{"bucket": k, "hit": v[0], "n": v[1], "pct": r2(v[0] / v[1] * 100, 0)} for k, v in sorted(cal.items())],
        "totalForecasts": len(rows),
        "resolved": inside[1],
    }


def supabase_push(store):
    """يحفظ السجل في Supabase لو المفاتيح موجودة في أسرار المستودع."""
    url = os.environ.get("SUPABASE_URL")
    key = os.environ.get("SUPABASE_SERVICE_KEY")
    if not url or not key:
        return
    try:
        body = json.dumps(store["rows"]).encode("utf-8")
        req = urllib.request.Request(f"{url.rstrip('/')}/rest/v1/perf", data=body, method="POST",
                                     headers={"apikey": key, "Authorization": f"Bearer {key}",
                                              "Content-Type": "application/json",
                                              "Prefer": "resolution=merge-duplicates,return=minimal"})
        urllib.request.urlopen(req, timeout=20).read()
        log("تم حفظ سجل الأداء في Supabase")
    except Exception as e:
        log(f"تعذر الحفظ في Supabase ({e})")

# ============================================================
# 6) التشغيل
# ============================================================
def main():
    ap = argparse.ArgumentParser(description="سكرينر الأسهم الأمريكية")
    ap.add_argument("--min-price", type=float, default=CONFIG["MIN_PRICE"])
    ap.add_argument("--top", type=int, default=CONFIG["TOP_N"])
    ap.add_argument("--deep", type=int, default=CONFIG["DEEP_N"])
    ap.add_argument("--min-rel", type=float, default=CONFIG["MIN_REL_VOLUME"])
    ap.add_argument("--long", type=float, default=CONFIG["LONG_SCORE"])
    ap.add_argument("--short", type=float, default=CONFIG["SHORT_SCORE"])
    ap.add_argument("--ticker", default=None, help="تحليل سهم واحد فقط")
    ap.add_argument("--mode", choices=["full", "quick"], default="full")
    ap.add_argument("--site", default=None)
    args = ap.parse_args()

    cfg = dict(CONFIG)
    cfg.update(MIN_PRICE=args.min_price, MAX_PRICE=None, TOP_N=args.top, DEEP_N=args.deep,
               MIN_REL_VOLUME=args.min_rel, LONG_SCORE=args.long, SHORT_SCORE=args.short)

    # سهم واحد
    if args.ticker:
        sym = args.ticker.strip().upper()
        log(f"تحليل سهم واحد: {sym}")
        row = analyze(sym, cfg)
        if args.site:
            write_json(os.path.join(args.site, "data", "one", f"{sym}.json"), {**stamp(), "row": row})
            write_json(os.path.join(args.site, "data", "api", "fund", f"{sym}.json"), api_fund(row))
            write_json(os.path.join(args.site, "data", "api", "tech", f"{sym}.json"),
                       api_tech(row, row.get("bars40") or [], _spy20(), (row.get("tech") or {}).get("sectorEtf"), row.get("sectorEtf20d")))
            refresh_one_index(args.site)
        print(json.dumps(clean(row), ensure_ascii=False)[:1500])
        return

    log(f"الفحص: سعر ≥ {cfg['MIN_PRICE']}$ (بدون سقف) ، متوسط دولار 20 جلسة ≥ {cfg['MIN_DOLLAR_VOLUME']:,}$ ، عدد {cfg['TOP_N']}")
    # مواعيد البيانات قبل الفحص: بعد آلاف الطلبات Yahoo بيرفض (429)، وفي الآخر بنجدد النتيجة بس لو نزلت
    econ = econ_calendar.from_site(args.site, log=log) if args.site and args.mode == "full" else None
    quotes = fetch_universe(cfg)
    log("حساب متوسط حجم التداول بالدولار على 20 جلسة ...")
    av20 = avg_dollar_20(quotes, cfg)
    log(f"  عندنا متوسط 20 جلسة لـ {len(av20)} سهم")
    df = build_table(quotes, cfg, av20)
    universe_total = int(df.attrs.get("universe_total") or len(df))
    log(f"قاعدة المستخدم: {universe_total} سهم مطابق — بننشر {len(df)} منهم")
    if df.empty:
        log("لا أسهم مطابقة للشروط الآن.")
        if args.site:
            write_json(os.path.join(args.site, "data", "quick.json"), {**stamp(), "rows": []})
        return

    rows = df.to_dict("records")
    log("ترتيب القائمة: شموع سنة + الدرجة المالية لكل سهم، وبعدين newScore زي الصفحة بالحرف ...")
    ranked, unranked, top_list = rank_pool(rows, cfg)
    log(f"  اترتبوا {len(ranked)} سهم · مش قادرين نرتبهم {len(unranked)}")
    rows = ranked + [r for r in rows if r.get("newScore") is None]
    deep_rows = ([r for t in (top_list or []) for r in rows if r["t"] == t][:int(cfg["DEEP_N"])]) or ranked[:int(cfg["DEEP_N"])]
    log("الـ 12 الأعمق بالترتيب: " + ", ".join(r["t"] for r in deep_rows))
    log(f"النتيجة: {len(rows)} سهم — {', '.join(r['t'] for r in rows)}")
    if args.site:
        write_json(os.path.join(args.site, "data", "quick.json"),
                   {**stamp(), "rows": [{"t": r["t"], "name": r["name"], "price": r["price"], "chg": r["chg"],
                                          "vol": r["vol"], "avg": r["avg"], "rel": r["rel"],
                                          "hi": r["hi"], "lo": r["lo"], "mcap": r["mcap"], "dollar": r.get("dollar")} for r in rows]})
    if args.mode == "quick":
        return

    log("تحليل كل سهم: الأسعار، القوائم المالية، الأخبار، الدعوم والمقاومات ...")
    results = []
    with ThreadPoolExecutor(max_workers=cfg["WORKERS"]) as ex:
        futs = {ex.submit(analyze, r["t"], cfg, r): r["t"] for r in deep_rows}
        for i, f in enumerate(as_completed(futs), 1):
            sym = futs[f]
            try:
                results.append(f.result())
                log(f"  ({i}/{len(futs)}) {sym} ✓")
            except Exception as e:
                log(f"  ({i}/{len(futs)}) {sym} ✗ {e}")
    if not results:
        log("فشل تحليل كل الأسهم.")
        return
    order = {r["t"]: i for i, r in enumerate(deep_rows)}
    results.sort(key=lambda x: order.get(x["t"], 999))
    if args.site:
        write_json(os.path.join(args.site, "data", "full.json"),
                   {**stamp(), "cfg": {"min": cfg["MIN_PRICE"], "max": None,
                                        "longT": cfg["LONG_SCORE"], "shortT": cfg["SHORT_SCORE"]},
                    "rows": results})
        write_excel(results, os.path.join(args.site, "screener.xlsx"))
        spy20 = _spy20()
        # بوابة: لو الدرجة المالية رجعت فاضية للدنيا كلها، مننشرش لوحة كلها C — الموقع يفضل على آخر نسخة سليمة
        _ranked = sum(1 for r in rows if r.get("newScore") is not None)
        _picks = sum(1 for r in rows if r.get("grade") in ("A", "B"))
        _status = {"at": dt.datetime.now(ET).isoformat(), "ranked": _ranked, "picks": _picks,
                   "universe": len(rows), "ok": True, "reason": ""}
        if _ranked < 200:
            _status.update({"ok": False, "reason": f"financials came back for only {_ranked} of {len(rows)} names — nothing published, the previous board stays"})
        elif _picks == 0 and _ranked >= 200:
            _status.update({"ok": False, "reason": f"{_ranked} names ranked but not one reached A or B — treated as a data failure, nothing published"})
        write_json(os.path.join(args.site, "data", "api", "run_status.json"), _status)
        if not _status["ok"]:
            log("  ⛔ " + _status["reason"])
            raise SystemExit(1)
        # إقفال آخر جلسة ومتوسط 20/50 يوم من تاريخ السهم اليومي نفسه (عشان الكارت يعرض رقم منشور)
        # الحساب الأساسي في rank_pool من شموع السنة لكل سهم؛ هنا بس احتياطي للصف اللي ملوش
        for _r in rows:
            if _r.get("_sma"):
                continue
            try:
                _r["_sma"] = daily_sma(_r.get("_bars") or _r.get("bars40") or [])
            except Exception:
                continue
        _n_sma = sum(1 for _r in rows if _r.get("_sma"))
        log(f"  المتوسطات اليومية منشورة لـ {_n_sma} من {len(rows)} صف")
        log(f"  أعلى وأقل ما قبل الفتح لـ {add_premarket_range(rows)} سهم من A وB")
        rows = drop_not_trading(rows)
        results = [r for r in results if r["t"] in {x["t"] for x in rows}]
        _scan = api_scan(rows, spy20, universe_total, len(results), unranked, len(ranked), [r["t"] for r in results])
        _scan["econ"] = econ_calendar.refresh(econ, log=log)
        try:
            import accum
            if "US" in accum.LIVE:
                _scan["accum"] = accum_list(rows, cfg)
        except Exception as e:      # المود ده لوحده، واللوحة بتتنشر من غيره
            log("::warning::قايمة التجميع ما اتحسبتش: %s" % e)
        publish_board(args.site, _scan, rows)
        publish_ciks(args.site)
        # ملف ما قبل الفتح: من شموع ما قبل الفتح بتاعة النهارده، من نفس الدالة اللي الرن الخفيف بيستخدمها.
        # لو المصدر ما رجّعش أسعار النهارده، مفيش ملف جديد والصفحة بتقول «مفيش بيانات ما قبل الافتتاح».
        if bh_session.current("US")[1] == "premarket":
            try:
                import preopen_light
                preopen_light.write(args.site, clean(_scan), log=log)
            except Exception as e:
                log("::warning::ملف ما قبل الافتتاح ما اتكتبش: %s" % e)
        top5_log(args.site, rows, cfg)
        filings_start(args.site, rows)
        adv_scan(args.site, rows, cfg)
        if _FILINGS is not None:
            _FILINGS.save(write_json)
            takeovers_finish(rows)
        _tech_done = set()
        # شموع الترتيب متخزنة على صف اللوحة، مش على صف التحليل العميق: من غيرها أعلى أسهم اللوحة كانت بتتنشر من غير شارت
        _ranked_bars = {r["t"]: r.get("_hist40") or [] for r in rows}
        for r in results:
            write_json(os.path.join(args.site, "data", "api", "fund", f"{r['t']}.json"), api_fund(r))
            # لو التحليل العميق رجّع شموع فاضية، بنستخدم شموع الترتيب (نفس المصدر اللي اللوحة بتتحسب منه)
            _src = "deep" if r.get("bars40") else "ranking"
            write_json(os.path.join(args.site, "data", "api", "tech", f"{r['t']}.json"),
                       {**api_tech(r, r.get("bars40") or _ranked_bars.get(r["t"]) or [], spy20,
                                   (r.get("tech") or {}).get("sectorEtf"), r.get("sectorEtf20d")), "barsSource": _src})
            _tech_done.add(r["t"])
        # كل سهم على اللوحة بيتنشر له ملف شموع، عشان كارت «الأكثر نشاطاً» يلاقي شارته زي كارت الطويل
        for r in rows:
            if r.get("t") in _tech_done or not r.get("_hist40"):
                continue
            write_json(os.path.join(args.site, "data", "api", "tech", f"{r['t']}.json"),
                       {**api_tech(r, r["_hist40"], spy20, (r.get("tech") or {}).get("sectorEtf"), r.get("sectorEtf20d")),
                        "barsSource": "ranking"})
        # دقة السكرينر: مرة بعد كل إقفال ومرة بعد تسجيل كل جلسة، من شموع الفحص نفسه
        try:
            import plan_accuracy
            plan_accuracy.update(have={r["t"]: r.get("_year") for r in rows}, log=log)
        except Exception as e:
            log("::warning::دقة السكرينر ما اتحسبتش: %s" % e)
    if args.site:
        store = load_perf(args.site)
        perf_log(store, results)
        save_perf(args.site, store)
        write_json(os.path.join(args.site, "data", "perf.json"),
                   {**stamp(), "stats": perf_stats(store), "rows": store["rows"][-400:]})
        supabase_push(store)
        refresh_one_index(args.site)
    print("\n" + "=" * 50)
    for r in results:
        print(f"  {r['t']:<6} {r['price']}$  {r['chg']}%  ×{r['rel']}  {r['score']}  {r['cat']}")
    log("تم.")


if __name__ == "__main__":
    main()
