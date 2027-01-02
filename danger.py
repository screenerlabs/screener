#!/usr/bin/env python3
"""تحذير «خطر عالي» على كروت الأسهم الأمريكية. عرض بس: ما بيغيّرش الاختيار ولا الخطة.

4 علامات، ونقطة لكل واحدة. السهم اللي عليه POINTS أو أكتر بيتكتب في الملف:
  loss    آخر سنة مالية معلنة خسارة (SEC، بعد 100 يوم من نهايتها زي الاختبار)
  wild    من أعنف 20% في الحركة (انحراف الحركة اليومية في 60 جلسة)
  shares  عدد الأسهم زاد أكتر من 10% في سنة (SEC، بعد 90 يوم). زيادة أكبر من الضعف = غالبًا تقسيم، فما بتتحسبش
  weak    من أضعف 20% في آخر سنة من غير آخر شهر
- المقارنة بين الأسهم اللي متوسط تداولها 10 مليون دولار أو أكتر بس، زي الاختبار. السهم الأقل من كده ما بيتقالش عنه حاجة.
- TEST = نتيجة نفس القواعد. أي تعديل في القواعد لازم يتبعه اختبار جديد.
- مصدر ناقص = الملف القديم بيفضل زي ما هو، والصفحة بتبطّل تعرضه بعد 10 أيام.

  SEC_UA="name contact" python danger.py
"""
import datetime as dt
import json
import os
import sys
import time
import urllib.error
import urllib.request

import numpy as np

import bh_session as S

FILE = os.path.join("data", "danger.json")
POINTS, DOLLAR, BARS = 3, 1e7, 250
MIN_SEEN, MIN_FRAME = 1500, 3000
# نسبة الشهور اللي السهم خسر (أو كسب) فيها أكتر من 20%: اللي عليه 3 علامات أو أكتر، واللي ما عليهوش ولا علامة
TEST = {"from": 2020, "to": 2026, "down": 20.2, "up": 15.6, "cleanDown": 1.9, "older": {"from": 2010, "to": 2019, "down": 10.4, "cleanDown": 0.7}}
TV = "https://scanner.tradingview.com/america/scan"
CIKS = "https://screenerlabs.github.io/screener/data/api/cik.json"
FRAMES = "https://data.sec.gov/api/xbrl/frames/"


