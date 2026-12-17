#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
سكرينر الأسهم الأمريكية
=======================
1) يلتقط الأسهم ذات أحجام التداول العالية (بسعر من 1 إلى 20$) ويفصل الصاعدة عن الهابطة.
2) يفحص القوائم المالية ويعطي كل شركة درجة قوة مالية (0-100) ثم يصنّفها:
   استثمار طويل الأجل / مراقبة / مرشح للبيع على المكشوف.
3) يفحص أخبار الشركة: هل يوجد خبر؟ هل هو في صالحها أم ضدها؟ وأثره على القوائم المالية والسعر.
4) يحدد الدعوم والمقاومات على الفريم الأسبوعي واليومي، وأعلى/أقل سعر في جلسة ما قبل الافتتاح،
   وأعلى/أقل سعر خلال 52 أسبوع، وموقع السعر الحالي داخل نطاق السنة.

التشغيل:
    pip install -r requirements.txt
    python us_screener.py
    python us_screener.py --min-price 1 --max-price 20 --top 40
    python us_screener.py --tickers-file my_list.txt      (قائمة أسهم خاصة بك، سهم في كل سطر)
    python us_screener.py --mode quick --site site        (يستخدمه GitHub تلقائياً لتحديث صفحة التطبيق)

تحليل الأخبار بالذكاء الاصطناعي (اختياري): ضع مفتاح Anthropic API في المتغير ANTHROPIC_API_KEY.
بدونه يستخدم السكرينر تحليلاً آلياً بالكلمات المفتاحية.

