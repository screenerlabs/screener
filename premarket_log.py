#!/usr/bin/env python3
"""سجل مرشحي ما قبل الافتتاح — ملف مستقل عن الدفاتر الورقية.

بيسجّل كل سهم في نطاق قاعدة اليوم (1–20 دولار) عمل فجوة 10% أو أكتر قبل الافتتاح،
وبعد الجلسة بيكمّل: الافتتاح، إقفال أول 5 دقايق، أعلى وأقل سعر، الإقفال، وهل اتأكد
بالقاعدة (فجوة 10% + حجم 5 أضعاف) ولا لأ. وبعدين بيحسب نتيجة دخولين بنفس الستوب
والهدف والتكاليف: الدخول قبل الافتتاح، والدخول بعد تأكيد أول 5 دقايق.

مفيش قاعدة اتغيرت هنا — ده سجل قياس بس.
"""
import argparse
import datetime as dt
import json
import os
import sys
import time

import pandas as pd
import yfinance as yf
import bh_session
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
HERE = os.path.dirname(os.path.abspath(__file__))
SITE = os.path.join(HERE, "site")
# السجل بيتحفظ في المستودع (مجلد site/ مبني في الوركفلو ومش بيتحفظ)، وبيتنسخ للصفحة وقت البناء
LOG_PATH = os.path.join(HERE, "data", "premarket_log.json")
PUBLISH_COPY = os.path.join(SITE, "data", "api", "premarket_log.json")

# نفس أرقام قاعدة اليوم في bh-day.js — السجل بيقيس بيها، ما بيغيّرهاش
RULE = {
    "minPrice": 1.0, "maxPrice": 20.0,
    "gapMin": 0.10,            # فجوة 10% قبل الافتتاح
    "rvolMin": 5.0, "rvolBars": 3,   # حجم أول 3 شموع 5 دقايق ≥ 5 أضعاف المتوسط
    "nearHod": 0.03,
    "stopPct": 0.05,   # 25 دولار على 500 دولار
    "tradeSize": 500.0,        # 500 دولار للصفقة زي وضع Advanced
}
COSTS = {
    "commission_per_share": 0.0035, "commission_min": 0.35,
    "spread_pct_each_side": {"under_5_usd": 0.30, "from_5_usd": 0.15},
    "broker": "IBKR Tiered",
}
BASIS = ("pre-market candidates: US names in the day rule's 1-20 dollar band that traded pre-market with a gap of 10%+. "
         "The free source publishes no extended-hours volume, so the gap is the only pre-market condition; that limit is "
         "recorded on every row. Two hypothetical entries per candidate, the same stop (5% of 500) and the same target rule "
         "as the card (the first resistance above the entry, 5-minute then daily; no resistance means no trade), and the same cost "
         "model: (A) buy at the last pre-market price, (B) buy at the close of the first 5-minute bar after the open. "
         "Exit at the stop, the target or the close of the same session, whichever comes first; if a bar touches both, "
         "the stop counts. This log changes no rule and feeds no paper book.")


def log(msg):
    print(msg, flush=True)


def r2(x, d=2):
    try:
        return round(float(x), d)
    except Exception:
        return None


def num(x):
    try:
        v = float(x)
        return v if v == v else None
    except Exception:
        return None


def read_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def write_json(path, payload):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    payload = {**payload, "generated_at": bh_session.iso(dt.datetime.now(dt.timezone.utc)), "dataSession": bh_session.block("US", *bh_session.current("US"))}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)


def yf_retry(fn, tries=3, wait=20, what=""):
    last = None
    for k in range(tries):
        try:
            out = fn()
            if out is not None:
                return out
        except Exception as e:
            last = e
            msg = str(e)
            time.sleep(wait * (k + 1) if ("429" in msg or "Too Many" in msg or "Rate" in msg) else 3)
        else:
            time.sleep(wait * (k + 1))
    if what:
        log(f"  {what}: failed after {tries} tries — {last}")
    return None


def chunks(seq, n):
    for i in range(0, len(seq), n):
        yield seq[i:i + n]


def download(tickers, **kw):
    """طلب واحد لعدة أسهم، ويرجّع {ticker: DataFrame}."""
    out = {}
    for group in chunks(list(tickers), 80):
        d = yf_retry(lambda: yf.download(group, progress=False, group_by="ticker",
                                         auto_adjust=False, threads=True, **kw),
                     what=f"download {kw.get('interval')} {len(group)} tickers")
        if d is None or len(d) == 0:
            continue
        if isinstance(d.columns, pd.MultiIndex):
            lvl0 = set(d.columns.get_level_values(0))
            for tk in group:
                if tk in lvl0:
                    x = d[tk].dropna(how="all")
                    if len(x):
                        out[tk] = x
        elif len(group) == 1:
            out[group[0]] = d
    return out


