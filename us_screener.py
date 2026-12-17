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
import math
import os
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import yfinance as yf

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

ET = ZoneInfo("America/New_York")

CONFIG = {
    "MIN_PRICE": 0.3,        # نطاق واسع في الخادم؛ الفلترة الدقيقة في الصفحة
    "MAX_PRICE": 100.0,
    "TOP_N": 60,             # عدد الأسهم المنشورة في quick.json (لوحة الفلاتر تختار منها)
    "DEEP_N": 12,            # عدد الأسهم ذات التحليل الكامل (أقصى اختيار في اللوحة)
    "MIN_REL_VOLUME": 1.0,   # حجم اليوم ÷ المتوسط (الفلترة الدقيقة في الصفحة)
    "LONG_SCORE": 65,
    "SHORT_SCORE": 35,
    "MIN_MCAP": 1_000_000,
    "NEWS_DAYS": 3,
    "LEVELS_PER_SIDE": 3,
    "WORKERS": 4,
    "UNIVERSE_SIZE": 250,
    "CLAUDE_MODEL": os.environ.get("CLAUDE_MODEL", "claude-sonnet-5-5"),
}

ALLOWED_EXCHANGES = {"NYQ", "NMS", "NGM", "NCM", "ASE"}   # NYSE و NASDAQ
# أي رمز/اسم فيه إشارة إلى ETF أو ETN أو warrant أو right أو unit أو OTC → مستبعد
BAD_WORDS = ("etf", "e.t.f", "etn", "warrant", "right", "unit", "fund", "trust", "index",
             "notes due", "preferred", "depositary", "adr", "otc")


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
    """أسهم أمريكية من NYSE/NASDAQ داخل نطاق السعر، مرتبة بحجم التداول."""
    quotes = {}
    try:
        from yfinance import EquityQuery as EQ
        q = EQ("and", [
            EQ("eq", ["region", "us"]),
            EQ("btwn", ["intradayprice", cfg["MIN_PRICE"], cfg["MAX_PRICE"]]),
            EQ("gt", ["dayvolume", 100000]),
        ])
        res = _screen_call(q, min(cfg["UNIVERSE_SIZE"], 250), sortField="dayvolume", sortAsc=False)
        for qt in (res or {}).get("quotes", []):
            if qt.get("symbol"):
                quotes[qt["symbol"]] = qt
        log(f"الاستعلام أعاد {len(quotes)} سهم")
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
    return not any(w in name for w in BAD_WORDS)


def build_table(quotes, cfg):
    """يطبق الفلاتر ويرتب حسب الحجم النسبي ويعيد العدد المطلوب فقط."""
    rows = []
    for q in quotes:
        if not is_plain_equity(q):
            continue
        price = num(q.get("regularMarketPrice"))
        vol = num(q.get("regularMarketVolume"))
        avg = num(q.get("averageDailyVolume3Month")) or num(q.get("averageDailyVolume10Day"))
        mcap = num(q.get("marketCap"))
        if price is None or not (cfg["MIN_PRICE"] <= price <= cfg["MAX_PRICE"]):
            continue
        if vol is None or vol <= 0 or not avg:
            continue
        if mcap is not None and mcap < cfg["MIN_MCAP"]:
            continue
        rel = vol / avg
        if rel < cfg["MIN_REL_VOLUME"]:
            continue
        rows.append({
            "t": q.get("symbol").upper(),
            "name": q.get("longName") or q.get("shortName") or q.get("symbol"),
            "price": r2(price), "chg": r2(q.get("regularMarketChangePercent")),
            "vol": int(vol), "avg": int(avg), "rel": r2(rel),
            "hi": r2(q.get("regularMarketDayHigh")), "lo": r2(q.get("regularMarketDayLow")),
            "mcap": mcap,
        })
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    df = df.drop_duplicates("t")
    df = df.sort_values(["rel", "vol"], ascending=False)
    return df.head(int(cfg["TOP_N"])).reset_index(drop=True)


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
    eg_f = m.get("egFwd")
    items.append(("نمو الأرباح المتوقع",
                  None if eg_f is None else (1 if eg_f > 0.10 else .6 if eg_f > 0 else .2), 1.5))
    rec = m.get("rec")  # 1 شراء ... 5 بيع
    items.append(("رأي المحللين",
                  None if rec is None else (1.0 if rec <= 2.0 else .5 if rec <= 3.5 else 0.0), 0.5))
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