تنبيه: أداة فحص وتصفية فقط، وليست توصية بالشراء أو البيع.
"""

import argparse
import datetime as dt
import json
import math
import os
import sys
import time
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

# ============================================================
# الإعدادات — عدّلها كما تريد
# ============================================================
CONFIG = {
    "MIN_PRICE": 1.0,          # أقل سعر للسهم
    "MAX_PRICE": 20.0,         # أعلى سعر للسهم
    "MIN_DAY_VOLUME": 500_000,  # أقل حجم تداول اليوم
    "MIN_AVG_VOLUME": 300_000,  # أقل متوسط حجم تداول (3 شهور) — لاستبعاد الأسهم عديمة السيولة
    "MIN_REL_VOLUME": 1.5,     # حجم اليوم ÷ المتوسط (1.5 = أعلى من المعتاد بـ 50%)
    "UNIVERSE_SIZE": 250,      # عدد الأسهم المسحوبة من ياهو في الخطوة الأولى
    "TOP_N_DEEP": 40,          # عدد الأسهم التي تُحلَّل بالكامل (الأعلى سيولة نسبية)
    "NEWS_DAYS": 3,            # الأخبار خلال آخر كم يوم
    "LONG_SCORE": 65,          # درجة مالية >= هذا الرقم ← استثمار طويل الأجل
    "SHORT_SCORE": 35,         # درجة مالية <= هذا الرقم ← مرشح للبيع على المكشوف
    "LEVELS_PER_SIDE": 3,      # عدد مستويات الدعم/المقاومة لكل جهة
    "WORKERS": 4,              # عدد الأسهم التي تُفحص بالتوازي (لا ترفعه كثيراً لتجنب حظر ياهو)
    "CLAUDE_MODEL": os.environ.get("CLAUDE_MODEL", "claude-sonnet-5-5"),
}


# ============================================================
# أدوات مساعدة
# ============================================================
def num(x):
    """يحوّل القيمة إلى رقم أو None."""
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
# الخطوة 1: الأسهم ذات أحجام التداول العالية
# ============================================================
def _screen_call(query, size, **kw):
    """yf.screen يختلف اسم معامل العدد بين الإصدارات."""
    for key in ("size", "count"):
        try:
            return yf.screen(query, **{key: size}, **kw)
        except TypeError:
            continue
    return yf.screen(query, **kw)


def fetch_universe_yahoo(cfg):
    quotes = {}
    # استعلام مخصص: أسهم أمريكية، سعر ضمن النطاق، حجم تداول عالٍ، مرتبة بحجم التداول
    try:
        from yfinance import EquityQuery as EQ
        q = EQ("and", [
            EQ("eq", ["region", "us"]),
            EQ("btwn", ["intradayprice", cfg["MIN_PRICE"], cfg["MAX_PRICE"]]),
            EQ("gt", ["dayvolume", cfg["MIN_DAY_VOLUME"]]),
        ])
        res = _screen_call(q, min(cfg["UNIVERSE_SIZE"], 250), sortField="dayvolume", sortAsc=False)
        for qt in (res or {}).get("quotes", []):
            quotes[qt.get("symbol")] = qt
        log(f"الاستعلام المخصص أعاد {len(quotes)} سهم")
    except Exception as e:
        log(f"تعذر الاستعلام المخصص ({e}) — سأستخدم القوائم الجاهزة")

    # قوائم ياهو الجاهزة كمصدر إضافي
    for name in ("most_actives", "day_gainers", "day_losers", "small_cap_gainers"):
        try:
            res = _screen_call(name, 100)
            for qt in (res or {}).get("quotes", []):
                quotes.setdefault(qt.get("symbol"), qt)
        except Exception as e:
            log(f"تعذر جلب قائمة {name}: {e}")
    return list(quotes.values())


def fetch_universe_from_file(path):
    with open(path, encoding="utf-8") as f:
        symbols = [s.strip().upper() for s in f if s.strip() and not s.startswith("#")]
    out = []
    for s in symbols:
        try:
            fi = yf.Ticker(s).fast_info
            last, prev = num(fi.get("lastPrice")), num(fi.get("previousClose"))
            out.append({
                "symbol": s, "shortName": s, "quoteType": "EQUITY",
                "regularMarketPrice": last,
                "regularMarketChangePercent": (last / prev - 1) * 100 if last and prev else None,
                "regularMarketVolume": num(fi.get("lastVolume")),
                "averageDailyVolume3Month": num(fi.get("threeMonthAverageVolume")),
                "marketCap": num(fi.get("marketCap")),
            })
        except Exception as e:
            log(f"{s}: تعذر جلب البيانات ({e})")
    return out


def build_volume_table(quotes, cfg):
    rows = []
    for q in quotes:
        if not q or q.get("quoteType", "EQUITY") != "EQUITY":
            continue
        price = num(q.get("regularMarketPrice"))
        vol = num(q.get("regularMarketVolume"))
        avg = num(q.get("averageDailyVolume3Month")) or num(q.get("averageDailyVolume10Day"))
        if price is None or not (cfg["MIN_PRICE"] <= price <= cfg["MAX_PRICE"]):
            continue
        if vol is None or vol < cfg["MIN_DAY_VOLUME"]:
            continue
        if avg is not None and avg < cfg["MIN_AVG_VOLUME"]:
            continue
        rel = vol / avg if avg else None
        rows.append({
            "السهم": q.get("symbol"),
            "الشركة": q.get("longName") or q.get("shortName") or q.get("symbol"),
            "السعر": r2(price),
            "التغير %": r2(q.get("regularMarketChangePercent")),
            "حجم اليوم": int(vol),
            "متوسط الحجم 3 شهور": int(avg) if avg else None,
            "الحجم النسبي": r2(rel),
            "أعلى اليوم": r2(q.get("regularMarketDayHigh")),
            "أقل اليوم": r2(q.get("regularMarketDayLow")),
            "القيمة السوقية": num(q.get("marketCap")),
        })
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    df = df.drop_duplicates("السهم")
    df["_sort"] = df["الحجم النسبي"].fillna(0)
    df = df.sort_values(["_sort", "حجم اليوم"], ascending=False).drop(columns="_sort")
    df["الاتجاه"] = np.where(df["التغير %"].fillna(0) >= 0, "صاعد", "هابط")
    return df.reset_index(drop=True)


# ============================================================
# الخطوة 2: القوة المالية
# ============================================================
def _get(df, names, col):
    if df is None or df.empty or col >= df.shape[1]:
        return None
    for n in names:
        if n in df.index:
            v = num(df.loc[n].iloc[col])
            if v is not None:
                return v
    return None


def piotroski(t):
    """مؤشر بيوتروسكي (0-9) من القوائم السنوية. يرجع (الدرجة، عدد الاختبارات المتاحة)."""
    try:
        fin, bs, cf = t.financials, t.balance_sheet, t.cashflow
    except Exception:
        return None, 0
    if fin is None or bs is None or fin.empty or bs.empty or fin.shape[1] < 2 or bs.shape[1] < 2:
        return None, 0

    NI = ["Net Income", "Net Income Common Stockholders"]
    TA = ["Total Assets"]
    CFO = ["Operating Cash Flow", "Total Cash From Operating Activities", "Cash Flow From Continuing Operating Activities"]
    LTD = ["Long Term Debt", "Long Term Debt And Capital Lease Obligation"]
    CA = ["Current Assets", "Total Current Assets"]
    CL = ["Current Liabilities", "Total Current Liabilities"]
    SH = ["Ordinary Shares Number", "Share Issued"]
    GP = ["Gross Profit"]
    REV = ["Total Revenue", "Operating Revenue"]

    ni0, ni1 = _get(fin, NI, 0), _get(fin, NI, 1)
    ta0, ta1 = _get(bs, TA, 0), _get(bs, TA, 1)
    cfo0 = _get(cf, CFO, 0)
    tests = []

    def add(cond):
        if cond is not None:
            tests.append(bool(cond))

    roa0 = ni0 / ta0 if ni0 is not None and ta0 else None
    roa1 = ni1 / ta1 if ni1 is not None and ta1 else None
    add(roa0 > 0 if roa0 is not None else None)
    add(cfo0 > 0 if cfo0 is not None else None)
    add(roa0 > roa1 if roa0 is not None and roa1 is not None else None)
    add(cfo0 > ni0 if cfo0 is not None and ni0 is not None else None)

    l0, l1 = _get(bs, LTD, 0), _get(bs, LTD, 1)
    if ta0 and ta1:
        add((l0 or 0) / ta0 <= (l1 or 0) / ta1)
    ca0, ca1, cl0, cl1 = _get(bs, CA, 0), _get(bs, CA, 1), _get(bs, CL, 0), _get(bs, CL, 1)
    if ca0 and ca1 and cl0 and cl1:
        add(ca0 / cl0 > ca1 / cl1)
    s0, s1 = _get(bs, SH, 0), _get(bs, SH, 1)
    if s0 and s1:
        add(s0 <= s1)
    gp0, gp1, rv0, rv1 = _get(fin, GP, 0), _get(fin, GP, 1), _get(fin, REV, 0), _get(fin, REV, 1)
    if gp0 is not None and gp1 is not None and rv0 and rv1:
        add(gp0 / rv0 > gp1 / rv1)
    if rv0 and rv1 and ta0 and ta1:
        add(rv0 / ta0 > rv1 / ta1)

    if len(tests) < 5:
        return None, len(tests)
    return round(sum(tests) / len(tests) * 9, 1), len(tests)


def _tier(v, steps):
    """steps: قائمة (حد، درجة) مرتبة تنازلياً. يرجع درجة 0..1."""
    if v is None:
        return None
    for th, sc in steps:
        if v > th:
            return sc
    return 0.0


def financial_strength(t, info, price):
    parts = []  # (درجة 0..1, وزن)
    notes = []

    pm = num(info.get("profitMargins"))
    roe = num(info.get("returnOnEquity"))
    rg = num(info.get("revenueGrowth"))
    eg = num(info.get("earningsGrowth"))
    de = num(info.get("debtToEquity"))           # ياهو يعطيها كنسبة مئوية (50 = 0.5)
    cr = num(info.get("currentRatio"))
    fcf = num(info.get("freeCashflow"))
    ocf = num(info.get("operatingCashflow"))
    cash = num(info.get("totalCash"))
    fwd, trl = num(info.get("forwardEps")), num(info.get("trailingEps"))
    target = num(info.get("targetMeanPrice"))
    rec = num(info.get("recommendationMean"))  # 1 شراء قوي ... 5 بيع

    parts += [
        (_tier(pm, [(0.15, 1), (0.05, .7), (0, .4)]), 1.5),
        (_tier(roe, [(0.15, 1), (0.08, .7), (0, .4)]), 1.0),
        (_tier(rg, [(0.15, 1), (0.05, .7), (0, .4)]), 1.5),
        (_tier(eg, [(0.15, 1), (0.05, .7), (0, .4)]), 1.0),
        (None if de is None else (1 if de < 50 else .7 if de < 100 else .4 if de < 200 else 0), 1.5),
        (_tier(cr, [(2, 1), (1.5, .8), (1, .5)]), 1.0),
        (None if fcf is None else (1.0 if fcf > 0 else 0.0), 1.5),
        (None if ocf is None else (1.0 if ocf > 0 else 0.0), 1.0),
    ]
    # توقعات النمو
    if fwd is not None and trl is not None:
        if trl > 0:
            g = fwd / trl - 1
            parts.append((1 if g > .1 else .6 if g > 0 else .2, 1.5))
        else:
            parts.append((.6 if fwd > trl else .1, 1.5))
    if target and price:
        up = target / price - 1
        parts.append((1 if up > .25 else .7 if up > .1 else .4 if up > 0 else 0, 0.5))
    if rec is not None:
        parts.append((max(0.0, min(1.0, (5 - rec) / 4)), 0.5))

    f_score, n_tests = piotroski(t)
    if f_score is not None:
        parts.append((f_score / 9, 2.5))

    avail = [(s, w) for s, w in parts if s is not None]
    total_w = sum(w for _, w in parts)
    got_w = sum(w for _, w in avail)
    metrics = {"pm": pm, "roe": roe, "rg": rg, "eg": eg, "de": de, "cr": cr, "fcf": fcf, "ocf": ocf, "cash": cash,
               "fwdEps": fwd, "trlEps": trl, "target": target, "rec": rec}
    if got_w < 0.4 * total_w:
        return None, f_score, "بيانات مالية غير كافية", metrics

    score = round(sum(s * w for s, w in avail) / got_w * 100)

    if fcf is not None and fcf < 0 and cash is not None and cash > 0:
        runway = cash / abs(fcf)
        if runway < 1:
            notes.append(f"السيولة تكفي ~{runway*12:.0f} شهر فقط (خطر زيادة رأس المال)")
    if de is not None and de > 200:
        notes.append("ديون مرتفعة")
    if rg is not None and rg > 0.15:
        notes.append("نمو إيرادات قوي")
    if pm is not None and pm < 0:
        notes.append("الشركة تخسر")
    return score, f_score, "، ".join(notes), metrics


def classify(score, cfg):
    if score is None:
        return "غير مصنّف (بيانات ناقصة)"
    if score >= cfg["LONG_SCORE"]:
        return "استثمار طويل الأجل"
    if score <= cfg["SHORT_SCORE"]:
        return "مرشح للبيع على المكشوف"
    return "مراقبة"


# ============================================================
# الخطوة 3: الأخبار
# ============================================================
KEYWORDS = [
    # (كلمات, اتجاه, أثر مالي, أثر على السعر)
    (["bankruptcy", "chapter 11", "insolven"], -2,
     "خطر على استمرار الشركة، وقد تُمحى حقوق المساهمين", "ضغط هبوطي شديد مع تذبذب عنيف"),
    (["delist"], -2, "خطر الشطب من البورصة يقلل السيولة والثقة", "ضغط هبوطي"),
    (["offering", "dilut", "private placement", "warrants", "at-the-market", "shelf"], -1,
     "زيادة عدد الأسهم = تخفيف ملكية المساهمين، لكنها تضيف سيولة للشركة", "ضغط هبوطي عادةً"),
    (["reverse split", "reverse stock split"], -1,
     "لا يغيّر قيمة الشركة، وغالباً علامة ضعف السعر", "ضغط هبوطي بعد التنفيذ غالباً"),
    (["downgrade"], -1, "—", "ضغط على السعر بعد خفض تقييم المحللين"),
    (["miss", "below estimates", "cuts guidance", "lowers guidance", "lowered guidance", "guidance cut", "weak outlook"], -1,
     "أرباح/إيرادات أو توقعات أضعف من المنتظر تضعف الصورة المالية القادمة", "ضغط هبوطي"),
    (["lawsuit", "investigation", "probe", "subpoena", "recall", "class action", "fraud"], -1,
     "مخاطر قانونية وتكاليف محتملة", "ضغط هبوطي وعدم يقين"),
    (["going concern", "default", "layoff", "restructuring"], -1,
     "إشارة ضعف تشغيلي أو مالي", "ضغط هبوطي"),
    (["beat", "tops estimates", "above estimates", "raises guidance", "raised guidance", "record revenue", "record quarter"], 1,
     "نتائج أو توقعات أفضل من المنتظر تحسن الربحية المتوقعة", "دعم صعودي"),
    (["upgrade", "price target raised", "raises price target"], 1, "—", "دعم صعودي بعد رفع التقييم"),
    (["to be acquired", "acquired by", "takeover", "buyout", "merger agreement", "definitive agreement"], 1,
     "صفقة استحواذ: إن كانت الشركة هي المستحوَذ عليها يقترب السعر من سعر الصفقة", "قفزة سعرية غالباً ثم ثبات قرب سعر الصفقة"),
    (["acquire", "acquisition"], 0,
     "استحواذ قد يضيف إيرادات لكنه قد يزيد الديون أو عدد الأسهم", "حسب شروط الصفقة"),
    (["contract", "order", "partnership", "collaboration", "agreement", "deal"], 1,
     "إيرادات مستقبلية محتملة وتحسن في وضع الشركة", "دعم صعودي"),
    (["fda approval", "approved", "approval", "clearance", "met primary endpoint", "positive data"], 1,
     "فتح باب إيرادات جديدة لمنتج", "دعم صعودي قوي غالباً"),
    (["buyback", "repurchase"], 1, "تقليل عدد الأسهم يرفع ربحية السهم", "دعم صعودي"),
    (["dividend"], 1, "توزيعات تعكس ثقة في التدفقات النقدية", "دعم صعودي محدود"),
    (["sale of", "divest", "sells its", "to sell"], 1,
     "بيع أصل يوفر سيولة قد تُستخدم لسداد الديون", "إيجابي غالباً إذا خُصصت الحصيلة لخفض الديون"),
    (["repay", "debt reduction", "refinanc", "pay down"], 1, "خفض الديون أو تكلفتها يحسن الميزانية", "دعم صعودي"),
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
        provider = (c.get("provider") or {}).get("displayName") if isinstance(c.get("provider"), dict) else it.get("publisher")
        url = ((c.get("canonicalUrl") or {}).get("url") or (c.get("clickThroughUrl") or {}).get("url") or it.get("link"))
        out.append({"title": title, "summary": c.get("summary") or c.get("description") or "",
                    "when": when, "provider": provider, "url": url})
    return out


def rule_based_analysis(news):
    if not news:
        return {"sentiment": "لا يوجد خبر", "impact_financials": "", "impact_price": "", "summary": ""}
    total, fin, prc, hits = 0.0, [], [], []
    for n in news:
        text = f"{n['title']} {n['summary']}".lower()
        for words, direction, f_imp, p_imp in KEYWORDS:
            if any(w in text for w in words):
                total += direction
                hits.append(words[0])
                if f_imp != "—" and f_imp not in fin:
                    fin.append(f_imp)
                if p_imp not in prc:
                    prc.append(p_imp)
                break
        if _VADER:
            total += _VADER.polarity_scores(n["title"])["compound"]
    avg = total / len(news)
    sentiment = "إيجابي" if avg > 0.15 else "سلبي" if avg < -0.15 else "محايد"
    return {
        "sentiment": sentiment,
        "impact_financials": " | ".join(fin[:3]) or "لا يظهر أثر مباشر على القوائم من العناوين",
        "impact_price": " | ".join(prc[:3]) or "أثر غير واضح",
        "summary": f"تحليل آلي بالكلمات المفتاحية ({', '.join(sorted(set(hits))) or 'بدون كلمات مفتاحية'})",
    }


_AI_CLIENT = None


def ai_client():
    global _AI_CLIENT
    if _AI_CLIENT is None and os.environ.get("ANTHROPIC_API_KEY"):
        try:
            import anthropic
            _AI_CLIENT = anthropic.Anthropic()
        except Exception as e:
            log(f"تعذر تشغيل تحليل الذكاء الاصطناعي ({e}) — سأستخدم التحليل الآلي")
            _AI_CLIENT = False
    return _AI_CLIENT or None


def ai_analysis(sym, name, fin_context, news, cfg):
    client = ai_client()
    if not client or not news:
        return None
    headlines = "\n".join(f"- {n['title']}: {n['summary'][:300]}" for n in news[:8])
    prompt = f"""أنت محلل مالي. هذه أخبار حديثة عن سهم {sym} ({name}).