def pool_from_board():
    """الكون المنشور في نطاق 1–20 دولار، زائد قوايم ياهو المتحركة.
    القاعدة بتشتغل على أي سهم 1–20، والكون المنشور بيشترط 5 مليون$ في اليوم، فبنوسّع
    البركة بقوايم يوم الجمعة اللي فاتت عشان المرشحين اللي برّه الكون ما يضيعوش."""
    scan = read_json(os.path.join(SITE, "data", "api", "scan.json"), None) or read_json(os.path.join(HERE, "data", "scan_cache.json"), None)
    if not scan:
        # الوركفلو مابيبنيش site/ من الأرتيفاكت، فبنجيب اللوحة المنشورة نفسها
        import urllib.request
        url = "https://screenerlabs.github.io/screener/data/api/scan.json"
        try:
            with urllib.request.urlopen(url, timeout=30) as r:
                scan = json.loads(r.read().decode("utf-8", "replace"))
            log(f"  published board fetched from {url}")
        except Exception as e:
            log(f"  could not fetch the published board: {e}")
            scan = {}
    scan = scan or {}
    out, seen = [], set()
    for row in (scan.get("stocks") or []):
        p = num(row.get("price"))
        t = str(row.get("ticker") or "").upper()
        if p is None or not (RULE["minPrice"] <= p <= RULE["maxPrice"]) or not t:
            continue
        seen.add(t)
        out.append({"t": t, "name": row.get("name") or "", "lastClose": p})
    for screen in ("day_gainers", "most_actives", "small_cap_gainers"):
        try:
            res = yf.screen(screen, count=250)
            quotes = (res or {}).get("quotes") or []
        except Exception as e:
            log(f"  screener {screen}: {e}")
            continue
        for q in quotes:
            t = str(q.get("symbol") or "").upper()
            p = num(q.get("regularMarketPrice"))
            if not t or t in seen or p is None:
                continue
            if not (RULE["minPrice"] * 0.5 <= p <= RULE["maxPrice"] * 2):
                continue
            seen.add(t)
            out.append({"t": t, "name": q.get("shortName") or q.get("longName") or "", "lastClose": p})
    return out


def et_index(df):
    if df is None or len(df) == 0:
        return None
    idx = df.index
    try:
        idx = idx.tz_convert(ET) if idx.tz is not None else idx.tz_localize("UTC").tz_convert(ET)
    except Exception:
        return None
    return df.set_axis(idx)


def capture(day, pool, prev_close, intraday):
    """مرشحي ما قبل الافتتاح: آخر سعر قبل الافتتاح والفجوة."""
    rows, gaps = [], []
    for item in pool:
        t = item["t"]
        df = et_index(intraday.get(t))
        if df is None:
            continue
        d = df[df.index.date == day]
        if d.empty:
            continue
        pm = d.between_time("04:00", "09:29")
        if pm.empty:
            continue
        # ياهو بيرجّع حجم صفر في التداول الممتد، فالحجم قبل الافتتاح مش متاح — بنسجّله صفر
        price = num(pm["Close"].iloc[-1])
        pc = num(prev_close.get(t)) or item.get("lastClose")
        if not price or not pc:
            continue
        gap = price / pc - 1.0
        if not (RULE["minPrice"] <= price <= RULE["maxPrice"]):
            continue
        gaps.append(gap)
        if gap < RULE["gapMin"]:
            continue
        rows.append({
            "t": t, "name": item.get("name") or "",
            "prevClose": r2(pc), "prePrice": r2(price), "gapPct": r2(gap * 100),
            "preVolume": int(pm["Volume"].fillna(0).sum()) or None,
            "preVolumeNote": "extended-hours volume is not published by the free source" if not int(pm["Volume"].fillna(0).sum()) else None,
            "preFirst": str(pm.index[0].strftime("%H:%M")), "preLast": str(pm.index[-1].strftime("%H:%M")),
        })
    rows.sort(key=lambda r: -(r.get("gapPct") or 0))
    if gaps:
        log(f"  widest pre-market gaps in the pool: " +
            ", ".join(f"{g*100:.1f}%" for g in sorted(gaps, reverse=True)[:5]))
    return rows


