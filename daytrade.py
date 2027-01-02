#!/usr/bin/env python3
"""مود Day Trade (أمريكي بس): السهم بياخد نقطة عن كل حاجة قوية فيه من 8، والقايمة بتعرض اللي عدّى حد القوة بس.

  - البوابات الأول: سيولة تكفي الدخول والخروج، ومفيش تحذير شطب ولا طرح أسهم ولا إفلاس. سهم إفصاحاته ما اتأكدتش ما بيعديش.
  - لازم السهم يكون ظاهر في Gainers أو Most Active أو Get Ready وطالع النهارده. بعدها النقط (POINTS) وحد الظهور RULES["cut"].
  - مفيش سهم عدّى = القايمة فاضية، والصفحة بتقول كده. اللي ناقصه نقطة واحدة (near) بيتكتب اسمه بس، لأن الفئة دي خسرت في الاختبار.
  - Support وResistance (day_levels.py) للعرض بس وما بيدوش نقط: الاختبار ما لقاش إنهم أدق من أماكن عشوائية.
  - TEST = نتيجة نفس النقط على بيانات قديمة. أي تعديل في القواعد لازم يتبعه اختبار جديد.
  - المصدر وقع أو لسه مفيش تداول النهارده = الملف المنشور بيفضل زي ما هو.

  python daytrade.py --site site
"""
import argparse
import datetime as dt
import json
import os
import re
import sys
import urllib.request

import bh_session as S
import day_levels
import material_news
import premarket as P
import premarket_plan

ET = S.TZ["US"]
FILE = os.path.join("data", "api", "daytrade.json")
DELAY = 15                      # دقايق تأخير المصدر
FROM = S.OPEN["US"] + 30 + DELAY        # أول قايمة بأسعار 10:00 نيويورك: قبلها الحركة والسيولة لسه ما بانوش
POINTS = ("gainers", "active", "ready", "fin", "news", "volume", "market", "hold")
RULES = {"cut": 6, "near": 5, "minPrice": 1, "liquid": 10e6, "fin": 70, "rel": 5, "hold": 0.8,
         "gain": {"chg": 10, "maxPrice": 20}, "active": {"chg": 3, "minPrice": 2, "dollar": 150e6, "rel": 1}, "ready": {"chg": 2},
         "stop": {"min": 0.02, "max": 0.08, "under": 0.998, "rMult": 2}, "start": 5}
DEEP = 25                       # أكتر عدد أسهم بنراجع أخباره وإفصاحاته وشموعه في التشغيل الواحد
NEWS_MIN = 15                   # خبر ينزل في نص الجلسة لازم يلحق التحديث اللي بعده. الأخبار بتتراجع تاني بعد المدة دي
COLS = ["name", "description", "type", "typespecs", "close", "change", "open", "high", "low", "volume", "relative_volume_intraday|5",
        "average_volume_30d_calc", "time", "premarket_high", "premarket_time"]
QUERY = {"filter": [{"left": "exchange", "operation": "in_range", "right": ["NASDAQ", "NYSE", "AMEX"]},
                    {"left": "type", "operation": "in_range", "right": ["stock", "dr"]},
                    {"left": "close", "operation": "egreater", "right": RULES["minPrice"]},
                    {"left": "change", "operation": "egreater", "right": RULES["ready"]["chg"]},
                    {"left": "Value.Traded", "operation": "greater", "right": 1e6}],
         "options": {"lang": "en"}, "columns": COLS, "sort": {"sortBy": "Value.Traded", "sortOrder": "desc"}, "range": [0, 1500]}
