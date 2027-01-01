#!/usr/bin/env python3
"""سجل السيولة قبل الفتح: كام دولار اتداول على كل سهم كل 5 دقايق، حوالين 7:00 نيويورك (2 الظهر بالقاهرة في الشتا).

مفيش مصدر مجاني بيحتفظ بتاريخ حجم ما قبل الفتح، فلازم نجمعه. الهدف: اختبار «سهم قوي من بدري، وبعدين دخلت عليه سيولة مفاجئة».
تسجيل للقياس بس: مفيش صفحة ولا قاعدة بتقرا منه.

  - كل قراية: إجمالي حجم ما قبل الفتح لحد دلوقتي وآخر سعر. المصدر (TradingView) متأخر 15 دقيقة، والوقت المسجل وقت السوق نفسه (وقت القراية ناقص 15).
  - بيتسجل السهم اللي من 2$ لـ20$ لو في قايمة «استعد» (أول 50) أو طلع 3%+ في أي قراية بعد أول 20 ألف سهم.
  - v = حجم تراكمي، فالسيولة بين وقتين = الفرق × السعر. None = السهم ما كانش في القراية.

  python premarket_volume.py                       # بيستنى لحد بداية الشباك وبيسجل لحد نهايته
"""
import datetime as dt
import json
import os
import sys
import time
import urllib.request

import bh_session as S

HERE = os.path.dirname(os.path.abspath(__file__))
DIR = os.path.join(HERE, "data", "premarket_volume")
TV = "https://scanner.tradingview.com/america/scan"
READY = "https://screenerlabs.github.io/screener/data/api/ready.json"
DELAY, STEP = 15, 5
START, END = 6 * 60, 8 * 60             # وقت السوق اللي بنسجله، نيويورك
EARLIEST = 90                           # دقايق انتظار مسموحة: المواعيد في الوركفلو اتنين عشان التوقيت الصيفي، والبدري منهم بيخرج
RULES = {"minPrice": 2, "maxPrice": 20, "minShares": 20000, "minGain": 3}
COLS = ["name", "close", "premarket_close", "premarket_change", "premarket_volume", "premarket_time"]
QUERY = {"filter": [{"left": "exchange", "operation": "in_range", "right": ["NASDAQ", "NYSE", "AMEX"]}, {"left": "type", "operation": "in_range", "right": ["stock", "dr"]},
                    {"left": "close", "operation": "in_range", "right": [RULES["minPrice"], RULES["maxPrice"]]}, {"left": "premarket_volume", "operation": "greater", "right": 0}],
         "options": {"lang": "en"}, "columns": COLS, "sort": {"sortBy": "premarket_volume", "sortOrder": "desc"}, "range": [0, 4000]}


def get(url, body=None):
    req = urllib.request.Request(url, data=json.dumps(body).encode() if body else None, headers={"Content-Type": "application/json", "User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=40) as r:
        return json.load(r)


def scan():
    return [dict(zip(COLS, x["d"])) for x in get(TV, QUERY).get("data") or []]


def add(reads, rows, minute, today):
    """قراية واحدة. صف آخر تداوله قبل النهارده بيتساب: حجمه من جلسة قديمة."""
    got = {r["name"]: (round(r["premarket_volume"]), r["premarket_close"], r.get("premarket_change") or 0, r["close"]) for r in rows
           if r.get("premarket_volume") and r.get("premarket_close") and r.get("close") and S.local_date("US", r.get("premarket_time")) == today}
    if got:
        reads.append((minute, got))


def pack(reads, listed, day, now):
    keep = {t for _, g in reads for t, x in g.items() if t in listed or x[0] >= RULES["minShares"] and x[2] >= RULES["minGain"]}
    out = {}
    for t in sorted(keep):
        xs = [g.get(t) for _, g in reads]
        out[t] = {"close": next(x[3] for x in xs if x), "ready": t in listed, "v": [x and x[0] for x in xs], "p": [x and x[1] for x in xs]}
    return {"day": day, "generated_at": S.iso(now), "delayMin": DELAY, "rules": RULES, "at": ["%02d:%02d" % divmod(m, 60) for m, _ in reads], "stocks": out}


def listed_for(day):
    try:
        f = get(READY + "?t=%d" % time.time())
    except Exception as e:
        print("::warning::premarket_volume: قايمة «استعد» ما اتقرتش (%s)" % str(e)[:80])
        return set()
    return {s["t"] for s in f["stocks"] + (f.get("more") or [])} if f.get("for") == day else set()


def wait_min(now, day):
    """دقايق لحد أول قراية، أو None لو مش وقته: إجازة، أو بدري زيادة، أو الشباك خلص."""
    t = now.astimezone(S.TZ["US"])
    left = START + DELAY - (t.hour * 60 + t.minute)
    return None if not S.is_session("US", day) or left > EARLIEST or t.hour * 60 + t.minute > END + DELAY else max(left, 0)


def main():
    clock = lambda: dt.datetime.now(S.UTC)
    day = clock().astimezone(S.TZ["US"]).date()
    path, left = os.path.join(DIR, day.isoformat() + ".json"), wait_min(clock(), day)
    if left is None or os.path.exists(path):
        print("premarket_volume: مش وقته أو اليوم متسجل خلاص")
        return 0
    print("premarket_volume: مستني %d دقيقة" % left, flush=True)
    time.sleep(left * 60)
    reads = []
    while True:
        t = clock().astimezone(S.TZ["US"])
        m = t.hour * 60 + t.minute - DELAY
        if m > END:
            break
        try:
            add(reads, scan(), m, day.isoformat())
            print("%02d:%02d" % divmod(m, 60), len(reads[-1][1]) if reads else 0, flush=True)
        except Exception as e:
            print("::warning::premarket_volume: قراية ضاعت (%s)" % str(e)[:80], flush=True)
        time.sleep(STEP * 60 - time.time() % (STEP * 60) + 2)
    if len(reads) < 3:
        print("::warning::premarket_volume: القرايات قليلة، مفيش ملف لليوم")
        return 0
    os.makedirs(DIR, exist_ok=True)
    out = pack(reads, listed_for(day.isoformat()), day.isoformat(), clock())
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, separators=(",", ":"), allow_nan=False)
    print("premarket_volume: %d سهم في %d قراية" % (len(out["stocks"]), len(reads)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