def pivots_res(bars, entry):
    """أول مقاومة فوق الدخول من قمم محورية (شمعة أعلى من اللي قبلها واللي بعدها)."""
    hi = []
    for i in range(1, len(bars) - 1):
        h = num(bars[i]["High"])
        if h is None:
            continue
        if h >= (num(bars[i - 1]["High"]) or h) and h >= (num(bars[i + 1]["High"]) or h) and h > entry * 1.001:
            hi.append(h)
    return min(hi) if hi else None


def first_resistance(entry, sess_bars, daily_df):
    """نفس قاعدة الكارت: أول مقاومة فوق الدخول، 5 دقايق الأول وبعدين اليومي. مفيش مقاومة = مفيش هدف."""
    r = pivots_res([b for _, b in sess_bars], entry)
    if r:
        return {"res": r2(r, 4), "frame": "5m"}
    if daily_df is not None and len(daily_df) >= 3:
        rows = [{"High": h} for h in daily_df["High"].tolist()]
        r = pivots_res(rows, entry)
        if r:
            return {"res": r2(r, 4), "frame": "1d"}
    return None


def trade(entry, bars, label, target=None):
    """دخول عند entry والخروج على الستوب أو الهدف أو إقفال الجلسة."""
    entry = num(entry)
    if not entry or not bars:
        return None
    stop = entry * (1 - RULE["stopPct"])   # 25 دولار على 500 = 5%
    if target is None:
        return {"entry": r2(entry, 4), "skipped": "no resistance above the entry, so no plan"}
    shares = RULE["tradeSize"] / entry
    exit_px, why, when = None, None, None
    for ts, b in bars:
        lo, hi = num(b["Low"]), num(b["High"])
        if lo is None or hi is None:
            continue
        if lo <= stop:
            exit_px, why, when = stop, "stop", str(ts)
            break
        if hi >= target:
            exit_px, why, when = target, "target", str(ts)
            break
    if exit_px is None:
        exit_px = num(bars[-1][1]["Close"])
        why, when = "close", str(bars[-1][0])
        if exit_px is None:
            return None
    spread_pct = COSTS["spread_pct_each_side"]["under_5_usd"] if entry < 5 else COSTS["spread_pct_each_side"]["from_5_usd"]
    gross = (exit_px - entry) * shares
    commission = 2 * max(shares * COSTS["commission_per_share"], COSTS["commission_min"])
    slip = (entry + exit_px) * shares * spread_pct / 100.0
    return {"entry": r2(entry, 4), "exit": r2(exit_px, 4), "why": why, "at": when,
            "shares": r2(shares, 2), "gross": r2(gross), "cost": r2(commission + slip), "net": r2(gross - commission - slip)}