def support_resistance(df, price, window, tol, n):
    zones = cluster(pivots(df, window), tol)
    sup = sorted([z for z in zones if z[0] < price], key=lambda z: -z[0])[:n]
    res = sorted([z for z in zones if z[0] > price], key=lambda z: z[0])[:n]
    return [(round(p, 2), c) for p, c in sup], [(round(p, 2), c) for p, c in res]


def premarket_range(t):
    try:
        intr = t.history(period="5d", interval="5m", prepost=True)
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
# 5) تحليل سهم واحد
# ============================================================
def session_state(now_et):
    t = now_et.time()
    if dt.time(4, 0) <= t < dt.time(9, 30):
        return "premarket", "بيانات جلسة ما قبل الافتتاح"
    if dt.time(9, 30) <= t < dt.time(16, 0):
        return "open", "السوق مفتوح — بيانات لحظية قد تتأخر ~15 دقيقة"
    return "closed", "السوق مقفول — الأرقام من آخر جلسة"


def analyze(sym, cfg, base=None):
    base = dict(base or {})
    t = yf.Ticker(sym)
    try:
        info = t.info or {}
    except Exception:
        info = {}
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

    score, items, got_w, total_w = score_metrics(m)
    cat, cat_key = classify(score, cfg["LONG_SCORE"], cfg["SHORT_SCORE"])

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
                  "verdict": n["verdict"], "fin": n["fin"], "prc": n["prc"]} for n in news],
        "dilutionHits": dil_hits,
        "levels": levels,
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


def write_json(path, payload):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(clean(payload), f, ensure_ascii=False)


def stamp():
    now = dt.datetime.now(ET)
    state, note = session_state(now)
    return {"updated": now.isoformat(), "updated_et": now.strftime("%Y-%m-%d %H:%M"),
            "session": state, "sessionNote": note}


# ============================================================
# 6) التشغيل
# ============================================================
def main():
    ap = argparse.ArgumentParser(description="سكرينر الأسهم الأمريكية")
    ap.add_argument("--min-price", type=float, default=CONFIG["MIN_PRICE"])
    ap.add_argument("--max-price", type=float, default=CONFIG["MAX_PRICE"])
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
    cfg.update(MIN_PRICE=args.min_price, MAX_PRICE=args.max_price, TOP_N=args.top, DEEP_N=args.deep,
               MIN_REL_VOLUME=args.min_rel, LONG_SCORE=args.long, SHORT_SCORE=args.short)

    # سهم واحد
    if args.ticker:
        sym = args.ticker.strip().upper()
        log(f"تحليل سهم واحد: {sym}")
        row = analyze(sym, cfg)
        if args.site:
            write_json(os.path.join(args.site, "data", "one", f"{sym}.json"), {**stamp(), "row": row})
            refresh_one_index(args.site)
        print(json.dumps(clean(row), ensure_ascii=False)[:1500])
        return

    log(f"الفحص: سعر {cfg['MIN_PRICE']}$-{cfg['MAX_PRICE']}$ ، حجم نسبي ≥ {cfg['MIN_REL_VOLUME']} ، عدد {cfg['TOP_N']}")
    quotes = fetch_universe(cfg)
    df = build_table(quotes, cfg)
    if df.empty:
        log("لا أسهم مطابقة للشروط الآن.")
        if args.site:
            write_json(os.path.join(args.site, "data", "quick.json"), {**stamp(), "rows": []})
        return

    rows = df.to_dict("records")
    deep_rows = rows[:int(cfg["DEEP_N"])]
    log(f"النتيجة: {len(rows)} سهم — {', '.join(r['t'] for r in rows)}")
    if args.site:
        write_json(os.path.join(args.site, "data", "quick.json"),
                   {**stamp(), "rows": [{"t": r["t"], "name": r["name"], "price": r["price"], "chg": r["chg"],
                                          "vol": r["vol"], "avg": r["avg"], "rel": r["rel"],
                                          "hi": r["hi"], "lo": r["lo"], "mcap": r["mcap"]} for r in rows]})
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
                   {**stamp(), "cfg": {"min": cfg["MIN_PRICE"], "max": cfg["MAX_PRICE"],
                                        "longT": cfg["LONG_SCORE"], "shortT": cfg["SHORT_SCORE"]},
                    "rows": results})
        write_excel(results, os.path.join(args.site, "screener.xlsx"))
    if args.site:
        refresh_one_index(args.site)
    print("\n" + "=" * 50)
    for r in results:
        print(f"  {r['t']:<6} {r['price']}$  {r['chg']}%  ×{r['rel']}  {r['score']}  {r['cat']}")
    log("تم.")


if __name__ == "__main__":
    main()
