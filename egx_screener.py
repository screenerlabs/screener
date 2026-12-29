#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
سكرينر البورصة المصرية (EGX)
- القائمة والأسعار والقوائم المالية: TradingView (scanner.egypt) — طلب واحد يرجّع كل السوق.
- تاريخ الأسعار (شموع) للمستويات والمحاكاة: Yahoo Finance برمز .CA (COMI.CA).
- مؤشرات EGX30 وEGX70 وEGX100: TradingView.
مصادر البورصة المصرية نفسها ومباشر وInvesting وأراب فاينانس محجوبة عن السيرفر
(الموقع بيحمي نفسه بـ JS/bot protection، وبيقفل الطلبات الآلية)، فبنستخدم مصدر يقرأ فعلاً.
أي حقل مش متاح بنرجّعه null، والصفحة بتعرضه "—".
"""
import argparse
import datetime as dt
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd
import requests
import yfinance as yf

import accum
import bh_regime
import bh_session
from us_screener import (CONFIG, clean, forecast_ranges, log, monte_carlo_touch, num,
                         publish_json, r2, rebound_block, score_metrics, stamp,
                         support_resistance, write_json, _bars, _support_history, LEVELS_RULE, RULES_VERSION,
                         stop_distance)

CAIRO = dt.timezone(dt.timedelta(hours=2))
TV = "https://scanner.tradingview.com/egypt/scan"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0 Safari/537.36",
      "Content-Type": "application/json"}
TV_COLS = ["name", "description", "close", "change", "volume", "Value.Traded", "market_cap_basic", "sector",
           "open", "high", "low", "relative_volume_10d_calc", "update_mode", "time",
           "price_earnings_ttm", "price_book_ratio", "return_on_equity", "debt_to_equity", "gross_margin", "net_margin",
           "operating_margin", "revenue_growth_yoy", "earnings_growth_yoy", "current_ratio",
           "free_cash_flow", "total_revenue", "Recommend.All", "beta_1_year",
           # بديل الشموع: الأسهم المدرجة حديثاً (زي KORA) مالهاش تاريخ على Yahoo
           "ATR", "RSI", "SMA50", "SMA200", "High.1M", "Low.1M", "High.3M", "Low.3M",
           "price_52_week_high", "price_52_week_low", "average_volume_30d_calc"]


def tv_scan(limit=300):
    body = {"filter": [{"left": "exchange", "operation": "equal", "right": "EGX"},
                       {"left": "type", "operation": "equal", "right": "stock"}],
            "options": {"lang": "en"}, "markets": ["egypt"], "columns": TV_COLS,
            "sort": {"sortBy": "Value.Traded", "sortOrder": "desc"}, "range": [0, limit]}
    # إعادة محاولة بفاصل زمني متزايد (من غير انتحال UA): الطلب الفاشل ≠ الرد الفاضي
    last = None
    for attempt in range(1, 4):
        try:
            r = requests.post(TV, headers=UA, json=body, timeout=25)
            r.raise_for_status()
            last = r
            break
        except Exception as e:
            last = e
            log(f"  محاولة {attempt}/3 لقراءة قائمة TradingView فشلت: {e}")
            if attempt < 3:
                time.sleep(3 * attempt)
    if isinstance(last, Exception) or last is None:
        raise RuntimeError(f"قائمة TradingView فشلت بعد 3 محاولات: {last}")
    r = last
    j = r.json() or {}
    out = []
    log(f"  TradingView: {len((j.get('data') or []))} صف · {len(j.get('columns') or TV_COLS)} عمود · {len(r.content or b'')} بايت")
    for row in j.get("data", []) or []:
        d = dict(zip(TV_COLS, row["d"]))
        d["sym"] = row["s"].split(":")[-1]
        out.append(d)
    return out


INDICES = (("EGX 30", "EGX:EGX30"), ("EGX 70", "EGX:EGX70EWI"),
           ("EGX 100", "EGX:EGX100EWI"))   # EGX70 وEGX100 المنشورين من البورصة = EWI (متساوي الأوزان)
HIST_DAYS = 30


def index_tiles(all_idx, prev, date):
    """المؤشرات اللي بتظهر فوق وفي تاب السوق، كل واحد باتجاهه لوحده.
    المصدر مش بيدي تاريخ للمؤشرات، فالرسمة بتتجمع من إقفالات الملف المنشور قبل كده: إقفال لكل جلسة."""
    old = {t.get("name"): t.get("hist") or [] for t in prev or []}
    out = []
    for name, _ in INDICES:
        d = (all_idx or {}).get(name) or {}
        close = num(d.get("close"))
        if close is None:
            continue
        hist = sorted([h for h in old.get(name, []) if h[0] < date] + [[date, r2(close)]])[-HIST_DAYS:]
        m50, m200, c1, c5 = (num(d.get(k)) for k in ("ma50", "ma200", "chg", "chg5"))
        out.append({"name": name, "close": r2(close), "chg": r2(c1), "chg5": r2(c5), "chg20": r2(num(d.get("chg1m"))),
                    "ma50": r2(m50), "ma200": r2(m200), "state": bh_regime.state(close, m50, m200, c1, c5),
                    "hist": hist, "spark": [h[1] for h in hist]})
    return out


def prev_tiles(path):
    """مؤشرات آخر لوحة منشورة (الموقع بيترجع قبل الفحص). مفيش ملف أو ملف قديم = قايمة فاضية."""
    try:
        with open(path, encoding="utf-8") as f:
            return (json.load(f).get("regime") or {}).get("indices") or []
    except (OSError, ValueError):
        return []


def index_regime(idx):
    """حالة السوق المصري بنفس حساب الأمريكي: المستوى مقابل متوسط 50 و200 + حركة 5 جلسات + حركة النهارده."""
    lv, m50, m200 = num(idx.get("close")), num(idx.get("ma50")), num(idx.get("ma200"))
    c1, c5, c20 = num(idx.get("chg")), num(idx.get("chg5")), num(idx.get("chg1m"))
    st = bh_regime.state(lv, m50, m200, c1, c5)
    return {"index": "EGX30", "state": st, "level": lv, "ma50": m50, "ma200": m200,
            "chg1": c1, "chg5": c5, "chg20": c20,
            "note": "من EGX30 — بيانات TradingView (بتتأخر 15 دقيقة وقت الجلسة)"}


def tv_indices():
    """كل مؤشرات INDICES في طلب واحد. مؤشر مش راجع = مش موجود في القاموس."""
    body = {"symbols": {"tickers": [t for _, t in INDICES]}, "options": {"lang": "en"},
            "columns": ["name", "description", "close", "change", "Perf.5D", "Perf.1M", "volume", "SMA50", "SMA200"]}
    out = {}
    try:
        r = requests.post(TV, headers=UA, json=body, timeout=20)
        r.raise_for_status()
        got = {x["s"]: x["d"] for x in r.json().get("data") or []}
        for name, sym in INDICES:
            d = got.get(sym)
            if d:
                out[name] = {"name": name.replace(" ", ""), "desc": d[1], "close": num(d[2]), "chg": num(d[3]),
                             "chg5": num(d[4]), "chg1m": num(d[5]), "ma50": num(d[7]), "ma200": num(d[8])}
    except Exception as e:
        log(f"  مؤشرات البورصة المصرية مش متاحة: {e}")
    for name, _ in INDICES:
        if name not in out:
            log(f"  مؤشر {name} مش متاح")
    return out


def session_state(now):
    """الأحد للخميس 10:00-14:30 بتوقيت القاهرة."""
    if now.weekday() == 4:  # الجمعة
        return "closed", "البورصة المصرية مقفولة (الجمعة)"
    if now.weekday() == 5:  # السبت
        return "closed", "البورصة المصرية مقفولة (السبت)"
    t = now.time()
    if dt.time(9, 30) <= t < dt.time(10, 0):
        return "pre", "قبل الافتتاح — البورصة المصرية بتفتح 10:00"
    if dt.time(10, 0) <= t < dt.time(14, 30):
        return "open", "البورصة المصرية مفتوحة — بيانات لحظية قد تتأخر دقايق"
    return "closed", "البورصة المصرية مقفولة — الأرقام من آخر جلسة"


def bars(sym, period, interval):
    try:
        h = yf.Ticker(sym + ".CA").history(period=period, interval=interval, auto_adjust=False)
        return h if h is not None and not h.empty else pd.DataFrame()
    except Exception:
        return pd.DataFrame()


def tech_block(daily, price):
    out = {"dma50": None, "dma200": None, "trend": None, "atr": None, "atrPct": None,
           "rs20": None, "rsi14": None, "vwap": None}
    if daily is None or daily.empty or len(daily) < 15:
        return out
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
    d = close.diff()
    up = d.clip(lower=0).rolling(14).mean()
    dn = (-d.clip(upper=0)).rolling(14).mean()
    lu, ld = float(up.iloc[-1]), float(dn.iloc[-1])
    out["rsi14"] = 100.0 if ld == 0 and lu > 0 else (50.0 if ld == 0 else r2(100 - 100 / (1 + lu / ld), 1))
    if out["dma50"] and out["dma200"] and price:
        above = (price > out["dma50"]) + (price > out["dma200"])
        out["trend"] = "صاعد" if above == 2 else "هابط" if above == 0 else "عرضي"
    return out


def after_split(year, weekly, tv_high):
    """Yahoo ساعات ما بيعدّلش الشموع القديمة بعد تقسيم السهم أو الأسهم المجانية (ORHD: قمة 44 والسعر 10، فالهدف طلع 38).
    لو قمة السنة عنده أعلى من TradingView بـ10%+، بنسيب الشموع اللي بعد آخر قفزة أكبر من حدود الـ20% اليومية بس."""
    if year.empty or not tv_high or float(year["High"].max()) <= tv_high * 1.1:
        return year, weekly
    step = year["Close"] / year["Close"].shift()
    jumps = step.index[(step < 0.78) | (step > 1.3)]
    if not len(jumps):
        return year, weekly
    cut = jumps[-1]
    return year[year.index >= cut], weekly[weekly.index >= cut] if not weekly.empty else weekly


def tv_fallback(tv, price):
    """سهم من غير شموع: المؤشرات الفنية من TradingView، والمستويات = قمة وقاع آخر شهر و3 شهور والسنة.
    أسعار حصلت فعلاً، بس مش مستويات متجربة أكتر من مرة، فمابنبنيش عليها خطة (شوف NO_BARS_WHY)."""
    tech = {"dma50": r2(num(tv.get("SMA50"))), "dma200": r2(num(tv.get("SMA200"))), "trend": None,
            "atr": r2(num(tv.get("ATR"))), "atrPct": None, "rs20": None, "rsi14": r2(num(tv.get("RSI")), 1), "vwap": None}
    if price and num(tv.get("ATR")):
        tech["atrPct"] = r2(num(tv["ATR"]) / price * 100, 1)
    lows = {r2(num(tv.get(k))) for k in ("Low.1M", "Low.3M", "price_52_week_low")} - {None}
    highs = {r2(num(tv.get(k))) for k in ("High.1M", "High.3M", "price_52_week_high")} - {None}
    levels = {"dS": [[v, 1] for v in sorted(lows, reverse=True) if price and v < price],
              "dR": [[v, 1] for v in sorted(highs) if price and v >= price * 1.005], "wS": [], "wR": []}
    return tech, levels


def metrics(tv, tech, idx_chg1m):
    """تحويل بيانات TradingView لأرقام درجة القوة المالية (نفس بنود السكرينر)."""
    def frac(v):
        v = num(v)
        return None if v is None else v / 100.0

    rec = num(tv.get("Recommend.All"))  # -1 بيع ... +1 شراء
    m = {
        "pm": frac(tv.get("net_margin")),
        "rg": frac(tv.get("revenue_growth_yoy")),
        "eg": frac(tv.get("earnings_growth_yoy")),
        "de": num(tv.get("debt_to_equity")),
        "cr": num(tv.get("current_ratio")),
        "fcf": num(tv.get("free_cash_flow")),
        "ocf": None,
        "cash": None,
        "egFwd": None,
        "rec": None if rec is None else (1.0 if rec >= 0.3 else 2.0 if rec >= 0.05 else 3.0 if rec > -0.05 else 4.0),
        "above": None,
        "rsSpy": None,
        "dilution": None,  # إفصاحات البورصة/الرقابة مش متاحة من مصدر مجاني
    }
    if tech.get("dma50") and tech.get("dma200") and tv.get("close"):
        m["above"] = int(tv["close"] > tech["dma50"]) + int(tv["close"] > tech["dma200"])
    if tech.get("rs20") is not None and idx_chg1m is not None:
        m["rsSpy"] = r2(tech["rs20"] - idx_chg1m, 1)
    return m


def year_bars(year):
    """شموع السنة لمود «تجميع»: [تاريخ، فتح، أعلى، أقل، إقفال، حجم]. مش بتتنشر."""
    if year is None or year.empty:
        return []
    return [[str(d)[:10], *(num(v) for v in row)] for d, row in zip(year.index, year[["Open", "High", "Low", "Close", "Volume"]].values)]


def egx_row(tv, cfg, idx):
    sym = tv["sym"]
    price = num(tv.get("close"))
    weekly = bars(sym, "3y", "1wk")
    year = bars(sym, "1y", "1d")
    full = len(year)
    year, weekly = after_split(year, weekly, num(tv.get("price_52_week_high")))
    cut = len(year) < full
    if len(year) < 15:      # أقل من كده مفيش ATR ولا مستويات
        year = weekly = pd.DataFrame()
    daily = year if year.empty else year[year.index >= year.index[-1] - pd.DateOffset(months=6)]
    if price is None and not daily.empty:
        price = r2(float(daily["Close"].iloc[-1]))
    tech = tech_block(year if not year.empty else daily, price)
    levels = {"dS": [], "dR": [], "wS": [], "wR": []}
    if price:
        levels["dS"], levels["dR"] = support_resistance(daily, price, 3, 0.02, cfg["LEVELS_PER_SIDE"])
        levels["wS"], levels["wR"] = support_resistance(weekly, price, 2, 0.035, cfg["LEVELS_PER_SIDE"])
    no_bars = year.empty
    if no_bars:
        tech, levels = tv_fallback(tv, price)
    h52 = l52 = pos = None
    src = year if not year.empty else daily
    if not src.empty and not cut:
        h52, l52 = r2(float(src["High"].max())), r2(float(src["Low"].min()))
        if price and h52 and l52 and h52 > l52:
            pos = r2((price - l52) / (h52 - l52) * 100, 1)
    else:
        h52, l52 = r2(num(tv.get("price_52_week_high"))), r2(num(tv.get("price_52_week_low")))
    # أعلى وأقل اليوم من نفس مصدر السعر: شموع Yahoo المصرية بتتأخر يوم، فالكارت كان بيعرض مدى أمس جنب سعر النهارده
    day_h, day_l = num(tv.get("high")), num(tv.get("low"))
    if day_h and h52:
        h52 = r2(max(h52, day_h))
    if day_l and l52:
        l52 = r2(min(l52, day_l))
    if price and h52 and l52 and h52 > l52:
        pos = r2((price - l52) / (h52 - l52) * 100, 1)
    avg = None
    if not daily.empty and len(daily) >= 20:
        avg = float(daily["Volume"].tail(20).mean())
    elif no_bars:
        avg = num(tv.get("average_volume_30d_calc"))
    vol = num(tv.get("volume"))
    rel = r2(vol / avg) if (vol and avg) else None
    m = metrics(tv, tech, (idx or {}).get("chg1m"))
    score, items, got_w, total_w = score_metrics(m)
    hist = year if not year.empty else daily
    forecast = forecast_ranges(price, hist)
    mc = monte_carlo_touch(price, hist, levels)
    rebound = rebound_block(price, daily, {"dS": levels.get("wS") or []}, levels, tech,
                            tech.get("atr"), pos, cfg)
    sup0 = (levels.get("dS") or [[None]])[0][0]
    sup_hist = _support_history(daily, sup0, tech.get("atr"))
    value = num(tv.get("Value.Traded"))
    if value is None and price and vol:
        value = price * vol
    return {
        "t": sym, "name": tv.get("description") or sym, "sector": tv.get("sector"), "exchange": "EGX",
        "price": r2(price), "chg": r2(tv.get("change")), "priceAt": num(tv.get("time")), "vol": vol, "avg": r2(avg, 0), "rel": rel,
        "mcap": num(tv.get("market_cap_basic")), "dollar": r2(value, 0),
        "pmH": None, "pmL": None, "dayH": day_h, "dayL": day_l, "h52": h52, "l52": l52, "pos": pos,
        "score": score, "cat": None, "catKey": None, "items": [[n, s, w] for n, s, w in items],
        "weightAvail": r2(got_w, 1), "weightTotal": r2(total_w, 1),
        # حالة الجلب نفسها: المصدر رد وقال مفيش (ok-null) ≠ المصدر رد فاضي (empty) ≠ الطلب فشل (error)
        "finFetch": "ok" if any(v is not None for v in (m or {}).values()) else "ok-null",
        "barsFetch": "ok" if (hist is not None and len(hist)) else ("empty" if hist is not None else "error"),
        "m": m, "news": [], "levels": levels, "bars40": _bars(hist, 40), "supportHistory": sup_hist,
        "_year": year_bars(year),
        "sectorEtf20d": None, "rebound": (rebound or {}).get("score"), "reboundDetail": rebound,
        "forecast": forecast, "mc": mc, "tech": tech, "filings": [], "offeringForms": [],
        "earnings": {}, "reverseSplit": None, "halt": None, "dual": None,
        "floatShares": None, "shortPct": None, "shortRatio": None, "borrow": None, "badges": [],
        "pe": num(tv.get("price_earnings_ttm")), "pb": num(tv.get("price_book_ratio")), "roe": num(tv.get("return_on_equity")),
        "sources": [{"label": "TradingView", "url": f"https://www.tradingview.com/symbols/EGX-{sym}/"}],
    }


def egx_grade(rows, idx):
    """تقدير الشراء على المصري من اللي متاح فعلاً: الفني، والقرب من الدعم، وحالة السوق، والقطاع.
    غياب القوايم المالية مش بينزّل السهم لـC — بيتحسب من اللي موجود، وعلامة «بدون مالية» بتفضل على الكارت."""
    mkt = num((idx or {}).get("chg"))
    for r in rows:
        base = num(r.get("score")) or 0.0
        price = num(r.get("price")) or 0.0
        lv = r.get("levels") or {}
        sup = (lv.get("dS") or [[None]])[0][0]
        near = bool(price and sup and 0 < (price - sup) / price <= 0.03)
        bonus = 0.0
        if near:
            bonus += 10.0
        # الأرقام المالية المجانية من TradingView: بتزوّد النتيجة لو موجودة، ومفيش خصم لو ناقصة
        pe, pb, roe = num(r.get("pe")), num(r.get("pb")), num(r.get("roe"))
        fpts = 0.0
        if roe is not None:
            fpts += 6.0 if roe > 15 else 3.0 if roe > 8 else 0.0
        if pe is not None and pe > 0:
            fpts += 5.0 if pe <= 12 else 2.0 if pe <= 20 else 0.0
        if pb is not None and pb > 0:
            fpts += 4.0 if pb <= 1.5 else 2.0 if pb <= 3 else 0.0
        r["finPts"] = fpts
        r["hasFin"] = any(v is not None for v in (pe, pb, roe))
        bonus += fpts
        if mkt is not None:
            bonus += 5.0 if mkt > 0 else (-5.0 if mkt < -1 else 0.0)
        r["newScore"] = round(max(0.0, min(100.0, base + bonus)), 1)
        r["finBits"] = {"pe": pe, "pb": pb, "roe": roe, "pts": fpts}
        r["nearSup"] = near
        r["noFin"] = True
    order = sorted(rows, key=lambda x: -(x.get("newScore") or 0))
    n = max(1, len(order))
    for i, r in enumerate(order):
        r["newRank"] = round(1 - (i / n), 4)
        rk = r["newRank"]
        # من غير حقول مالية مفيش تقدير خالص (null مش C): السهم بيتنشر بالسعر والشموع والمستويات،
        # والتقدير على الكارت بيبقى «غير متاح» بسبب واضح — بدل ما يبان سهم مقدّر وخلاص
        if not r.get("hasFin"):
            r["grade"] = None
            r["gradeWhy"] = ["noFin"]
            continue
        r["grade"] = "A" if rk > 0.9 else "B" if rk > 0.8 else "C"
        why = []
        if not r.get("nearSup"):
            why.append("notNear")
        if r["grade"] == "C":
            why.append("lowRank")
        r["gradeWhy"] = why
    return rows


NO_BARS_WHY = ("مفيش شموع تاريخية كفاية للسهم ده في المصدر المجاني، فالدعوم والمقاومات هي قمة وقاع "
               "آخر شهر و3 شهور والسنة بس. مش كفاية لحساب خطة")


def egx_plan_why(row):
    """سبب عدم وجود خطة، بكلام واضح — بيتعرض على الكارت بدل ما يقول «مفيش خطة» وبس."""
    price = num(row.get("price"))
    atr = num((row.get("tech") or {}).get("atr"))
    if (row.get("off") or {}).get("why") == "value":
        return "قيمة تداوله في آخر جلسة أقل من الحد الأدنى للسكرينر، فالدخول والخروج منه صعب — مفيش خطة"
    if row.get("barsFetch", "ok") != "ok":
        return NO_BARS_WHY
    if not price:
        return "مفيش سعر متاح للسهم ده"
    if not atr or atr <= 0:
        return "مفيش شموع كفاية لحساب ATR"
    # كانت max(price - 2ATR, 0.98·price) = سقف 2% مش أرضية: الستوب عمره ما بعد أكتر من 2%،
    # فالمخاطرة بتصغر والـrr بيكبر. دلوقتي نفس قاعدة الأمريكي بالحرف.
    stop = price - stop_distance(price, atr)
    risk_ps = price - stop
    if risk_ps <= 0:
        return "الستوب طلع مساوي للسعر — مفيش خطة"
    dR = [num(v[0] if isinstance(v, (list, tuple)) else v) for v in ((row.get("levels") or {}).get("dR") or [])]
    above = sorted([v for v in dR if v and v > price])
    for lv in above:
        if (lv - price) / risk_ps >= 2.0:
            return ""
    if above:
        lv = above[0]
        return "أقرب مقاومة يومي %s بتدي 1:%s بس — أقل من 1:2، فمفيش خطة" % (r2(lv), r2((lv - price) / risk_ps))
    return "مفيش مقاومة معتبرة فوق السعر (أبعد من 1 ATR و0.5%) في المدى — مفيش خطة"


def egx_plan(row, capital=50000.0, risk=2500.0):
    """خطة اللونج على المصري بنفس قواعده: ستوب 2 ATR بأرضية 2%، هدف أول مقاومة تحقق 1:2، 20 جلسة،
    ومخاطرة 5% من كتاب 50,000 ج.م (يعني 2,500 ج.م للصفقة) — نفس نسبة الأمريكي."""
    price = num(row.get("price"))
    atr = num((row.get("tech") or {}).get("atr"))
    if not price or not atr or atr <= 0 or row.get("barsFetch", "ok") != "ok" or (row.get("off") or {}).get("why") == "value":
        return None
    # كانت max(price - 2ATR, 0.98·price) = سقف 2% مش أرضية: الستوب عمره ما بعد أكتر من 2%،
    # فالمخاطرة بتصغر والـrr بيكبر. دلوقتي نفس قاعدة الأمريكي بالحرف.
    stop = price - stop_distance(price, atr)
    risk_ps = price - stop
    if risk_ps <= 0:
        return None
    # الهدف = أقرب مقاومة تحقق 1:2. المصري مالوش فريمات أقل من اليومي من مصدر مجاني،
    # فبنستخدم اليومي بس، ولو مفيش مقاومة تحقق 1:2 مفيش خطة بدل هدف مفبرك.
    dR = [num(v[0] if isinstance(v, (list, tuple)) else v) for v in ((row.get("levels") or {}).get("dR") or [])]
    hit = None
    for lv in sorted([v for v in dR if v and v > price]):
        rr = (lv - price) / risk_ps
        if rr >= 2.0:
            hit = (r2(lv), r2(rr))
            break
    if not hit:
        return None
    target, rr = hit
    cap = capital * 0.5          # صفقتين مفتوحتين بالكتير: كل مركز نص الكتاب، وهو الحجم الفعلي
    shares = int(cap // price)   # البورصة المصرية مفيهاش كسور أسهم
    by = "cap"
    return {"entry": r2(price), "stop": r2(stop), "target": target, "rr": rr, "targetFrame": "1d", "maxDays": 20,
            "capital": capital, "riskBudget": risk,
            "riskPerShare": r2(risk_ps),
            "size": {"shares": shares, "value": r2(shares * price), "risk": r2(shares * risk_ps), "riskAmt": risk, "by": by, "maxOpen": 2}}


def day_moves(rows, now, state):
    """الحركة من افتتاح الجلسة — الأساس اللي عليه Gainers وLosers في المصري.
    بنحسبها بس لو بيانات TradingView بتاعة نفس الجلسة؛ غير كده بنقول إنها مش متاحة
    بدل ما نعرض حركة جلسة قديمة على إنها النهارده."""
    ts = [int(r["tv"].get("time") or 0) for r in rows if r.get("tv")]
    data_t = max(ts) if ts else 0
    start = dt.datetime.combine(now.date(), dt.time(10, 0), tzinfo=CAIRO).timestamp()
    stale = data_t < start      # بعد الإقفال حركة جلسة النهارده لسه صحيحة. الأقدم من افتتاح النهارده بس هو القديم
    out = {"basis": "open", "dataTime": dt.datetime.fromtimestamp(data_t, CAIRO).strftime("%Y-%m-%d %H:%M") if data_t else None,
           "stale": bool(stale), "gainers": [], "losers": [],
           "note": ("بيانات TradingView لسه على جلسة " + dt.datetime.fromtimestamp(data_t, CAIRO).strftime("%Y-%m-%d %H:%M"))
                   if stale and data_t else ("مفيش جلسة مفتوحة" if stale else "من افتتاح الجلسة")}
    if stale:
        return out
    for r in rows:
        tv = r["tv"]
        o, c, hi = num(tv.get("open")), num(tv.get("close")), num(tv.get("high"))
        if not o or not c or o <= 0:
            continue
        fo = (c - o) / o * 100.0
        item = {"t": tv["sym"], "name": tv.get("description") or "", "open": o, "price": c, "high": hi,
                "fromOpen": round(fo, 2), "chg": num(tv.get("change")), "rel": num(tv.get("relative_volume_10d_calc")),
                "valueTraded": num(tv.get("Value.Traded"))}
        if 5 <= c <= 20 and fo >= 10 and (item["rel"] or 0) >= 5 and hi and c >= hi * 0.97:
            out["gainers"].append(item)
        if 5 <= c <= 20 and fo <= -10:
            out["losers"].append(item)
    out["gainers"].sort(key=lambda x: -x["fromOpen"])
    out["losers"].sort(key=lambda x: x["fromOpen"])
    return out


def _frac(pct):
    v = num(pct)
    return round(v / 100, 6) if v is not None else None


def _card_levels(r):
    """مستويات الكارت: دعم تحت السعر ومقاومة أبعد من 0.5% فوقه بس — نفس شرط بوابة النشر (verify_page.py)."""
    P, lv, out = num(r.get("price")), r.get("levels") or {}, {}
    if not P:
        return {}
    for k in ("dS", "dR", "wS", "wR"):
        keep = []
        for z in lv.get(k) or []:
            v = num(z[0] if isinstance(z, (list, tuple)) else z)
            if v and (v < P if k.endswith("S") else v >= P * 1.005):
                keep.append(z)
        out[k] = keep
    return out


def _near(levels, price, side):
    """أقرب دعم تحت السعر أو أقرب مقاومة فوقه، من نفس المستويات اللي الكارت بيعرضها."""
    vals = [num(v[0] if isinstance(v, (list, tuple)) else v) for v in (levels or [])]
    vals = [v for v in vals if v]
    if price is None or not vals:
        return None
    if side == "below":
        c = [v for v in vals if v < price]
        return r2(max(c)) if c else None
    c = [v for v in vals if v > price]
    return r2(min(c)) if c else None


def api_scan(rows, idx, now, moves=None, all_idx=None, prev=None):
    state, note = session_state(now)
    # جلسة الملف من وقت بيانات TradingView نفسها، مش من ساعة التشغيل
    cur, phase = bh_session.current("EGX", now)
    dates = [d for d in (bh_session.local_date("EGX", r.get("priceAt")) for r in rows) if d]
    date = max(set(dates), key=dates.count) if dates else cur.isoformat()
    if date < cur.isoformat():
        phase = "closed"
    times = [t for t in (num(r.get("priceAt")) for r in rows) if t]
    pt = dt.datetime.fromtimestamp(max(times), dt.timezone.utc) if times else None
    row_date = lambda r: bh_session.local_date("EGX", r.get("priceAt")) or date
    return {
        "dataSession": bh_session.block("EGX", date, phase, pt),
        "generated_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "rulesVersion": RULES_VERSION, "levelsRule": LEVELS_RULE,
        "asOf": now.strftime("%Y-%m-%d %H:%M") + " القاهرة — " + note,
        "spy20d": None,
        "index": idx,
        "session": state,
        "stocks": [{"ticker": r["t"], "name": r["name"], "price": r["price"], "changePct": r["chg"] if row_date(r) == date else None,
                    "priceDate": row_date(r), "chgDate": date,
                    "pxSession": row_date(r), "chgRef": bh_session.ref_session("EGX", row_date(r)),
                    "volume": r["vol"], "avgVolume": r["avg"], "relVolume": r["rel"],
                    "marketCap": r["mcap"], "valueTraded": r["dollar"],
                    "headline": "", "newsUrl": None,
                    "score": r.get("newScore"), "newScore": r.get("newScore"), "newRank": r.get("newRank"),
                    "grade": r.get("grade"), "gradeWhy": r.get("gradeWhy") or [],
                    "fin": (r.get("finBits") or {}).get("pts") if r.get("hasFin") else None,
                    # نفس شكل الحقول المالية بتاع الأمريكي، عشان البوابة والكارت يقرروا بنفس القاعدة
                    "fundamentals": {"pe": (r.get("finBits") or {}).get("pe"), "pb": (r.get("finBits") or {}).get("pb"),
                                     "roe": _frac((r.get("finBits") or {}).get("roe")),   # TradingView بيبعتها نسبة مئوية، والكارت بيضرب في 100
                                     "profitMargin": (r.get("m") or {}).get("pm"),
                                     "revenueGrowth": (r.get("m") or {}).get("rg"),
                                     "earningsGrowth": (r.get("m") or {}).get("eg"),
                                     "debtToEquity": (r.get("m") or {}).get("de"),
                                     "currentRatio": (r.get("m") or {}).get("cr"),
                                     "freeCashFlow": (r.get("m") or {}).get("fcf")},
                    "noFin": not r.get("hasFin"), "finFetch": r.get("finFetch"), "barsFetch": r.get("barsFetch"),
                    "pe": (r.get("finBits") or {}).get("pe"),
                    "pb": (r.get("finBits") or {}).get("pb"), "roe": (r.get("finBits") or {}).get("roe"),
                    "dayHigh": r.get("dayH"), "dayLow": r.get("dayL"), "week52High": r.get("h52"), "week52Low": r.get("l52"),
                    "hi52": round(r["price"] / r["h52"], 4) if num(r.get("price")) and num(r.get("h52")) else None,
                    "atrPct": round(r["atr"] / r["price"] * 100, 4) if num(r.get("atr")) and num(r.get("price")) else None,
                    "levels": _card_levels(r),
                    "sector": r.get("sector"), "atr": r.get("atr"), "plan": r.get("egxPlan"),
                    "planWhy": "" if r.get("egxPlan") else egx_plan_why(r),
                    "sup": _near((r.get("levels") or {}).get("dS"), r.get("price"), "below"),
                    "res": _near((r.get("levels") or {}).get("dR"), r.get("price"), "above")} for r in rows],
        "picks": [{
            "t": r["t"], "name": r.get("name") or "", "price": r.get("price"), "chg": r.get("chg"),
            "grade": r.get("grade"), "newScore": r.get("newScore"), "newRank": r.get("newRank"),
            "stop": (r.get("egxPlan") or {}).get("stop"), "target": (r.get("egxPlan") or {}).get("target"),
            "rr": (r.get("egxPlan") or {}).get("rr"), "horizon": (r.get("egxPlan") or {}).get("maxDays"),
            "size": (r.get("egxPlan") or {}).get("size"), "atr": r.get("atr"),
            "rel": r.get("rel"), "dollar20": r.get("dollar"), "noData": not r.get("hasFin"),
        } for r in rows if r.get("grade") in ("A", "B")],
        "regime": {**index_regime(idx), "indices": index_tiles(all_idx, prev, date)},
        "dayMoves": moves or {"basis": "open", "stale": True, "gainers": [], "losers": [],
                              "note": "مفيش جلسة مفتوحة"},
        "sources": [{"title": "TradingView (EGX)", "url": "https://www.tradingview.com/markets/stocks-egypt/"},
                    {"title": "Yahoo Finance (history)", "url": "https://finance.yahoo.com/quote/COMI.CA"}],
    }


def accum_list(raw, rows, path):
    """قايمة مود «تجميع» لكل السوق. شمعة آخر جلسة من TradingView لأن Yahoo بيتأخر يوم في المصري،
    ولو الجلسة دي اتحسبت قبل كده على أسهم أكتر بنسيب القديمة (accum.keep)."""
    session, _ = accum.last_done("EGX")
    tv = {x["sym"]: x for x in raw}
    src = []
    for r in rows:
        x, bars_ = tv.get(r["t"]) or {}, r.get("_year") or []
        if bh_session.local_date("EGX", num(x.get("time"))) == session:
            bars_ = [b for b in bars_ if b[0] < session] + [[session, *(num(x.get(k)) for k in ("open", "high", "low", "close", "volume"))]]
        src.append({"t": r["t"], "name": r.get("name"), "bars": bars_})
    out = accum.build(src, "EGX", session)
    out["recent"] = accum.recent(src, "EGX", session)
    log(f"  تجميع: {len(out['stocks'])} سهم بدأ يطلع في جلسة {session} (من {out['checked']} سهم ليه شمعة الجلسة)")
    return accum.keep(out, prev_accum(path))


def prev_accum(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f).get("accum")
    except (OSError, ValueError, AttributeError):
        return None


def off_board(raw, board, args, cfg, idx, budget=420):
    """باقي أسهم السوق اللي مش على اللوحة: نفس الحساب بالظبط، عشان «حلّل» يرد على أي سهم مصري.
    من غير تقدير A/B/C: التقدير ترتيب بين أسهم اللوحة. السهم اللي وقته خلص أو فشل مش بيدخل الملف."""
    end = time.monotonic() + budget
    have = {r["t"] for r in board}

    def one(item):
        rank, tv = item
        if time.monotonic() > end:
            return None
        try:
            r = egx_row(tv, cfg, idx)
        except Exception as e:
            log(f"  {tv['sym']} (بره اللوحة) ✗ {e}")
            return None
        p, v = num(tv.get("close")), num(tv.get("Value.Traded")) or 0
        r["off"] = {"rank": rank, "why": "price" if p > args.max_price else "value" if v < args.min_value else "rank"}
        r["egxPlan"], r["atr"] = egx_plan(r), (r.get("tech") or {}).get("atr")
        return r

    todo = [(i, tv) for i, tv in enumerate(raw, 1) if tv["sym"] not in have and (num(tv.get("close")) or 0) > 0]
    with ThreadPoolExecutor(6) as ex:
        rows = [r for r in ex.map(one, todo) if r]
    egx_grade(rows, idx)
    for r in rows:
        r.update(grade=None, gradeWhy=["offBoard"], newRank=None)
    log(f"  بره اللوحة: {len(rows)} من {len(todo)} سهم اتحلل")
    return rows


def api_fund(row):
    m, tech, lv = row.get("m") or {}, row.get("tech") or {}, row.get("levels") or {}
    return {
        "name": row.get("name"),
        "priceA": {"value": row.get("price"), "source": "TradingView (EGX)"},
        "priceB": {"value": None, "source": ""},
        "changePct": row.get("chg"), "volume": row.get("vol"), "avgVolume": row.get("avg"),
        "dayHigh": row.get("dayH"), "dayLow": row.get("dayL"),
        "premarketHigh": None, "premarketLow": None,
        "week52High": row.get("h52"), "week52Low": row.get("l52"), "marketCap": row.get("mcap"),
        "float": None, "shortInterestPct": None,
        "fundamentals": {"profitMargin": m.get("pm"), "revenueGrowth": m.get("rg"), "earningsGrowth": m.get("eg"),
                         "debtToEquity": m.get("de"), "currentRatio": m.get("cr"), "freeCashFlow": m.get("fcf"),
                         "operatingCashFlow": None, "cash": None, "forwardEpsGrowth": None,
                         "analystRating": ({1.0: "buy", 2.0: "buy", 3.0: "hold", 4.0: "sell"}.get(m.get("rec")))},
        "sec": {"dilution": None, "reverseSplit12m": None, "haltedToday": None, "filings": []},
        "nextEarnings": None,
        "borrow": {"available": None, "feePct": None, "source": ""},
        "fundamentalNotes": "إفصاحات البورصة والرقابة المالية مش متاحة من مصدر مجاني للسيرفر، فخطر زيادة الأسهم وتجميع الأسهم وإيقاف التداول بيظهروا — .",
        "news": [], "newsVerdict": "none", "newsImpactFinancials": "", "newsImpactPrice": "",
        "levels": {"dailySupport": [p for p, _ in (lv.get("dS") or [])],
                   "dailyResistance": [p for p, _ in (lv.get("dR") or [])],
                   "weeklySupport": [p for p, _ in (lv.get("wS") or [])],
                   "weeklyResistance": [p for p, _ in (lv.get("wR") or [])]},
        "levelsBasis": "قمم وقيعان حقيقية من تاريخ السهم: يومي آخر 6 شهور، أسبوعي آخر 3 سنين",
        "supportHistory": row.get("supportHistory"),
        "pe": row.get("pe"), "pb": row.get("pb"), "roe": row.get("roe"),
        "sources": row.get("sources") or [],
    }


def api_tech(row, idx):
    tech = row.get("tech") or {}
    return {
        "bars": row.get("bars40") or [], "ma50": tech.get("dma50"), "ma200": tech.get("dma200"),
        "vwapToday": None, "atr14": tech.get("atr"), "rsi14": tech.get("rsi14"),
        "sectorEtf": "", "sectorEtf20d": None, "spy20d": None,
        "indexChg1m": (idx or {}).get("chg1m"), "impliedVol": None,
        "levels": row.get("levels") or {},      # شارت الكارت بيرسم كل المستويات مستطيلات، مش الأقرب بس
        "sources": [{"title": "Yahoo Finance historical", "url": f"https://finance.yahoo.com/quote/{row['t']}.CA/history"}],
    }


def main():
    ap = argparse.ArgumentParser(description="سكرينر البورصة المصرية")
    ap.add_argument("--site", default="site")
    ap.add_argument("--top", type=int, default=60, help="أقصى عدد أسهم بعد الفلترة")
    ap.add_argument("--deep", type=int, default=12, help="عدد الأسهم اللي بيتحلل لها التاريخ")
    ap.add_argument("--max-price", type=float, default=50.0)
    ap.add_argument("--min-value", type=float, default=5e6, help="أقل قيمة تداول بالجنيه")
    args = ap.parse_args()

    cfg = dict(CONFIG)
    now = dt.datetime.now(CAIRO)
    log("سكرينر EGX: قراءة قائمة السوق من TradingView ...")
    try:
        raw = tv_scan()
    except Exception as e:
        log(f"فشل قراءة قائمة EGX: {e}")
        return
    log(f"  {len(raw)} سهم في السوق")
    all_idx = tv_indices()
    idx = all_idx.get("EGX 30") or {"name": "EGX30", "close": None, "chg": None, "chg1m": None}
    rows = []
    for tv in raw:
        p, v = num(tv.get("close")), num(tv.get("Value.Traded"))
        if p is None or p <= 0 or p > args.max_price:
            continue
        if v is None or v < args.min_value:
            continue
        rows.append({"tv": tv, "value": v})
    rows.sort(key=lambda r: -r["value"])
    rows = rows[: args.top]
    log(f"  {len(rows)} سهم مطابق للفلتر: سعر ≤ {args.max_price} ج.م وقيمة تداول ≥ {args.min_value/1e6:.0f} مليون")
    if not rows:
        write_json(os.path.join(args.site, "data", "api", "egx", "scan.json"),
                   {"asOf": now.strftime("%Y-%m-%d %H:%M") + " القاهرة", "spy20d": None, "index": idx,
                    "stocks": [], "sources": [], "stamp": stamp()})
        return

    deep = [r["tv"] for r in rows[: args.deep]]
    out_rows = []
    for i, tv in enumerate(deep, 1):
        try:
            out_rows.append(egx_row(tv, cfg, idx))
            log(f"  ({i}/{len(deep)}) {tv['sym']} ✓")
        except Exception as e:
            log(f"  ({i}/{len(deep)}) {tv['sym']} ✗ {e}")
        time.sleep(0.2)

    base = os.path.join(args.site, "data", "api", "egx")
    os.makedirs(os.path.join(base, "fund"), exist_ok=True)
    os.makedirs(os.path.join(base, "tech"), exist_ok=True)
    for _r in out_rows:
        _r["egxPlan"] = egx_plan(_r)
        _r["atr"] = (_r.get("tech") or {}).get("atr")
    egx_grade(out_rows, idx)
    for r in out_rows:
        write_json(os.path.join(base, "fund", f"{r['t']}.json"), api_fund(r))
        write_json(os.path.join(base, "tech", f"{r['t']}.json"), api_tech(r, idx))
    _state, _ = session_state(now)
    _moves = day_moves(rows, now, _state)
    log(f"  من الافتتاح: {len(_moves['gainers'])} صاعدة، {len(_moves['losers'])} هابطة — {_moves['note']}")
    publish_json(os.path.join(base, "scan.json"), {**api_scan(out_rows, idx, now, _moves, all_idx, prev_tiles(os.path.join(base, "scan.json"))), "stamp": stamp()}, rows=out_rows)
    write_json(os.path.join(base, "full.json"), {**stamp(), "asOf": now.strftime("%Y-%m-%d %H:%M"),
                                                 "index": idx, "rows": [{k: v for k, v in r.items() if k != "_year"} for r in out_rows]})
    # بعد نشر ملف اللوحة: أي مشكلة هنا ما تأثرش عليها. الملف بيتكتب دايماً لأن الصفحة بتقراه
    try:
        rest = off_board(raw, out_rows, args, cfg, idx)
    except Exception as e:
        log(f"  تحليل باقي السوق فشل: {e}")
        rest = []
    for r in rest:
        write_json(os.path.join(base, "tech", f"{r['t']}.json"), api_tech(r, idx))
    api, others = api_scan(rest, idx, now, None, all_idx), os.path.join(base, "others.json")
    try:
        acc = accum_list(raw, out_rows + rest, others)
    except Exception as e:
        log(f"::warning::قايمة التجميع ما اتحسبتش: {e}")
        acc = prev_accum(others)
    write_json(others,
               {**{k: api[k] for k in ("generated_at", "dataSession", "rulesVersion", "levelsRule", "asOf", "session")},
                "boardSize": len(out_rows), "accum": acc, "stocks": [{**s, "off": r["off"]} for s, r in zip(api["stocks"], rest)]})
    log(f"تم: {len(out_rows)} سهم محلَّل، القائمة {len(out_rows)}، EGX30 {idx.get('close')} ({idx.get('chg')}%)")


if __name__ == "__main__":
    main()