def settle(day, rows, daily, intraday, avg5m):
    out = []
    for row in rows:
        t = row["t"]
        df = et_index(intraday.get(t))
        rec = dict(row)
        if df is None:
            rec["settled"] = False
            rec["reason"] = "no intraday bars for the session"
            out.append(rec)
            continue
        d = df[df.index.date == day]
        sess = d.between_time("09:30", "15:59")
        if sess.empty:
            rec["settled"] = False
            rec["reason"] = "no session bars for this date (halted or no trades)"
            out.append(rec)
            continue
        bars = [(ts, b) for ts, b in sess.iterrows()]
        first = bars[0][1]
        open_px = num(first["Open"])
        first_close = num(first["Close"])
        rec.update({
            "open": r2(open_px, 4),
            "openGapPct": r2((open_px / row["prevClose"] - 1) * 100) if open_px and row.get("prevClose") else None,
            "first5Close": r2(first_close, 4),
            "dayHigh": r2(num(sess["High"].max()), 4),
            "dayLow": r2(num(sess["Low"].min()), 4),
            "close": r2(num(sess["Close"].iloc[-1]), 4),
        })
        # تأكيد القاعدة: حجم أول 3 شموع ≥ 5 أضعاف متوسط شمعة 5 دقايق
        head = bars[:RULE["rvolBars"]]
        vol = sum(num(b["Volume"]) or 0 for _, b in head)
        base = num(avg5m.get(t))
        rvol = (vol / (base * len(head))) if base else None
        rec["rvol5m"] = r2(rvol, 2) if rvol is not None else None
        rec["confirmed"] = bool(
            rec.get("openGapPct") is not None and rec["openGapPct"] >= RULE["gapMin"] * 100
            and rvol is not None and rvol >= RULE["rvolMin"]
        )
        # الدخول (أ): سعر ما قبل الافتتاح، الشموع من الافتتاح
        dly = et_index(daily.get(t))
        tp = first_resistance(num(row["prePrice"]) or 0, bars, dly)
        rec["target"] = tp
        rec["entryPreOpen"] = trade(row["prePrice"], bars, "pre", tp["res"] if tp else None)
        tb = first_resistance(num(first_close) or 0, bars[1:], dly)
        rec["targetAfterConfirm"] = tb
        rec["entryAfterConfirm"] = trade(first_close, bars[1:], "confirm", tb["res"] if tb else None)
        rec["settled"] = True
        out.append(rec)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["capture", "settle", "both"], default="both")
    ap.add_argument("--date", default="", help="جلسة بصيغة YYYY-MM-DD (افتراضي: آخر جلسة)")
    ap.add_argument("--limit", type=int, default=0, help="للتجربة: أول N سهم بس")
    ap.add_argument("--dry", action="store_true", help="اطبع النتيجة من غير ما تكتب الملف")
    args = ap.parse_args()

    now = dt.datetime.now(ET)
    if args.date:
        day = dt.date.fromisoformat(args.date)
    else:
        d = now.date()
        while d.weekday() > 4:
            d -= dt.timedelta(days=1)
        day = d
    log(f"premarket log — session {day} — mode {args.mode}")

    pool = pool_from_board()
    if args.limit:
        pool = pool[:args.limit]
    log(f"  pool: {len(pool)} names in the {RULE['minPrice']:.0f}-{RULE['maxPrice']:.0f} band of the published universe")
    if not pool:
        log("  no pool — published board missing or empty")
        return 0

    tickers = [p["t"] for p in pool]
    intraday = download(tickers, interval="5m", prepost=True, **bh_session.yf_span(days=5))
    log(f"  5-minute bars: {len(intraday)} of {len(tickers)} tickers")

    # الإقفال السابق: آخر إقفال يومي قبل الجلسة
    daily = download(tickers, period="1mo", interval="1d")
    prev_close, avg5m = {}, {}
    for t in tickers:
        df = et_index(daily.get(t))
        if df is None:
            continue
        before = df[[ts.date() < day for ts in df.index]]
        if len(before):
            prev_close[t] = num(before["Close"].iloc[-1])
            v20 = before["Volume"].tail(20)
            avg_daily = num(v20.mean())
            if avg_daily:
                avg5m[t] = avg_daily / 78.0   # 78 شمعة 5 دقايق في الجلسة
    log(f"  previous close: {len(prev_close)} | 20-day average volume: {len(avg5m)}")

    logd = read_json(LOG_PATH, None) or {"v": 1, "basis": BASIS, "rule": RULE, "costs": COSTS, "days": []}
    days = logd.get("days") or []
    slot = next((x for x in days if x.get("date") == str(day)), None)

    if args.mode in ("capture", "both"):
        rows = capture(day, pool, prev_close, intraday)
        log(f"  pre-market candidates (gap >= {RULE['gapMin']*100:.0f}%): {len(rows)}")
        if slot is None:
            slot = {"date": str(day), "candidates": [], "settled": False}
            days.append(slot)
        slot["captured_at"] = now.isoformat()
        slot["pool"] = len(pool)
        slot["candidates"] = rows
        for r in rows[:8]:
            log(f"    {r['t']:<6} prev {r['prevClose']} -> pre {r['prePrice']}  gap {r['gapPct']}%")

    if args.mode in ("settle", "both"):
        base_rows = (slot or {}).get("candidates") or []
        if base_rows:
            settled = settle(day, base_rows, daily, intraday, avg5m)
            slot["settled"] = True
            slot["settled_at"] = now.isoformat()
            slot["candidates"] = settled
            ok = [r for r in settled if r.get("settled")]
            log(f"  settled {len(ok)} of {len(settled)} candidates")
            for r in ok[:8]:
                a = r.get("entryPreOpen") or {}
                b = r.get("entryAfterConfirm") or {}
                log(f"    {r['t']:<6} confirmed={r.get('confirmed')} pre-net {a.get('net')} confirm-net {b.get('net')}")
        else:
            log("  nothing to settle for this session")

    logd["days"] = days[-400:]
    logd["updated"] = now.isoformat()
    if args.dry:
        print(json.dumps(slot, ensure_ascii=False, indent=1)[:4000])
    else:
        write_json(LOG_PATH, logd)
        log(f"  wrote {LOG_PATH}")
        if os.path.isdir(SITE):
            write_json(PUBLISH_COPY, logd)
            log(f"  copied to {PUBLISH_COPY}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