INDEX = {"symbols": {"tickers": ["AMEX:SPY"]}, "columns": ["name", "close", "change", "time"]}
OFFER_FORM = re.compile(r"^(424B[1-7]|S-1|S-3|F-1|F-3)", re.I)
OFFER_HEAD = re.compile(r"\b(public offering|registered direct|private placement|at[- ]the[- ]market|share offering|stock offering|convertible notes? offering|pric(es|ing) (of )?.{0,40}offering|warrant inducement)\b", re.I)
DEAD_HEAD = re.compile(r"\b(chapter 11|chapter 7|bankruptcy|insolven|going concern|delist)", re.I)
# 439 جلسة، 3,365 سهم متداول دلوقتي، دخول واحد في اليوم للسهم أول ما يعدّي الحد (من 10:30 لـ 2:30 نيويورك)، 500$ للصفقة وخسارة 25$ بالكتير، بعد 0.3% فرق سعر و0.70$ عمولة.
# نقطة الخبر في الاختبار من 8-K المؤثر بس (of_filing)، لأن بيانات الشركات القديمة مش متاحة.
# net = متوسط الصفقة بالدولار، range = المدى المحتمل 95%، near = اللي ناقصه نقطة، share = نسبة الجلسات اللي فيها سهم واحد على الأقل
TEST = {"sessions": 439, "from": "2025-04-02", "to": "2026-12-31", "n": 210, "net": 1.22, "range": [-1.6, 4.11], "win": 50, "share": 31,
        "near": {"n": 1432, "net": -1.34}, "day": {"avg": 0.42, "lose": 52, "ten": 27}, "levels": {"real": 48.1, "random": 47.5}}


