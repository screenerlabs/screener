#!/usr/bin/env python3
"""ملف ما قبل الافتتاح: المصدر الوحيد لـ scan_preopen.json (الرن الخفيف والفحص الكامل بينادوا نفس الدالة).

السبب: الفحص الكامل كان بيكتب الملف ده من regularMarketPrice بتاع Yahoo، وده قبل الفتح = إغلاق أمس
بنسبة أمس. يوم 22 ديسمبر 1191 سهم من 1191 في الملف كانوا نسخة من لوحة 21 ديسمبر، ومكتوب عليهم 09:04 ET.

القواعد:
  - السعر من شموع 5 دقايق بتاعة النهارده بس، من 04:00 لـ 09:29 نيويورك. مفيش رجوع لآخر يوم موجود.
  - النسبة = السعر ده ÷ إغلاق الجلسة اللي فاتت بتاريخها. مفيش إغلاق مؤكد = النسبة null.
  - السهم اللي ما اتداولش قبل الفتح: سعره ونسبته null ومعاه lastClose بتاريخه.
  - مفيش خطة ولا مستويات ولا اختيارات: دي محسوبة على إغلاق أمس ومكانها scan.json.
  - لو أقل من MIN_FRESH سهم ليهم سعر النهارده، مفيش ملف بيتكتب.

  python preopen_light.py --site site [--limit 0]
"""
import argparse
import datetime as dt
import json
import os
import sys

import bh_session as S
import econ_calendar

ET = S.TZ["US"]
CHUNK = 80
MIN_FRESH = 20
DROP = ("plan", "planWhy", "maPlan", "maWhy", "levels")     # محسوبين على إغلاق الجلسة اللي فاتت


def _frame(df, t):
    import pandas as pd
    if df is None or df.empty:
        return None
    if isinstance(df.columns, pd.MultiIndex):
        return df[t] if t in df.columns.get_level_values(0) else None
    return df


def _et(sub):
    idx = sub.index
    return sub.set_axis(idx.tz_convert(ET) if idx.tz is not None else idx.tz_localize("UTC").tz_convert(ET))


def premarket_quote(sub, today):
    """آخر سعر ما قبل الفتح النهارده من شموع 5 دقايق، أو None."""
    if sub is None or sub.empty:
        return None
    sub = _et(sub)
    pm = sub[sub.index.date == today].between_time("04:00", "09:29")
    close = pm["Close"].dropna()
    if close.empty:
        return None
    return {"price": float(close.iloc[-1]), "at": S.iso(close.index[-1].to_pydatetime()),
            "pmHigh": float(pm["High"].max()), "pmLow": float(pm["Low"].min())}


def daily_close(sub, day):
    """إغلاق يوم بعينه من الشموع اليومية، أو None لو اليوم ده مش موجود."""
    if sub is None or sub.empty:
        return None
    c = sub["Close"].dropna()
    for ts, v in c.items():
        if ts.date() == day:
            return float(v)
    return None


