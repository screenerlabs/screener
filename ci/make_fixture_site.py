#!/usr/bin/env python3
"""موقع تجريبي من غير أي شبكة: لوحة أمريكية بـ250 صف ولوحة مصرية بـ12، بالشكل المنشور بالظبط
(نفس مفاتيح api_scan). الـCI بيبني عليه الصفحة ويفتحها في متصفح (ci/page_smoke.mjs).

  python ci/make_fixture_site.py site
بيطبع JSON فيه السهم المرجعي وأرقام خطته، عشان الاختبار يقارن اللي على الشاشة بيها.
"""
import datetime as dt
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import bh_session  # noqa: E402

site = sys.argv[1] if len(sys.argv) > 1 else "site"
now = dt.datetime.now(dt.timezone.utc)
gen = now.strftime("%Y-%m-%dT%H:%M:%SZ")
asof = (now - dt.timedelta(hours=5)).strftime("%Y-%m-%d %H:%M") + " ET — fixture"


def bars(base, n=60):
    out, d = [], dt.date(2026, 9, 1)
    for i in range(n):
        c = base * (1 + 0.002 * ((i % 9) - 4))
        out.append([(d + dt.timedelta(days=i)).isoformat(), c, c * 1.01, c * 0.99, c, 1e6])
    return out


def stock(i, price, grade=None, plan=None):
    t = "ZZ%03d" % i
    return {"ticker": t, "name": "Fixture %d" % i, "price": price, "changePct": 1.2, "volume": 2e6, "avgVolume": 1.5e6,
            "relVolume": 1.3, "marketCap": 5e9, "headline": "", "newsUrl": None, "newScore": 0.5, "newRank": 0.5,
            "score": 60, "grade": grade, "fin": 70, "gradeWhy": [], "noData": False, "atrPct": 3.0, "hi52": 0.95,
            "dollar20": 3e7, "atr": round(price * 0.03, 2), "plan": plan, "close": price, "sma20": round(price * 0.98, 2),
            "sma50": round(price * 0.95, 2), "pmHigh": None, "pmLow": None, "split": None,
            "levels": {"dS": [[round(price * 0.95, 2), 2]], "dR": [[round(price * 1.15, 2), 2]], "wS": [], "wR": []},
            "planWhy": None if plan else "fixture: no plan", "avgVol10d": 1.5e6, "session": "open",
            # نفس الحقول اللي الكارت بيعرضها — بوابة النشر بتمنع أي صف A/B من غيرها
            "fundamentals": {"pe": 18.4, "pb": 2.1, "roe": 0.21, "profitMargin": 0.14, "revenueGrowth": 0.08,
                             "earningsGrowth": 0.11, "debtToEquity": 0.42, "currentRatio": None,   # null = المصدر ماعندهوش الرقم: مسموح
                             "freeCashFlow": 8.4e8, "cash": 2.1e9}}


REF = {"entry": 100.0, "stop": 94.0, "target": 115.0, "rr": 2.5, "riskPerShare": 6.0, "targetFrame": "1d", "maxDays": 20,
       "capital": 1000, "riskBudget": 50, "stopFloor": "2 ATR"}
rows = [stock(0, 100.0, "A", dict(REF))] + [stock(i, 20.0 + i % 50) for i in range(1, 250)]
rows[0]["ticker"] = "REFA"
rows[0]["atr"] = 3.0
us = {"generated_at": gen, "dataSession": bh_session.block("US", *bh_session.current("US")), "rulesVersion": 2, "levelsRule": "dR>=max(1ATR,0.5%)", "asOf": asof, "session": "open",
      "spy20d": 1.1, "universe": 250, "published": 250, "detailed": 6, "detailedTickers": ["REFA"] + ["ZZ%03d" % i for i in range(1, 6)], "ranked": 250, "unranked": [],
      "picks": [{"t": "REFA", "name": "Fixture 0", "price": 100.0, "chg": 1.2, "grade": "A", "newScore": 0.9, "newRank": 0.95,
                 "atr": 3.0, "stop": 94.0, "target": 115.0, "rr": 2.5, "horizon": 20, "targetFrame": "1d", "capital": 1000,
                 "size": None, "rel": 1.3, "dollar20": 3e7, "levels": rows[0]["levels"], "planWhy": None, "noTarget": None,
                 "noData": False, "newsChecked": True, "fin": 70, "noFundWhy": None, "dilution": False, "newsNegative": False}],
      "top5": [], "stocks": rows, "sources": []}
egx_rows = [stock(900 + i, 10.0 + i) for i in range(12)]
egx = {"generated_at": gen, "dataSession": bh_session.block("EGX", *bh_session.current("EGX")), "rulesVersion": 2, "levelsRule": "dR>=max(1ATR,0.5%)", "asOf": asof, "spy20d": None,
       "index": {"close": 30000, "chg": 0.4}, "session": "open", "stocks": egx_rows, "picks": [], "sources": []}