def ask(body):
    req = urllib.request.Request(P.TV, data=json.dumps(body).encode(), headers={"Content-Type": "application/json", "User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return [{**dict(zip(body["columns"], x["d"])), "sym": x["s"]} for x in json.load(r).get("data") or []]


def pool(rows, spy, ready, today):
    """الأسهم الطالعة اللي ظاهرة في قايمة واحدة على الأقل وسيولتها كفاية، بنقط السعر والسيولة بس (لسه من غير مالية ولا أخبار)."""
    out, G, A = [], RULES["gain"], RULES["active"]
    for r in rows:
        px, chg, vol, avg, rel = (r.get(k) for k in ("close", "change", "volume", "average_volume_30d_calc", "relative_volume_intraday|5"))
        if S.local_date("US", r.get("time")) != today or not px or not chg or chg <= 0 or not vol:
            continue
        if r.get("type") != "dr" and "common" not in (r.get("typespecs") or []):
            continue
        day, usual = px * vol, px * (avg or 0)
        if px < RULES["minPrice"] or max(day, usual) < RULES["liquid"]:
            continue
        pts = [k for k, ok in (("gainers", px <= G["maxPrice"] and chg >= G["chg"]),
                               ("active", px >= A["minPrice"] and chg >= A["chg"] and max(day, usual) >= A["dollar"] and (rel or 0) >= A["rel"]),
                               ("ready", r["name"] in ready and chg >= RULES["ready"]["chg"])) if ok]
        if not pts:
            continue
        prev = px / (1 + chg / 100)
        top = max([r.get("high") or px] + ([r["premarket_high"]] if r.get("premarket_high") and S.local_date("US", r.get("premarket_time")) == today else []))
        pts += [k for k, ok in (("volume", (rel or 0) >= RULES["rel"]), ("market", (spy or 0) > 0), ("hold", top > prev and (px - prev) / (top - prev) > RULES["hold"])) if ok]
        out.append({"t": r["name"], "sym": r.get("sym"), "name": r.get("description") or "", "price": round(px, 4), "chg": round(chg, 2), "prev": round(prev, 4), "high": r.get("high"), "low": r.get("low"),
                    "dollar": round(day), "usual": round(usual) or None, "rel": round(rel, 2) if rel else None, "pts": pts})
    return sorted(out, key=lambda x: (-len(x["pts"]), -(x["rel"] or 0)))


def plan_of(s):
    """نفس خطة الاختبار: الدخول على آخر سعر، الستوب تحت أقل سعر في الجلسة (2% لـ 8%)، والهدف ضعف المخاطرة. العدد والعمولة بتحسبهم الصفحة."""
    R, e = RULES["stop"], s["price"]
    stop = max(min((s.get("low") or e) * R["under"], e * (1 - R["min"])), e * (1 - R["max"]))
    k = 2 if e >= 1 else 4
    return {"entry": round(e, k), "stop": round(stop, k), "target": round(e + R["rMult"] * (e - stop), k)}


def move_of(s, today):
    """(سعر البداية، أول وقت السهم عدّى فيه 5%، قبل الفتح ولا بعده) من شموع 5 دقايق اللي قفلت، أو None لو الشموع ما فيهاش ده."""
    for b in today:
        if b[4] >= s["prev"] * (1 + RULES["start"] / 100):
            end = b[0] + dt.timedelta(minutes=5)
            return {"from": s["prev"], "at": S.iso(end), "early": end.hour * 60 + end.minute <= S.OPEN["US"]}
    return None


def blocked(s, rec, delisted):
    """سبب المنع أو None: شطب أو إفلاس أو طرح أسهم في إفصاحات أو عناوين الأيام الأخيرة، أو إفصاحات ما اتأكدتش."""
    if s["t"] in delisted or s["t"].replace(".", "-") in delisted:
        return "delist"
    for x in rec.get("sec") or []:
        if OFFER_FORM.match(str(x.get("form") or "")):
            return "offering"
        if re.search(r"\b(1\.03|3\.01)\b", str(x.get("items") or "")):
            return "delist"
    for x in rec.get("items") or []:
        if P.N.names_it(x["headline"], s["t"], s["name"]):
            if DEAD_HEAD.search(x["headline"]):
                return "delist"
            if OFFER_HEAD.search(x["headline"]):
                return "offering"
    return "unsure" if rec.get("secFailed") else None


def news_point(s, rec, start):
    """(الخبر المؤثر أو None، العناوين، الإفصاحات). نقطة الخبر للخبر المؤثر بس (material_news.py)، والباقي بيتعرض من غير نقطة."""
    g = P.grade(s, rec, start)
    fresh = [x for x in rec.get("items") or [] if P.is_news(s, x, start)]
    return material_news.find(fresh, [x for x in rec.get("sec") or [] if P.is_filing(x, start)], s["t"], s["name"]), g["items"], g["sec"]


def fin_of(t, board):
    """نفس الدرجة المالية المنشورة على اللوحة، ولو السهم بره اللوحة بتتحسب من قوايمه في SEC."""
    if t in board:
        return board[t]
    import us_screener
    f = us_screener.sec_fundamentals(t)
    return us_screener.score_metrics(us_screener._sec_metrics(f, None, None))[0] if f else None


def finish(ps, recs, fins, delisted, start):
    """البوابات والنقط النهائية. بترجع (اللي عدّى حد القوة، اللي ناقصه نقطة، عدد الممنوع بسبب كل بوابة، عدد الأضعف)."""
    good, near, out, weak = [], [], {}, 0
    for s in ps:
        rec = recs[s["t"]]
        why = blocked(s, rec, delisted)
        if why:
            out[why] = out.get(why, 0) + 1
            continue
        s["fin"] = fins.get(s["t"])
        s["mat"], s["items"], s["sec"] = news_point(s, rec, start)
        have = s["pts"] + (["fin"] if (s["fin"] or 0) >= RULES["fin"] else []) + (["news"] if s["mat"] else [])
        s["pts"] = [k for k in POINTS if k in have]
        s["score"] = len(s["pts"])
        if s["score"] >= RULES["cut"]:
            good.append(s)
        elif s["score"] >= RULES["near"]:
            near.append({k: s[k] for k in ("t", "sym", "price", "chg", "score")})
        else:
            weak += 1
    order = lambda s: (-s["score"], -(s.get("rel") or 0))
    return sorted(good, key=order), near, out, weak


def cached(old, now):
    """أخبار آخر تشغيل لسه طازة: {سهم: {"at", "rec"}}."""
    if S.session_of(old, "US") != now.astimezone(ET).date().isoformat():
        return {}
    lim = S.iso(now - dt.timedelta(minutes=NEWS_MIN))
    return {t: x for t, x in (old.get("read") or {}).items() if x["at"] >= lim and not x["rec"].get("failed") and not x["rec"].get("secFailed")}


def build(rows, idx, now, ready=(), early=(), board=None, delisted=(), old=None, news=P.news_of, candles=premarket_plan.fetch, fin=fin_of):
    today, old = now.astimezone(ET).date().isoformat(), old or {}
    if not any(S.local_date("US", r.get("time")) == today for r in rows):
        return None
    spy = next((r["change"] for r in idx if r["name"] == "SPY" and S.local_date("US", r.get("time")) == today), None)
    if S.session_of(old, "US") == today:
        ready, early = old.get("ready") or ready, old.get("early") or early       # بعد القفل ready.json بيبقى للجلسة الجاية
    every = pool(rows, spy, set(ready), today)
    # القوايم المالية والخبر أقصاهم نقطتين، فاللي ما يقدرش يوصل الحد بيهم ما بيتراجعش
    reach = [p for p in every if len(p["pts"]) + 2 >= RULES["near"]]
    ps, start, read = reach[:DEEP], P.since(today), cached(old, now)
    todo = [p for p in ps if p["t"] not in read]
    got = news(todo, start) if todo else {}
    for p in todo:
        try:
            f = fin(p["t"], board or {})
        except Exception:
            f = None
        read[p["t"]] = {"at": S.iso(now), "fin": f, "rec": {k: got[p["t"]].get(k) for k in ("items", "sec", "failed", "secFailed") if got[p["t"]].get(k)}}
    read = {p["t"]: read[p["t"]] for p in ps}
    good, near, out, weak = finish(ps, {t: x["rec"] for t, x in read.items()}, {t: x.get("fin") for t, x in read.items()}, set(delisted), start)
    try:
        bars = candles([s["t"].replace(".", "-") for s in good]) if good else {}
    except Exception as e:
        print("::warning::daytrade: الشموع ما وصلتش (%s)" % str(e)[:120])
        bars = {}
    for s in good:
        b = bars.get(s["t"].replace(".", "-"))
        tday = day_levels.split(b[0], b[1], now)[0] if b else []
        s["lv"], s["move"], s["plan"] = day_levels.of(b[0], b[1], now) if b else None, move_of(s, tday), plan_of(s)
        s["strong"] = s["t"] in early           # علامة Early Strength من getready.py، بنفس تعريفها
        s["bars"] = [[S.iso(x[0])] + [round(v, 4) for v in x[1:5]] for x in tday if x[0].hour * 60 + x[0].minute >= S.OPEN["US"]]
    first = dict(old.get("first") or {}) if S.session_of(old, "US") == today else {}
    for s in good:              # أول مرة السهم ظهر في قايمة النهارده، ولو خرج ورجع بتفضل زي ما هي
        s["since"] = first.setdefault(s["t"], S.iso(now))
    d = now.astimezone(ET)
    shut = d.hour * 60 + d.minute >= S.close_min("US", d.date()) + DELAY
    return {"generated_at": S.iso(now), "asOf": d.strftime("%Y-%m-%d %H:%M") + " ET", "dataSession": S.block("US", today, "closed" if shut else "open", now - dt.timedelta(minutes=DELAY), now),
            "final": shut, "delayMin": DELAY, "rules": RULES, "test": TEST, "spy": spy and round(spy, 2), "seen": len(every), "read": read, "ready": list(ready), "early": list(early),
            "unread": len(reach) - len(ps), "blocked": out, "weak": weak + len(every) - len(reach), "near": near, "first": first, "stocks": good}


def due(old, now):
    t = now.astimezone(ET)
    m = t.hour * 60 + t.minute
    if not S.is_session("US", t.date()) or m < FROM:
        return False
    return not (old.get("final") and S.session_of(old, "US") == t.date().isoformat())


def load(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--site", default="site")
    site = ap.parse_args(argv).site
    path, api = os.path.join(site, FILE), os.path.join(site, "data", "api")
    old, now = load(path), dt.datetime.now(S.UTC)
    if not due(old, now):
        print("daytrade: مش وقته، الملف زي ما هو")
        return 0
    today = now.astimezone(ET).date().isoformat()
    ready = load(os.path.join(api, "ready.json"))
    ready = ready if ready.get("for") == today else {}
    board = {s["ticker"]: s.get("fin") for s in load(os.path.join(api, "scan.json")).get("stocks") or [] if s.get("fin") is not None}
    delist = load(os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "delist.json")).get("us") or {}
    try:
        out = build(ask(QUERY), ask(INDEX), now, [s["t"] for s in ready.get("stocks") or []], [x["t"] for x in (ready.get("early") or {}).get("names") or []], board, delist, old)
    except Exception as e:
        print("::warning::daytrade: المصدر ما ردش (%s)، الملف المنشور زي ما هو" % str(e)[:120])
        return 0
    if not out:
        print("::notice::daytrade: لسه مفيش تداول النهارده")
        return 0
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, allow_nan=False)
    os.replace(path + ".tmp", path)
    print("daytrade: %d سهم عدّى الحد من %d ظاهرين · ممنوع %s · أضعف من الحد %d · %s" % (len(out["stocks"]), out["seen"], out["blocked"], out["weak"], out["asOf"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