def fetch(tickers, now, download=None, log=print):
    """{ticker: {price, at, pmHigh, pmLow, prevClose}} لكل سهم اتداول قبل الفتح النهارده."""
    if download is None:
        import yfinance as yf
        download = yf.download
    today, prev = now.astimezone(ET).date(), S.prev_session("US", now.astimezone(ET).date())
    kw = dict(progress=False, group_by="ticker", auto_adjust=False, threads=True)
    got = {}
    for i in range(0, len(tickers), CHUNK):
        part = tickers[i:i + CHUNK]
        try:
            m5 = download(part, interval="5m", prepost=True, **S.yf_span(now), **kw)
        except Exception as e:
            log("  تحذير: شريحة %d (5 دقايق) فشلت: %s" % (i // CHUNK + 1, e))
            continue
        fresh = {}
        for t in part:
            try:
                q = premarket_quote(_frame(m5, t), today)
            except Exception as e:
                log("  تحذير: %s شموعه مش مقروءة: %s" % (t, e))
                continue
            if q:
                fresh[t] = q
        if fresh:
            try:
                d1 = download(list(fresh), period="7d", interval="1d", **kw)
                for t, q in fresh.items():
                    q["prevClose"] = daily_close(_frame(d1, t), prev)
            except Exception as e:
                log("  تحذير: شريحة %d (إغلاق أمس) فشلت: %s" % (i // CHUNK + 1, e))
        got.update(fresh)
        log("  شريحة %d: %d سهم بسعر ما قبل فتح النهارده" % (i // CHUNK + 1, len(got)))
    return got


def build(board, quotes, now):
    """بايلود ما قبل الفتح من اللوحة + الأسعار، أو (None, السبب)."""
    today = now.astimezone(ET).date()
    c_date, _ = S.current("US", now)
    if not S.is_session("US", today):
        return None, "النهارده مش يوم تداول"
    prev = S.prev_session("US", today).isoformat()
    board_date = S.session_of(board, "US")
    if (board or {}).get("session") == "premarket":      # لوحة الفحص الكامل قبل الفتح: أسعارها إغلاق الجلسة اللي فاتت
        board_date = board_date or c_date.isoformat()
    rows, times, tod = [], [], today.isoformat()
    for s in (board or {}).get("stocks") or []:
        r = {k: v for k, v in s.items() if k not in DROP}
        q = quotes.get(s.get("ticker"))
        row_date = s.get("priceDate") or board_date
        r["lastClose"], r["lastCloseDate"] = s.get("price"), row_date
        r["volume"] = r["relVolume"] = None              # حجم الجلسة اللي فاتت مش حجم ما قبل الفتح
        r["dayHigh"] = r["dayLow"] = None                # مدى الجلسة اللي فاتت مش مدى النهارده
        r["session"] = "premarket"
        if not q:
            r.update(price=None, changePct=None, pmHigh=None, pmLow=None, priceAt=None, priceDate=None, chgDate=None,
                     pxSession=prev, chgRef=S.ref_session("US", prev))
        else:
            pc = q.get("prevClose") or (s.get("price") if row_date == prev else None)
            chg = round((q["price"] / pc - 1) * 100, 4) if pc else None
            r.update(price=round(q["price"], 4), changePct=chg, prevClose=round(pc, 4) if pc else None,
                     prevCloseDate=prev if pc else None, pmHigh=round(q["pmHigh"], 4), pmLow=round(q["pmLow"], 4),
                     priceAt=q["at"], priceDate=tod, chgDate=tod if chg is not None else None,
                     pxSession=tod, chgRef=prev)
            times.append(q["at"])
        rows.append(r)
    if len(times) < MIN_FRESH:
        return None, "%d سهم بس ليهم سعر ما قبل فتح النهارده (الحد %d)" % (len(times), MIN_FRESH)
    last = max(times)
    at = dt.datetime.fromisoformat(last.replace("Z", "+00:00")).astimezone(ET)
    out = {k: v for k, v in board.items() if k not in ("picks", "top5", "stocks", "dataSession", "lastGood")}
    out.update(generated_at=S.iso(now), session="premarket", picks=[], top5=[], stocks=rows,
               asOf=at.strftime("%Y-%m-%d %H:%M") + " ET — ما قبل الافتتاح", preopenUpdated=len(times),
               dataSession=S.block("US", today, "premarket", last, now))
    why = S.preopen_problem(out, board)
    return (None, "الملف مرفوض: %s" % why) if why else (out, "")


def write(site, board, now=None, download=None, limit=0, log=print):
    """بيرجّع True لو scan_preopen.json اتكتب. الفشل ما بيلمسش الملف الموجود."""
    now = now or dt.datetime.now(S.UTC)
    tick = [s["ticker"] for s in (board or {}).get("stocks") or [] if s.get("ticker")]
    out, why = build(board, fetch(tick[:limit] if limit else tick, now, download, log), now)
    if not out:
        log("::warning::مفيش ملف ما قبل افتتاح: %s" % why)
        return False
    p = os.path.join(site, "data", "api", "scan_preopen.json")
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p + ".tmp", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, allow_nan=False)
    os.replace(p + ".tmp", p)
    log("scan_preopen.json: %d من %d سهم بسعر ما قبل فتح النهارده، آخر سعر %s" % (out["preopenUpdated"], len(out["stocks"]), out["dataSession"]["priceTime"]))
    return True


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--site", default=os.environ.get("SITE_DIR", "site"))
    ap.add_argument("--limit", type=int, default=0, help="0 = كل اللوحة")
    a = ap.parse_args(argv)
    try:
        board = json.load(open(os.path.join(a.site, "data", "api", "scan.json"), encoding="utf-8"))
    except (OSError, ValueError) as e:
        print("::error::مفيش scan.json صالح يتوارث: %s" % e)
        return 1
    board["econ"] = econ_calendar.from_site(a.site)      # بيانات 8:30 نيويورك بتنزل قبل الفتح
    return 0 if write(a.site, board, limit=a.limit) else 1


if __name__ == "__main__":
    sys.exit(main())