الوضع المالي المختصر: {fin_context}

الأخبار:
{headlines}

حلّل الأخبار وأجب بصيغة JSON فقط، بالعربية، بهذه المفاتيح:
{{"sentiment": "إيجابي" أو "سلبي" أو "محايد",
 "impact_financials": "أثر الخبر على القوائم المالية والوضع المالي في جملة أو جملتين",
 "impact_price": "الأثر المتوقع على سعر السهم في جملة",
 "summary": "ملخص أهم خبر في جملة"}}"""
    try:
        msg = client.messages.create(model=cfg["CLAUDE_MODEL"], max_tokens=600,
                                     messages=[{"role": "user", "content": prompt}])
        text = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
        data = json.loads(text[text.find("{"): text.rfind("}") + 1])
        data["summary"] = "تحليل بالذكاء الاصطناعي: " + data.get("summary", "")
        return data
    except Exception as e:
        log(f"{sym}: فشل تحليل الذكاء الاصطناعي ({e})")
        return None


# ============================================================
# الخطوة 4: الدعوم والمقاومات ونطاقات الأسعار
# ============================================================
def pivot_levels(df, window):
    if df is None or len(df) < 2 * window + 1:
        return []
    h, l = df["High"].to_numpy(), df["Low"].to_numpy()
    lv = []
    for i in range(window, len(df) - window):
        if h[i] == h[i - window:i + window + 1].max():
            lv.append(h[i])
        if l[i] == l[i - window:i + window + 1].min():
            lv.append(l[i])
    return lv


def cluster_levels(levels, tol):
    """يدمج المستويات المتقاربة (نسبة tol) في منطقة واحدة ويعدّ عدد اللمسات."""
    groups = []
    for v in sorted(levels):
        if groups and abs(v - np.mean(groups[-1])) / np.mean(groups[-1]) <= tol:
            groups[-1].append(v)
        else:
            groups.append([v])
    return [(float(np.mean(g)), len(g)) for g in groups]


def support_resistance(df, price, window, tol, n):
    zones = cluster_levels(pivot_levels(df, window), tol)
    sup = sorted([z for z in zones if z[0] < price], key=lambda z: -z[0])[:n]
    res = sorted([z for z in zones if z[0] > price], key=lambda z: z[0])[:n]
    return [(round(p, 2), c) for p, c in sup], [(round(p, 2), c) for p, c in res]


def fmt_levels(zs):
    return "  |  ".join(f"{p:.2f} (×{c})" for p, c in zs) or "—"


def premarket_range(t):
    try:
        intr = t.history(period="5d", interval="5m", prepost=True)
    except Exception:
        return None, None
    if intr is None or intr.empty:
        return None, None
    idx = intr.index.tz_convert(ET) if intr.index.tz is not None else intr.index.tz_localize(ET)
    intr = intr.set_axis(idx)
    last_day = intr.index[-1].date()
    day = intr[intr.index.date == last_day]
    pm = day.between_time("04:00", "09:29")
    if pm.empty:
        return None, None
    return r2(pm["High"].max()), r2(pm["Low"].min())


# ============================================================
# تحليل سهم واحد
# ============================================================
def analyze(row, cfg):
    sym = row["السهم"]
    t = yf.Ticker(sym)
    out = dict(row)
    try:
        info = t.info or {}
    except Exception:
        info = {}
    price = num(row.get("السعر")) or num(info.get("currentPrice")) or num(info.get("regularMarketPrice"))

    # (2) القوة المالية
    score, f_score, notes, metrics = financial_strength(t, info, price)
    out["_metrics"] = metrics
    out["القطاع"] = info.get("sector")
    out["الدرجة المالية /100"] = score
    out["بيوتروسكي /9"] = f_score
    out["التصنيف"] = classify(score, cfg)
    out["ملاحظات مالية"] = notes

    # (3) الأخبار
    news = parse_news(t, cfg["NEWS_DAYS"])
    fin_ctx = (f"الدرجة المالية {score}/100، هامش الربح {info.get('profitMargins')}، "
               f"نمو الإيرادات {info.get('revenueGrowth')}، الدين/حقوق الملكية {info.get('debtToEquity')}")
    analysis = ai_analysis(sym, out["الشركة"], fin_ctx, news, cfg) or rule_based_analysis(news)
    out["يوجد خبر"] = "نعم" if news else "لا"
    out["عدد الأخبار"] = len(news)
    out["أحدث خبر"] = news[0]["title"] if news else ""
    out["رابط الخبر"] = news[0]["url"] if news else ""
    out["اتجاه الخبر"] = analysis.get("sentiment")
    out["أثر الخبر على القوائم المالية"] = analysis.get("impact_financials")
    out["أثر الخبر على السعر"] = analysis.get("impact_price")
    out["ملخص التحليل"] = analysis.get("summary")
    out["_news"] = news

    # (4) المستويات والنطاقات
    try:
        daily = t.history(period="1y", interval="1d", auto_adjust=False)
        weekly = t.history(period="3y", interval="1wk", auto_adjust=False)
    except Exception:
        daily = weekly = pd.DataFrame()
    if price is None and not daily.empty:
        price = float(daily["Close"].iloc[-1])
    n = cfg["LEVELS_PER_SIDE"]
    if price:
        dS, dR = support_resistance(daily.tail(130), price, 3, 0.02, n)
        wS, wR = support_resistance(weekly, price, 2, 0.035, n)
        out["_levels"] = {"dS": dS, "dR": dR, "wS": wS, "wR": wR}
        out["دعوم يومي"], out["مقاومات يومي"] = fmt_levels(dS), fmt_levels(dR)
        out["دعوم أسبوعي"], out["مقاومات أسبوعي"] = fmt_levels(wS), fmt_levels(wR)
    pm_h, pm_l = premarket_range(t)
    out["أعلى ما قبل الافتتاح"], out["أقل ما قبل الافتتاح"] = pm_h, pm_l
    if not daily.empty:
        hi, lo = float(daily["High"].max()), float(daily["Low"].min())
        out["أعلى سعر 52 أسبوع"], out["أقل سعر 52 أسبوع"] = r2(hi), r2(lo)
        if price and hi > lo:
            out["موقع السعر في نطاق السنة %"] = r2((price - lo) / (hi - lo) * 100, 1)
            out["البعد عن قمة السنة %"] = r2((price / hi - 1) * 100, 1)
            out["البعد عن قاع السنة %"] = r2((price / lo - 1) * 100, 1)
        if out.get("أعلى اليوم") is None:
            out["أعلى اليوم"] = r2(daily["High"].iloc[-1])
            out["أقل اليوم"] = r2(daily["Low"].iloc[-1])
    return out


# ============================================================
# ملف Excel
# ============================================================
MAIN_COLS = ["السهم", "الشركة", "القطاع", "السعر", "التغير %", "الاتجاه", "حجم اليوم", "الحجم النسبي",
             "التصنيف", "الدرجة المالية /100", "بيوتروسكي /9", "ملاحظات مالية",
             "يوجد خبر", "اتجاه الخبر", "أحدث خبر", "أثر الخبر على القوائم المالية", "أثر الخبر على السعر",
             "دعوم يومي", "مقاومات يومي", "دعوم أسبوعي", "مقاومات أسبوعي",
             "أعلى ما قبل الافتتاح", "أقل ما قبل الافتتاح", "أعلى اليوم", "أقل اليوم",
             "أعلى سعر 52 أسبوع", "أقل سعر 52 أسبوع", "موقع السعر في نطاق السنة %",
             "البعد عن قمة السنة %", "البعد عن قاع السنة %", "ملخص التحليل", "رابط الخبر"]


def style_sheet(ws, df):
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    ws.sheet_view.rightToLeft = True
    ws.freeze_panes = "C2"
    head_fill = PatternFill("solid", fgColor="1F3864")
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = head_fill
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.row_dimensions[1].height = 34
    green, red = PatternFill("solid", fgColor="E2F0D9"), PatternFill("solid", fgColor="FBE2E2")
    amber = PatternFill("solid", fgColor="FFF2CC")
    cols = list(df.columns)
    for i, col in enumerate(cols, start=1):
        letter = get_column_letter(i)
        longest = max([len(str(col))] + [len(str(v)) for v in df[col].head(200).tolist()])
        ws.column_dimensions[letter].width = min(max(10, longest + 2), 55)
        for r in range(2, len(df) + 2):
            cell = ws.cell(row=r, column=i)
            cell.alignment = Alignment(vertical="top", wrap_text=longest > 55)
            v = cell.value
            if col in ("التغير %",) and isinstance(v, (int, float)):
                cell.fill = green if v >= 0 else red
            if col in ("الاتجاه", "اتجاه الخبر", "التصنيف") and isinstance(v, str):
                if v in ("صاعد", "إيجابي", "استثمار طويل الأجل"):
                    cell.fill = green
                elif v in ("هابط", "سلبي", "مرشح للبيع على المكشوف"):
                    cell.fill = red
                elif v in ("مراقبة", "محايد"):
                    cell.fill = amber
            if col == "حجم اليوم" and isinstance(v, (int, float)):
                cell.number_format = "#,##0"


def write_excel(vol_df, full_df, path, cfg):
    news_rows = []
    for _, r in full_df.iterrows():
        for n in (r.get("_news") if isinstance(r.get("_news"), list) else []):
            news_rows.append({"السهم": r["السهم"], "التاريخ": n["when"].astimezone(ET).strftime("%Y-%m-%d %H:%M") if n["when"] else "",
                              "المصدر": n["provider"], "العنوان": n["title"], "الرابط": n["url"]})
    full = full_df[[c for c in MAIN_COLS if c in full_df.columns]]
    sheets = {
        "الصاعدة": vol_df[vol_df["الاتجاه"] == "صاعد"],
        "الهابطة": vol_df[vol_df["الاتجاه"] == "هابط"],
        "التحليل الكامل": full,
        "استثمار طويل الأجل": full[full["التصنيف"] == "استثمار طويل الأجل"],
        "بيع على المكشوف": full[full["التصنيف"] == "مرشح للبيع على المكشوف"],
        "مراقبة": full[full["التصنيف"].isin(["مراقبة", "غير مصنّف (بيانات ناقصة)"])],
        "الأخبار": pd.DataFrame(news_rows, columns=["السهم", "التاريخ", "المصدر", "العنوان", "الرابط"]),
    }
    summary = pd.DataFrame([
        ("وقت التشغيل (نيويورك)", dt.datetime.now(ET).strftime("%Y-%m-%d %H:%M")),
        ("نطاق السعر", f"{cfg['MIN_PRICE']}$ - {cfg['MAX_PRICE']}$"),
        ("أقل حجم تداول اليوم", f"{cfg['MIN_DAY_VOLUME']:,}"),
        ("عدد الأسهم ذات الحجم العالي", len(vol_df)),
        ("منها صاعدة", len(sheets["الصاعدة"])),
        ("منها هابطة", len(sheets["الهابطة"])),
        ("عدد الأسهم المحللة بالكامل", len(full)),
        ("استثمار طويل الأجل", len(sheets["استثمار طويل الأجل"])),
        ("مرشح للبيع على المكشوف", len(sheets["بيع على المكشوف"])),
        ("مراقبة / بيانات ناقصة", len(sheets["مراقبة"])),
        ("تحليل الأخبار", "ذكاء اصطناعي" if ai_client() else "آلي بالكلمات المفتاحية"),
        ("تنبيه", "أداة فحص فقط وليست توصية. تأكد من إمكانية الاقتراض وتكلفته قبل أي بيع على المكشوف."),
    ], columns=["البند", "القيمة"])

    with pd.ExcelWriter(path, engine="openpyxl") as xw:
        summary.to_excel(xw, sheet_name="ملخص", index=False)
        style_sheet(xw.sheets["ملخص"], summary)
        for name, df in sheets.items():
            df.to_excel(xw, sheet_name=name, index=False)
            style_sheet(xw.sheets[name], df)


# ============================================================
# ملفات JSON لصفحة التطبيق (GitHub Pages)
# ============================================================
CAT_KEY = {"استثمار طويل الأجل": "long", "مراقبة": "watch", "مرشح للبيع على المكشوف": "short"}
SENT_KEY = {"إيجابي": "positive", "سلبي": "negative", "محايد": "neutral"}


def clean(v):
    """يجعل القيم صالحة لـ JSON."""
    if isinstance(v, dict):
        return {k: clean(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [clean(x) for x in v]
    if isinstance(v, (np.integer,)):
        return int(v)
    if isinstance(v, (float, np.floating)):
        return None if (math.isnan(v) or math.isinf(v)) else round(float(v), 4)
    if isinstance(v, (dt.datetime, pd.Timestamp)):
        return v.isoformat()
    return v


def stamp():
    now = dt.datetime.now(ET)
    return {"updated": now.isoformat(), "updated_et": now.strftime("%Y-%m-%d %H:%M")}


def quick_rows(vol_df):
    return [{"t": r["السهم"], "name": r["الشركة"], "price": r["السعر"], "chg": r["التغير %"], "vol": r["حجم اليوم"],
             "avg": r["متوسط الحجم 3 شهور"], "rel": r["الحجم النسبي"], "hi": r["أعلى اليوم"], "lo": r["أقل اليوم"],
             "mcap": r["القيمة السوقية"]} for r in vol_df.to_dict("records")]


def full_rows(full_df):
    rows = []
    for r in full_df.to_dict("records"):
        news = [{"title": n["title"], "url": n["url"], "provider": n["provider"],
                 "when": n["when"].astimezone(ET).strftime("%Y-%m-%d %H:%M") if n["when"] else ""} for n in (r.get("_news") if isinstance(r.get("_news"), list) else [])]
        rows.append({
            "t": r["السهم"], "name": r["الشركة"], "sector": r.get("القطاع"), "price": r.get("السعر"), "chg": r.get("التغير %"),
            "vol": r.get("حجم اليوم"), "rel": r.get("الحجم النسبي"),
            "score": r.get("الدرجة المالية /100"), "fscore": r.get("بيوتروسكي /9"),
            "cat": CAT_KEY.get(r.get("التصنيف"), "na"), "notes": r.get("ملاحظات مالية"),
            "m": r.get("_metrics") if isinstance(r.get("_metrics"), dict) else {},
            "news": news, "verdict": SENT_KEY.get(r.get("اتجاه الخبر"), "none"),
            "impactFin": r.get("أثر الخبر على القوائم المالية"), "impactPrice": r.get("أثر الخبر على السعر"),
            "summary": r.get("ملخص التحليل"), "levels": r.get("_levels") if isinstance(r.get("_levels"), dict) else {},
            "pmH": r.get("أعلى ما قبل الافتتاح"), "pmL": r.get("أقل ما قبل الافتتاح"),
            "dayH": r.get("أعلى اليوم"), "dayL": r.get("أقل اليوم"),
            "h52": r.get("أعلى سعر 52 أسبوع"), "l52": r.get("أقل سعر 52 أسبوع"),
        })
    return rows


def write_json(path, payload):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(clean(payload), f, ensure_ascii=False)


# ============================================================
# التشغيل
# ============================================================
def main():
    ap = argparse.ArgumentParser(description="سكرينر الأسهم الأمريكية")
    ap.add_argument("--min-price", type=float, default=CONFIG["MIN_PRICE"])
    ap.add_argument("--max-price", type=float, default=CONFIG["MAX_PRICE"])
    ap.add_argument("--min-volume", type=int, default=CONFIG["MIN_DAY_VOLUME"])
    ap.add_argument("--top", type=int, default=CONFIG["TOP_N_DEEP"], help="عدد الأسهم للتحليل الكامل")
    ap.add_argument("--tickers-file", help="ملف فيه رموز الأسهم (سهم في كل سطر) بدلاً من البحث التلقائي")
    ap.add_argument("--out", default=None, help="اسم ملف Excel الناتج")
    ap.add_argument("--mode", choices=["full", "quick"], default="full",
                    help="quick = الأسهم ذات الحجم العالي فقط (سريع)، full = التحليل الكامل")
    ap.add_argument("--site", default=None, help="مجلد صفحة التطبيق: يكتب فيه ملفات JSON و Excel")
    args = ap.parse_args()

    cfg = dict(CONFIG)
    cfg.update(MIN_PRICE=args.min_price, MAX_PRICE=args.max_price, MIN_DAY_VOLUME=args.min_volume, TOP_N_DEEP=args.top)
    out_path = args.out or (os.path.join(args.site, "screener.xlsx") if args.site
                            else f"screener_{dt.datetime.now(ET).strftime('%Y-%m-%d_%H%M')}.xlsx")
    cfg_pub = {"min": cfg["MIN_PRICE"], "max": cfg["MAX_PRICE"], "longT": cfg["LONG_SCORE"], "shortT": cfg["SHORT_SCORE"]}

    log(f"الخطوة 1: البحث عن الأسهم ذات الحجم العالي بسعر {cfg['MIN_PRICE']}$ - {cfg['MAX_PRICE']}$ ...")
    quotes = fetch_universe_from_file(args.tickers_file) if args.tickers_file else fetch_universe_yahoo(cfg)
    vol_df = build_volume_table(quotes, cfg)
    if vol_df.empty:
        log("لم أجد أسهماً تطابق الشروط. جرّب تقليل --min-volume أو تشغيله أثناء ساعات التداول.")
        return
    log(f"وجدت {len(vol_df)} سهم: {(vol_df['الاتجاه']=='صاعد').sum()} صاعد و {(vol_df['الاتجاه']=='هابط').sum()} هابط")
    if args.site:
        write_json(os.path.join(args.site, "data", "quick.json"), {**stamp(), "cfg": cfg_pub, "rows": quick_rows(vol_df)})
    if args.mode == "quick":
        log("الوضع السريع: تم تحديث قائمة الأسهم ذات الحجم العالي.")
        return

    # الأولوية للأسهم التي حجمها أعلى من المعتاد
    deep = vol_df[vol_df["الحجم النسبي"].fillna(0) >= cfg["MIN_REL_VOLUME"]]
    if len(deep) < cfg["TOP_N_DEEP"]:
        deep = pd.concat([deep, vol_df.drop(deep.index)])
    deep = deep.head(cfg["TOP_N_DEEP"])

    log(f"الخطوات 2-4: تحليل {len(deep)} سهم (القوائم المالية، الأخبار، الدعوم والمقاومات) ...")
    results = []
    with ThreadPoolExecutor(max_workers=cfg["WORKERS"]) as ex:
        futs = {ex.submit(analyze, row.to_dict(), cfg): row["السهم"] for _, row in deep.iterrows()}
        for i, f in enumerate(as_completed(futs), 1):
            sym = futs[f]
            try:
                results.append(f.result())
                log(f"  ({i}/{len(futs)}) {sym} ✓")
            except Exception as e:
                log(f"  ({i}/{len(futs)}) {sym} ✗ {e}")
    if not results:
        log("فشل تحليل كل الأسهم — تحقق من اتصال الإنترنت.")
        return
    full = pd.DataFrame(results).sort_values("الحجم النسبي", ascending=False, na_position="last")

    write_excel(vol_df, full, out_path, cfg)
    if args.site:
        write_json(os.path.join(args.site, "data", "full.json"), {**stamp(), "cfg": cfg_pub, "rows": full_rows(full)})

    print("\n" + "=" * 60)
    for cat in ("استثمار طويل الأجل", "مراقبة", "مرشح للبيع على المكشوف"):
        sub = full[full["التصنيف"] == cat]
        print(f"\n■ {cat} ({len(sub)})")
        for _, r in sub.head(10).iterrows():
            news = f" | خبر {r['اتجاه الخبر']}" if r["يوجد خبر"] == "نعم" else ""
            chg = num(r["التغير %"])
            chg_txt = f"{chg:+.1f}%" if chg is not None else "—"
            print(f"  {r['السهم']:<6} {r['السعر']}$  {chg_txt}  حجم نسبي {r['الحجم النسبي']}  "
                  f"درجة {r['الدرجة المالية /100']}{news}")
    print("\n" + "=" * 60)
    log(f"تم حفظ النتائج في: {os.path.abspath(out_path)}")


if __name__ == "__main__":
    main()