def get(url, ua, body=None):
    for k in range(4):
        try:
            req = urllib.request.Request(url, data=body and json.dumps(body).encode(), headers={"User-Agent": ua, "Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=40) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            if k == 3:
                raise
        except OSError:
            if k == 3:
                raise
        time.sleep(3 * (k + 1))


def universe():
    q = {"filter": [{"left": "exchange", "operation": "in_range", "right": ["NASDAQ", "NYSE", "AMEX"]}, {"left": "type", "operation": "equal", "right": "stock"},
                    {"left": "typespecs", "operation": "has", "right": ["common"]}],
         "options": {"lang": "en"}, "columns": ["name", "close", "average_volume_30d_calc"], "sort": {"sortBy": "name", "sortOrder": "asc"}, "range": [0, 7000]}
    return [n for n, c, v in (x["d"] for x in get(TV, "Mozilla/5.0", q)["data"]) if c and v and c * v >= DOLLAR * .6]


def measure(bars):
    """شموع [(فتح، أعلى، أقل، إقفال، حجم)] لحد آخر جلسة -> {wild, weak} أو None لو مش في المقارنة."""
    if len(bars) < BARS + 1:
        return None
    c, v = np.array([b[3] for b in bars], float), np.array([b[4] for b in bars], float)
    r = c[1:] / c[:-1] - 1
    if (c[-20:] * v[-20:]).mean() < DOLLAR or (r[-BARS:] > 3).any() or (r[-BARS:] < -.85).any():
        return None
    return {"vol": float(r[-60:].std(ddof=1)), "mom": float(c[-22] / c[-251] - 1)}


def latest(rows, cik, day, lag, keep):
    """(آخر قيمة معلنة، القيمة من سنة قبلها) لشركة. rows: {cik: {تاريخ: قيمة}}"""
    x = {dt.date.fromisoformat(e): v for e, v in rows.get(cik, {}).items()}
    ok = [e for e in x if lag <= (day - e).days < lag + keep]
    if not ok:
        return None, None
    e = max(ok)
    old = [o for o in x if abs((e - o).days - 365) <= 25]
    return x[e], x[min(old)] if old else None


def points(stocks, ciks, ni, sh, day):
    """stocks: {سهم: measure}. -> {سهم: {"f": [العلامات], ...أرقامها}} لكل الأسهم"""
    vols, moms = (np.sort([s[k] for s in stocks.values()]) for k in ("vol", "mom"))
    n, out = len(stocks), {}
    for t, s in stocks.items():
        cik, e = ciks.get(t) or ciks.get(t.replace(".", "-")), {"f": []}
        net, _ = latest(ni, cik, day, 100, 400)
        now, old = latest(sh, cik, day, 90, 200)
        if net is not None and net < 0:
            e["f"].append("loss")
            e["net"] = round(net / 1e6, 1)
        if np.searchsorted(vols, s["vol"], "right") / n > .8:
            e["f"].append("wild")
            e["day"] = round(s["vol"] * 100, 1)
        g = now / old - 1 if now and old and old > 0 else None
        if g is not None and .10 < g <= 1:
            e["f"].append("shares")
            e["more"] = round(g * 100)
        if np.searchsorted(moms, s["mom"], "right") / n < .2:
            e["f"].append("weak")
            e["year"] = round(s["mom"] * 100)
        out[t] = e
    return out


def frames(ua, day):
    def read(path):
        out = {}
        for p in path:
            for d in (get(FRAMES + p + ".json", ua) or {}).get("data", []):
                out.setdefault(d["cik"], {})[d["end"]] = d["val"]
            time.sleep(.25)
        if len(out) < MIN_FRAME:
            raise RuntimeError("SEC frames: %d companies only" % len(out))
        return out
    y = day.year
    return (read([f"us-gaap/NetIncomeLoss/USD/CY{a}" for a in (y - 2, y - 1)]),
            read([f"dei/EntityCommonStockSharesOutstanding/shares/CY{a}Q{q}I" for a in (y - 2, y - 1, y) for q in (1, 2, 3, 4) if dt.date(a, 3 * q - 2, 1) < day]))


def bars_all(names, last):
    """شموع يومية لحد last، مجموعة مجموعة."""
    import yfinance as yf
    from bh_yahoo import yf_retry
    out, y = {}, {t: t.replace(".", "-") for t in names}
    for i in range(0, len(names), 150):
        part = names[i:i + 150]
        d = yf_retry(lambda: yf.download([y[t] for t in part], period="14mo", interval="1d", auto_adjust=False, group_by="ticker", threads=True, progress=False), what="danger")
        for t in part:
            if d is None or y[t] not in d.columns.get_level_values(0):
                continue
            x = d[y[t]].dropna(subset=["Open", "High", "Low", "Close"])
            x = x[[j.date() <= last for j in x.index]]
            if len(x) and x.index[-1].date() == last:      # سهم موقوف أو من غير آخر جلسة ما بيدخلش المقارنة
                out[t] = x[["Open", "High", "Low", "Close", "Volume"]].fillna(0).values.tolist()
    return out


def main():
    ua = os.environ.get("SEC_UA")
    if not ua:
        sys.exit("SEC_UA is missing")
    now = dt.datetime.now(dt.timezone.utc)
    last, phase = S.current("US", now)
    if phase == "open":
        last = S.prev_session("US", last)
    got = bars_all(universe(), last)
    st = {t: m for t, m in ((t, measure(b)) for t, b in got.items()) if m}
    if len(st) < MIN_SEEN:
        sys.exit("only %d stocks with full bars for %s; the old file stays" % (len(st), last))
    ciks = get(CIKS, "bh-danger")["ciks"]
    p = points(st, ciks, *frames(ua, last), last)
    us = {t: e for t, e in sorted(p.items()) if len(e["f"]) >= POINTS}
    if not .01 < len(us) / len(st) < .15:
        sys.exit("%d of %d flagged: not believable; the old file stays" % (len(us), len(st)))
    with open(FILE, "w", encoding="utf-8") as f:
        json.dump({"at": S.iso(now), "asOf": last.isoformat(), "checked": len(st), "points": POINTS, "test": TEST, "us": us}, f, ensure_ascii=False, separators=(",", ":"))
    print("danger: %d of %d stocks, session %s" % (len(us), len(st), last))


if __name__ == "__main__":
    main()