api = os.path.join(site, "data", "api")
os.makedirs(os.path.join(api, "egx"), exist_ok=True)
os.makedirs(os.path.join(api, "tech"), exist_ok=True)
os.makedirs(os.path.join(api, "egx", "tech"), exist_ok=True)
os.makedirs(os.path.join(api, "fund"), exist_ok=True)
for _t, _px in [("REFA", 100.0)] + [("ZZ%03d" % i, 20.0 + i % 50) for i in range(1, 6)]:
    json.dump({"generated_at": gen, "bars": bars(_px, 40), "atr14": round(_px * 0.03, 2), "ma50": round(_px * 0.95, 2),
               "ma200": None, "sources": ["fixture"]}, open(os.path.join(api, "tech", _t + ".json"), "w"))
    json.dump({"generated_at": gen, "ticker": _t, "fin": 70, "pe": 18.4, "pb": 2.1, "roe": 0.21,
               "sources": ["fixture"]}, open(os.path.join(api, "fund", _t + ".json"), "w"))
json.dump({"generated_at": gen, "bars": bars(10.0, 40), "atr14": 0.3, "ma50": 9.8, "ma200": None, "sources": ["fixture"]},
          open(os.path.join(api, "egx", "tech", egx_rows[0]["ticker"] + ".json"), "w"))
# بيان اقتصادي بعد 45 دقيقة: رقم الجرس والتنبيه يتجربوا على الصفحة
due = dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=45)
us["econ"] = {"at": due.isoformat(), "events": [{"at": due.isoformat(), "key": "cpi", "values": [{"m": "yy", "u": "%", "actual": None, "last": 3.1}]}]}
# مود «تجميع»: نفس حساب السيرفر على شموع بتخرج من نطاقها في آخر جلسة (accum.py)
import accum  # noqa: E402


def breakout(px, end, off, n=250):
    days = [d for d in (end - dt.timedelta(days=i) for i in range(n * 2, -1, -1)) if d.weekday() not in off][-n:]
    c = [px * (1 + 0.03 * ((i * 7) % 11 - 5) / 5) for i in range(n - 1)] + [px * 1.08]
    return [[d.isoformat(), v * 0.995, v * 1.012, v * 0.985, v, 4e6 if i < n - 1 else 16e6] for i, (d, v) in enumerate(zip(days, c))]


def accum_of(market, price):
    s, _ = accum.last_done(market)
    rows_ = [{"t": "ACUM", "name": "Accum Fixture", "fin": 95, "bars": breakout(price, dt.date.fromisoformat(s), (4, 5) if market == "EGX" else (5, 6))}] \
        + [{"t": "Q%d" % i, "fin": i} for i in range(20)]
    out = accum.build(rows_, market, s)
    return {**out, "checked": len(rows_), "recent": [{"t": "OLDX", "session": s}]}


# مود Pre Market: نفس حساب السيرفر (premarket.py) على صفوف وأخبار ثابتة
import premarket  # noqa: E402

_day = premarket.S.current("US")
_open = dt.datetime.combine(dt.date.fromisoformat(str(_day[0])[:10]), dt.time(8, 30), premarket.ET)
_rows = [{"name": t, "description": t + " Fixture Holdings International", "type": "stock", "typespecs": ["common"], "close": px, "premarket_close": px * 1.1, "premarket_change": 10.0, "premarket_volume": v,
          "premarket_high": px * 1.2, "premarket_low": px, "average_volume_10d_calc": 1e6, "premarket_time": _open.timestamp()} for t, px, v in (("PREA", 5.0, 2_181_819), ("PREB", 15.0, 400_000), ("PREQ", 9.0, 900_000), ("PRED", 30.0, 100_000))]
_news = {"PREA": {"items": [{"headline": "PREA wins contract <b>worth $40 million</b>", "at": _open.isoformat(), "source": "Reuters", "link": "https://example.com/a"}],
                  "sec": [{"form": "424B5", "filed": str(_open.date()), "at": _open.isoformat(), "url": "https://example.com/s"}]}, "PREB": {"items": []}, "PRED": {"items": []}, "PREQ": {"items": [], "failed": True}}
_pre = premarket.build(_rows, _open, lambda ps, start: _news)
for _s in _pre["stocks"]:
    _s["sup"] = {"top": round(_s["price"] * 0.95, 4), "bot": round(_s["price"] * 0.94, 4), "tf": ["30m", "1h", "D"], "at": _pre["generated_at"]}   # الخطة (premarket_plan.py)
json.dump(_pre, open(os.path.join(api, "premarket.json"), "w"))
# مود «استعد»: نفس حساب السيرفر (getready.py) على صفوف ثابتة لآخر جلسة قفلت
import getready  # noqa: E402

