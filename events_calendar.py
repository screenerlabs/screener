#!/usr/bin/env python3
"""تقويم الأحداث — لكل سهم وللسوق. تقويم وقياس تاريخي، مش توقع نتيجة.

لكل سهم في اللوحة: تاريخ الأرباح الجاي، ومتوسط الحركة المطلقة حواليه من بياناتنا
(مع عدد الحالات). وللسوق: اجتماعات الفيدرالي، وتقارير BEA، وCPI والبطالة لو المصدر
رد. اللي مش متاح بيتسجل مش متاح — مفيش تاريخ بيتألف.
"""
import json
import os
import re
import datetime as dt
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from zoneinfo import ZoneInfo

import pandas as pd
import yfinance as yf

import bh_session

ET = ZoneInfo("America/New_York")
HERE = os.path.dirname(os.path.abspath(__file__))
SITE = os.path.join(HERE, "site")
OUT = os.path.join(HERE, "data", "events.json")
PUB = os.path.join(SITE, "data", "api", "events.json")
BOARD = "https://screenerlabs.github.io/screener/data/api/scan.json"
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36"}
MONTHS = {m: i for i, m in enumerate(
    ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"], 1)}


def log(m):
    print(m, flush=True)


def get(url, timeout=25):
    try:
        req = urllib.request.Request(url, headers=UA)
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read().decode("utf-8", "replace")
    except Exception as e:
        log(f"  fetch failed {url}: {e}")
        return None


def text_of(html):
    t = re.sub(r"<script.*?</script>", " ", html or "", flags=re.S)
    t = re.sub(r"<style.*?</style>", " ", t, flags=re.S)
    t = re.sub(r"<[^>]+>", " ", t)
    return re.sub(r"\s+", " ", t)


def read_json(p, d=None):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return d


def write_json(p, d):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    d = {**d, "generated_at": bh_session.iso(dt.datetime.now(dt.timezone.utc)), "dataSession": bh_session.block("US", *bh_session.current("US"))}
    with open(p, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)


def board_picks():
    """الاختيارات المنشورة — هي اللي بيتحسب لها نافذة 20 جلسة."""
    d = read_json(os.path.join(HERE, "data", "scan_cache.json"), None)
    if not d:
        try:
            with urllib.request.urlopen(urllib.request.Request(BOARD, headers=UA), timeout=30) as r:
                d = json.loads(r.read().decode("utf-8", "replace"))
            log("  board fetched from the published file")
        except Exception as e:
            log(f"  board unavailable: {e}")
            return [], None
    picks = d.get("picks") or []
    return [p.get("t") for p in picks if p.get("t")], d.get("asOf")


def session_after(dates, day):
    """أول جلسة في البيانات عند أو بعد التاريخ."""
    for i, ts in enumerate(dates):
        if ts.date() >= day:
            return i
    return None


def move_stats(tk, past_dates):
    """متوسط الحركة المطلقة في جلسة الإعلان، من بياناتنا."""
    try:
        h = yf.Ticker(tk).history(period="2y", interval="1d", auto_adjust=False)
    except Exception:
        return None
    if h is None or len(h) < 30:
        return None
    try:
        idx = h.index.tz_convert(ET) if h.index.tz is not None else h.index
    except Exception:
        idx = h.index
    closes = [float(x) for x in h["Close"].tolist()]
    moves = []
    for d in past_dates:
        i = session_after(list(idx), d)
        if i is None or i < 1 or i >= len(closes):
            continue
        prev, cur = closes[i - 1], closes[i]
        if prev:
            moves.append(abs(cur / prev - 1) * 100)
    if len(moves) < 3:
        return {"n": len(moves), "avgAbsPct": None, "medianAbsPct": None,
                "note": "too few past reports in our price data"}
    s = sorted(moves)
    med = s[len(s) // 2] if len(s) % 2 else (s[len(s) // 2 - 1] + s[len(s) // 2]) / 2
    return {"n": len(moves), "avgAbsPct": round(sum(moves) / len(moves), 2), "medianAbsPct": round(med, 2)}


def one_stock(tk):
    rec = {"earningsNext": None, "earningsSource": None, "earningsNote": None, "move": None}
    try:
        cal = yf.Ticker(tk).calendar or {}
    except Exception as e:
        rec["earningsNote"] = f"calendar failed: {str(e)[:80]}"
        return tk, rec
    dates = cal.get("Earnings Date") or []
    if dates:
        rec["earningsNext"] = str(dates[0])[:10]
        rec["earningsSource"] = "Yahoo earnings calendar"
    else:
        rec["earningsNote"] = "no scheduled date published"
    past = []
    try:
        ed = yf.Ticker(tk).get_earnings_dates(limit=12)
        if ed is not None and len(ed):
            today = dt.date.today()
            for ts in ed.index:
                d = ts.date() if hasattr(ts, "date") else None
                if d and d < today:
                    past.append(d)
    except Exception:
        pass
    if past:
        rec["move"] = move_stats(tk, past[:8])
    return tk, rec


def market_calendar():
    out, notes = [], {}
    # الفيدرالي
    html = get("https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm")
    if html:
        t = text_of(html)
        year = None
        found = 0
        for chunk in re.finditer(r"(20\d\d) FOMC Meetings|([A-Z][a-z]+)\s+(\d{1,2})\s*[-–]\s*(\d{1,2})", t):
            if chunk.group(1):
                year = int(chunk.group(1))
                continue
            mon, d1, d2 = chunk.group(2), int(chunk.group(3)), int(chunk.group(4))
            if year and mon in MONTHS:
                try:
                    day = dt.date(year, MONTHS[mon], d2)
                except ValueError:
                    continue
                if day >= dt.date.today():
                    out.append({"date": day.isoformat(), "event": "FOMC decision", "kind": "fed", "source": "federalreserve.gov"})
                    found += 1
        notes["fed"] = f"{found} upcoming FOMC dates parsed"
    else:
        notes["fed"] = "federalreserve.gov unreachable"
    # BEA
    html = get("https://www.bea.gov/news/schedule")
    if html:
        t = text_of(html)
        found = 0
        for m in re.finditer(r"([A-Z][a-z]+)\s+(\d{1,2})\s+(\d{1,2}:\d{2}\s*[AP]M)\s+N\s*ews\s+(.{3,110}?)(?=\s+[A-Z][a-z]+\s+\d{1,2}\s+\d{1,2}:\d{2}\s*[AP]M|\s+Quick Links|$)", t):
            mon, dd, tm, name = m.group(1), int(m.group(2)), m.group(3), m.group(4).strip()
            if mon not in MONTHS:
                continue
            year = dt.date.today().year
            if MONTHS[mon] < dt.date.today().month - 6:
                year += 1
            try:
                day = dt.date(year, MONTHS[mon], dd)
            except ValueError:
                continue
            if day >= dt.date.today():
                out.append({"date": day.isoformat(), "event": name[:80], "kind": "bea", "source": "bea.gov"})
                found += 1
        notes["bea"] = f"{found} upcoming BEA releases parsed"
    else:
        notes["bea"] = "bea.gov unreachable"
    # CPI والبطالة: BLS بيحجب السيرفرات، بنحاول FRED
    html = get("https://fred.stlouisfed.org/releases/calendar", timeout=20)
    got = 0
    if html:
        t = text_of(html)
        for label, kind in (("Consumer Price Index", "cpi"), ("Employment Situation", "jobs")):
            i = t.find(label)
            if i < 0:
                continue
            seg = t[max(0, i - 160):i + 40]
            m = re.search(r"(January|February|March|April|May|June|July|August|September|October|November|December)\s+(\d{1,2})", seg)
            if not m:
                continue
            year = dt.date.today().year
            if MONTHS[m.group(1)] < dt.date.today().month - 6:
                year += 1
            try:
                day = dt.date(year, MONTHS[m.group(1)], int(m.group(2)))
            except ValueError:
                continue
            if day >= dt.date.today():
                out.append({"date": day.isoformat(), "event": label, "kind": kind, "source": "fred.stlouisfed.org"})
                got += 1
        notes["bls"] = f"{got} CPI/jobs dates via FRED" if got else "FRED calendar had no CPI/jobs date in this window"
    else:
        notes["bls"] = "FRED unreachable and BLS blocks server access — CPI and jobs dates unavailable"
    # الفيدرالي: قرار واحد لكل اجتماع — آخر يوم في الاجتماع
    fed = {}
    for e in out:
        if e["kind"] == "fed":
            fed[e["date"][:7]] = e          # آخر يوم في الشهر بيكسب
    out = [e for e in out if e["kind"] != "fed"] + list(fed.values())
    out.sort(key=lambda x: (x["date"], x["event"]))
    return out, notes


def main():
    picks, asof = board_picks()
    log(f"  picks: {len(picks)} (board as of {asof})")
    stocks = {}
    if picks:
        with ThreadPoolExecutor(max_workers=4) as ex:
            for tk, rec in ex.map(one_stock, picks[:90]):
                stocks[tk] = rec
    have = sum(1 for r in stocks.values() if r.get("earningsNext"))
    withMove = sum(1 for r in stocks.values() if (r.get("move") or {}).get("avgAbsPct") is not None)
    log(f"  earnings dates: {have} of {len(stocks)} | move stats: {withMove}")
    market, notes = market_calendar()
    log(f"  market events: {len(market)} — {notes}")
    payload = {
        "updated": dt.datetime.now(ET).isoformat(),
        "boardAsOf": asof,
        "note": ("calendar and measurement only: a scheduled event and how much this name moved around that kind of event "
                 "in the past. Not a forecast of the outcome."),
        "method": ("the move is the absolute change of the first session on or after each past report date, from daily closes; "
                   "the sample is the number of past reports inside our two years of price data"),
        "stocks": stocks,
        "market": market,
        "sources": notes,
        "caveats": {
            "fed": "the Fed marks each meeting date tentative until confirmed at the meeting before it",
            "bls": "CPI and jobs dates are only present when the secondary source answered; when absent the page says unavailable",
            "egx": "no free source for Egyptian earnings or AGM dates, so EGX carries no event dates",
            "agm": "US annual-meeting dates live inside the DEF 14A proxy as prose and are not parsed, so none are shown",
        },
    }
    write_json(OUT, payload)
    log(f"  wrote {OUT}")
    if os.path.isdir(SITE):
        write_json(PUB, payload)
        log(f"  copied to {PUB}")


if __name__ == "__main__":
    main()
