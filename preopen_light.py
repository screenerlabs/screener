#!/usr/bin/env python3
"""رن خفيف لما قبل الافتتاح: بيحدّث أسعار ما قبل الفتح ويكتب scan_preopen.json بس.

مش فحص كامل ومش بيلمس أي رقم في اللوحة: بياخد البايلود المنشور زي ما هو، بيجيب أسعار ما قبل الفتح
من Yahoo (شموع 5 دقايق مع pre/post لنفس جلسة النهارده)، بيحدّث price / changePct / pmHigh / pmLow
للأسهم اللي عندها سعر فعلاً، وبيكتب data/api/scan_preopen.json بختم جديد وجلسة premarket.
مفيش صف جديد، مفيش تقدير جديد، مفيش خطة جديدة — الأرقام كلها من نفس البايلود.

  python preopen_light.py --site site [--limit 0]
"""
import argparse
import datetime as dt
import json
import os
import sys
from zoneinfo import ZoneInfo

import pandas as pd
import yfinance as yf

ET = ZoneInfo("America/New_York")
CHUNK = 80


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--site", default=os.environ.get("SITE_DIR", "site"))
    ap.add_argument("--limit", type=int, default=0, help="0 = كل اللوحة")
    a = ap.parse_args(argv)
    src = os.path.join(a.site, "data", "api", "scan.json")
    if not os.path.exists(src):
        print("::error::مفيش scan.json منشور يتوارث — الرن الخفيف محتاج اللوحة السابقة")
        return 1
    with open(src, encoding="utf-8") as f:
        scan = json.load(f)
    stocks = scan.get("stocks") or []
    if not stocks:
        print("::error::اللوحة المنشورة فاضية — مش هكتب ملف ما قبل فتح")
        return 1
    now = dt.datetime.now(ET)
    tick = [s.get("ticker") for s in stocks if s.get("ticker")]
    if a.limit:
        tick = tick[: a.limit]
    got = {}
    for i in range(0, len(tick), CHUNK):
        chunk = tick[i : i + CHUNK]
        try:
            df = yf.download(chunk, period="1d", interval="5m", prepost=True, progress=False,
                             group_by="ticker", auto_adjust=False, threads=True)
        except Exception as e:
            print("  تحذير: الشريحة %d فشلت: %s" % (i // CHUNK + 1, e))
            continue
        for t in chunk:
            try:
                sub = df[t] if isinstance(df.columns, pd.MultiIndex) else df
                if sub is None or sub.empty:
                    continue
                idx = sub.index.tz_convert(ET) if sub.index.tz is not None else sub.index.tz_localize("UTC").tz_convert(ET)
                sub = sub.set_axis(idx)
                # جلسة ما قبل الفتح بتاعة النهارده؛ ولو المصدر لسه مابعتش شموع النهارده
                # (تشغيل قبل 04:00 نيويورك أو عطلة) بناخد آخر يوم موجود في الشموع نفسها
                days = sorted(set(sub.index.date))
                if not days:
                    continue
                day = now.date() if now.date() in days else days[-1]
                pm = sub[sub.index.date == day].between_time("04:00", "09:29")
                if pm.empty:
                    continue
                close = pm["Close"].dropna()
                if close.empty:
                    continue
                got[t] = {"price": float(close.iloc[-1]), "pmHigh": float(pm["High"].max()),
                          "pmLow": float(pm["Low"].min())}
            except Exception:
                continue
        print("  شريحة %d/%d: %d سهم بسعر ما قبل الفتح" % (i // CHUNK + 1, (len(tick) + CHUNK - 1) // CHUNK, len(got)))
    if not got:
        print("::error::مفيش أي سعر ما قبل فتح من المصدر — مش هكتب ملف من غير بيانات")
        return 1
    upd = 0
    for s in stocks:
        g = got.get(s.get("ticker"))
        if not g:
            continue
        prev = s.get("close")
        if not prev:
            try:
                px, ch = float(s.get("price")), float(s.get("changePct"))
                prev = px / (1 + ch / 100) if ch > -100 else None
            except (TypeError, ValueError):
                prev = None
        s["price"] = round(g["price"], 4)
        s["pmHigh"] = round(g["pmHigh"], 4)
        s["pmLow"] = round(g["pmLow"], 4)
        if prev:
            s["changePct"] = round((g["price"] / prev - 1) * 100, 4)
        upd += 1
    # جلسة كل رقم: الصف اللي اتحدّث بسعر جديد سعره من جلسة النهارده ومرجع تغيّره إقفال آخر جلسة
    # مكتملة؛ والصف اللي ما اتحدّثش سعره هو إقفال آخر جلسة مكتملة ومرجع تغيّره الجلسة اللي قبلها.
    import session_px
    _lcs = session_px.last_completed_session(now)
    for s in stocks:
        if s.get("ticker") in got:
            s["pxSession"] = now.date().isoformat()
            s["chgRef"] = _lcs.isoformat()
        else:
            s["pxSession"] = _lcs.isoformat()
            s["chgRef"] = session_px.prev_session(_lcs).isoformat()
    out = dict(scan)
    if upd:
        out["session"] = "premarket"
        out["asOf"] = now.strftime("%Y-%m-%d %H:%M") + " ET — ما قبل الافتتاح: %d سهم بسعر جديد من %d" % (upd, len(stocks))
    else:
        # مفيش سعر جديد من المصدر: الملف هو آخر جلسة مكتملة، ومش بيتقدم على إنه ما قبل الافتتاح
        out["session"] = "last_session"
        out["asOf"] = (_lcs.strftime("%Y-%m-%d") + " 16:00 ET — آخر جلسة مكتملة"
                       + " — مفيش أسعار ما قبل الافتتاح من المصدر")
    out["generated_at"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    out["preopenUpdated"] = upd
    p = os.path.join(a.site, "data", "api", "scan_preopen.json")
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False)
    print("scan_preopen.json: %d سهم اتحدّث بسعر ما قبل الفتح من %d" % (upd, len(stocks)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