_done = premarket.S.current("US")[0]
_done = premarket.S.prev_session("US", _done) if premarket.S.current("US")[1] == "open" else _done
_eve = dt.datetime.combine(_done, dt.time(18, 0), premarket.ET)
_ts = dt.datetime.combine(_done, dt.time(9, 30), premarket.ET).timestamp()
_rr = [{"name": "RDY" + chr(65 + i), "description": "Ready <b>%d</b> Inc" % i, "type": "stock", "typespecs": ["common"], "close": 5.0, "change": 2.0, "high": 5.5, "low": 4.8, "time": _ts,
        "Volatility.M": 40.0 - i, "Volatility.W": 20.0, "relative_volume_10d_calc": 3.0, "average_volume_30d_calc": 1e6, "average_volume_60d_calc": 1e6, "float_shares_outstanding": 2e6} for i in range(30)]
_rr[24].update({"earnings_release_date": _eve.timestamp(), "earnings_release_time": 1})
_prev = {"for": _done.isoformat(), "stocks": [{"t": "RDYA", "close": 4.0}, {"t": "RDYB", "close": 5.4}]}
_prev["early"] = {"names": [{"t": "RDYA", "px": 4.0}]}
_rd = getready.build(_rr, _prev, _eve)
_up = {s["t"]: [(360 + 5 * i, 5.4, 5.3, 5.4) for i in range(12)] if s["t"] == _rd["more"][0]["t"] else [] for s in _rd["stocks"] + _rd["more"]}
json.dump(getready.mark(_rd, _up, _eve + dt.timedelta(minutes=5)), open(os.path.join(api, "ready.json"), "w"))   # سهم من خارج العشرين قوي من بدري
# مود Day Trade: نفس حساب السيرفر (daytrade.py) الساعة 11 نيويورك. DAYA عدّى الحد، وDAYB ناقصه نقطة، وDAYC عليه طرح أسهم
import daytrade  # noqa: E402

_noon = dt.datetime.combine(_open.date(), dt.time(11, 0), premarket.ET)
_dr = [{"name": t, "sym": "NASDAQ:" + t, "description": t + " Fixture <b>Holdings</b>", "type": "stock", "typespecs": ["common"], "close": 11.0, "change": 10.0, "open": 10.2, "high": 11.1, "low": 10.5, "volume": 2e6,
        "relative_volume_intraday|5": 6.0, "average_volume_30d_calc": 1e6, "time": _noon.timestamp(), "premarket_high": 10.4, "premarket_time": _noon.timestamp()} for t in ("DAYA", "DAYB", "DAYC")]
_dn = {"DAYA": {"items": [{"headline": "DAYA Fixture wins contract worth $40 million", "at": _open.isoformat(), "source": "GlobeNewswire", "link": "https://example.com/a"}]}, "DAYB": {"items": [{"headline": "DAYB Fixture shares jump as analysts raise price target", "at": _open.isoformat(), "source": "Benzinga", "link": "https://example.com/b"}]},
       "DAYC": {"items": [], "sec": [{"form": "424B5", "filed": str(_open.date()), "at": _open.isoformat(), "url": "https://example.com/s"}]}}


def _candles(ts):
    wave = lambda i: 9.9 + (i % 12) * 0.05
    m5 = lambda d, base: [(dt.datetime.combine(d, dt.time(9, 30), premarket.ET) + dt.timedelta(minutes=5 * i), base(i), base(i) + .06, base(i) - .06, base(i) + .02, 1e4) for i in range(18)]
    days = [_open.date()]
    while len(days) < 9:
        days.append(premarket.S.prev_session("US", days[-1]))
    now_ = m5(_open.date(), lambda i: 10.55 + i * 0.025)
    return {t: ([b for d in reversed(days[1:]) for b in m5(d, wave)] + now_, [(d.isoformat(), 10.0, 10.9 + .1 * (i % 3), 9.5 - .1 * (i % 3), 10.0, 1e6) for i, d in enumerate(reversed(days[1:]))]) for t in ts}


json.dump(daytrade.build(_dr, [{"name": "SPY", "change": 0.5, "time": _noon.timestamp()}], _noon, news=lambda ps, start: {p["t"]: _dn[p["t"]] for p in ps}, candles=_candles,
                         fin=lambda t, board: 80), open(os.path.join(api, "daytrade.json"), "w"))
json.dump(us, open(os.path.join(api, "scan.json"), "w"))
json.dump(egx, open(os.path.join(api, "egx", "scan.json"), "w"))
# باقي السوق المصري (egx_screener.off_board): سهم بره اللوحة لازم «حلّل» يفتحه
off = {**stock(950, 1.66), "ticker": "OFFA", "grade": None, "off": {"rank": 50, "why": "rank"}}
json.dump({**egx, "boardSize": 12, "accum": accum_of("EGX", 8.0), "stocks": [off]}, open(os.path.join(api, "egx", "others.json"), "w"))
json.dump({"generated_at": gen, "updated_et": asof, "rows": [{"t": r["ticker"], "price": r["price"]} for r in rows]},
          open(os.path.join(site, "data", "quick.json"), "w"))
print(json.dumps({"ticker": "REFA", **REF}))
