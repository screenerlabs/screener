#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""دقة السكرينر من سجل التجميد: data/accuracy.json (بيتنشر على data/api/accuracy.json).

الصفحة برة Claude بتقرا الملف ده، فمفيش سجل محتاج حساب Claude ومفيش تقييم بيتطلب من المتصفح.

القواعد:
- الخطط من data/freeze زي ما اتنشرت (أول تسجيل لكل سهم في كل جلسة)، والنتيجة من freeze_log.plan_result بالحرف.
- الدخول = فتح أول جلسة بعد التسجيل، والعائد محسوب منه، وSPY من نفس الفتح لنفس الإقفال.
- الجلسات المقفولة بس: شمعة جلسة لسه شغالة ما بتدخلش الحساب.
- سهم من غير شمعة للجلسة اللي بعد التسجيل، أو سعره المسجل مش على مقياس الشموع (تقسيم) = noData، مش نتيجة مخترعة.

  python3 plan_accuracy.py [--out data/accuracy.json]      # تشغيل لوحده، بينزّل الشموع كلها
"""
import argparse
import datetime as dt
import json
import os

import bh_session
import bh_yahoo
import freeze_log

VERSION = 2
KEEP_SESSIONS = 90          # الفحص عنده شموع سنة لكل سهم، والتسعين جلسة جواها
LIST_MAX = 80               # خطط A وB اللي بتتعرض بالاسم، الأحدث الأول
MAX_MISSING = 0.05          # أكتر من كده ناقص شموع = المصدر وقع، نعيد في الرن الجاي
WHEN = {"r1": 1, "r5": 5, "r20": 20}
GROUPS = {"AB": ("A", "B"), "A": ("A",), "B": ("B",), "C": ("C",)}


def default_path():
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "accuracy.json")


def legacy_rows():
    """سجل صفحة Claude القديم (data/legacy_log.json): أسعار وتقديرات من غير خطط، فبيتعرض لوحده ومش بيدخل في أرقام A وB."""
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "legacy_log.json")
    return (_load(p) or {}).get("rows") or []


def last_closed(now=None):
    """آخر جلسة أمريكية قفلت، بهامش 20 دقيقة لتأخير Yahoo."""
    now = now or dt.datetime.now(dt.timezone.utc)
    d, phase = bh_session.current("US", now - dt.timedelta(minutes=20))
    return (bh_session.prev_session("US", d) if phase == "open" else d).isoformat()


def next_session(iso):
    d = dt.date.fromisoformat(iso) + dt.timedelta(days=1)
    while not bh_session.is_session("US", d):
        d += dt.timedelta(days=1)
    return d.isoformat()


def nth_session(iso, n):
    for _ in range(n):
        iso = next_session(iso)
    return iso


def _clean(bars, through):
    out = [b for b in bars or [] if str(b[0])[:10] <= through and all(v is not None for v in b[1:5])]
    return sorted(out, key=lambda b: str(b[0]))


def _same_scale(row, bars):
    """السعر المسجل جوه مدى شمعة نفس الجلسة (بهامش 10%)؟ لو لأ يبقى حصل تقسيم بعد التسجيل."""
    for b in bars:
        if str(b[0])[:10] == row["session"]:
            return b[3] * 0.9 <= (row.get("price") or 0) <= b[2] * 1.1
    return True


def evaluate(row, bars, spy, through):
    """نتيجة صف واحد. state: waiting (مفيش جلسة بعده لسه) / noData / ok."""
    sess = row["session"]
    if sess >= through:
        return {"state": "waiting"}
    bars = _clean(bars, through)
    after = [b for b in bars if str(b[0])[:10] > sess]
    if not after or str(after[0][0])[:10] != next_session(sess) or not after[0][1] or not _same_scale(row, bars):
        return {"state": "noData"}
    spy_after = [b for b in _clean(spy, through) if str(b[0])[:10] > sess]
    entry = after[0][1]
    out = {"state": "ok", "entry": entry, "plan": freeze_log.plan_result(row, after), "days": len(after)}
    for k, n in WHEN.items():
        if len(after) >= n:
            out[k] = after[n - 1][4] / entry - 1
            if len(spy_after) >= n:
                out["s" + k[1:]] = spy_after[n - 1][4] / spy_after[0][1] - 1
    if out["plan"] in ("target", "stop", "time"):
        for n in range(1, len(after) + 1):
            if freeze_log.plan_result(row, after[:n]) != "open":
                out["days"], out["closed"] = n, str(after[n - 1][0])[:10]
                break
    out["last"] = after[min(len(after), freeze_log.MAX_DAYS) - 1][4] / entry - 1
    return out


def _avg(v):
    return round(sum(v) / len(v), 5) if v else None


def summarize(pairs):
    out = {"n": len(pairs), "waiting": 0, "noData": 0, "target": 0, "stop": 0, "time": 0, "open": 0, "none": 0}
    for _r, e in pairs:
        out[e["plan"] if e["state"] == "ok" else e["state"]] += 1
    for k in WHEN:
        got = [e for _r, e in pairs if k in e]
        both = [e for e in got if "s" + k[1:] in e]
        out[k] = {"n": len(got), "avg": _avg([e[k] for e in got]),
                  "up": round(sum(e[k] > 0 for e in got) / len(got), 4) if got else None,
                  "spy": _avg([e["s" + k[1:]] for e in both])}
    return out


def build(snaps, bars_of, through, now=None, legacy=()):
    """bars_of(سهم) -> [[date, open, high, low, close, ...], ...]"""
    rows = freeze_log.first_per_day(snaps)
    sessions = sorted({r["session"] for r in rows})[-KEEP_SESSIONS:]
    rows = [r for r in rows if r["session"] in sessions]
    spy = bars_of("SPY") or []
    pairs = [(r, evaluate(r, bars_of(r["t"]), spy, through)) for r in rows]
    by = lambda gs, src: [(r, e) for r, e in src if str(r.get("grade") or "").upper() in gs]
    days = []
    for s in reversed(sessions):
        got = [(r, e) for r, e in pairs if r["session"] == s]
        days.append({"session": s, "n": len(got), "weekOn": nth_session(s, 5), "AB": summarize(by(GROUPS["AB"], got))})
    old = [(r, evaluate(r, bars_of(r["t"]), spy, through)) for r in legacy]
    named = [(r, e) for r, e in by(GROUPS["AB"], pairs) if e["state"] == "ok" and e["plan"] != "none"]
    named.sort(key=lambda z: (z[1].get("closed") or "", z[0]["session"], z[0]["t"]), reverse=True)
    out = {
        "v": VERSION,
        "generated_at": freeze_log._iso(now or dt.datetime.now(dt.timezone.utc)),
        "dataSession": bh_session.block("US", through, "closed", fetched=now),
        "market": "US", "through": through, "maxDays": freeze_log.MAX_DAYS,
        "sessions": days, "total": len(pairs),
        "groups": {g: summarize(by(gs, pairs)) for g, gs in GROUPS.items()},
        "plans": [{"t": r["t"], "s": r["session"], "g": r["grade"], "res": e["plan"], "days": e["days"],
                   "closed": e.get("closed"), "last": round(e["last"], 5)} for r, e in named[:LIST_MAX]],
    }
    if old:
        out["legacy"] = dict(summarize(old), rows=[
            {"t": r["t"], "s": r["session"], "g": r.get("grade"), "last": round(e["last"], 5) if "last" in e else None} for r, e in old])
    return out


def _load(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def stale(prev, snaps, through):
    """محتاج حساب جديد؟ جلسة قفلت، أو جلسة اتسجلت، أو الحساب اللي فات كان ناقص شموع."""
    if not prev or prev.get("v") != VERSION or prev.get("through") != through:
        return True
    want = sorted({r["session"] for r in freeze_log.first_per_day(snaps)})[-KEEP_SESSIONS:]
    return bool(prev.get("retry")) or sorted(d["session"] for d in prev.get("sessions") or []) != want


def fetch_bars(tickers, start, log=print):
    """شموع يومية من Yahoo لمجموعة أسهم (نفس سياسة إعادة المحاولة بتاعة الفحص)."""
    import yfinance as yf
    out, tickers = {}, sorted(tickers)
    for i in range(0, len(tickers), 200):
        part = tickers[i:i + 200]
        d = bh_yahoo.yf_retry(lambda: yf.download(part, start=start, interval="1d", auto_adjust=False, group_by="ticker",
                                                  progress=False, threads=True), what="شموع دقة السكرينر", log=log)
        if d is None:
            continue
        for t in part:
            if t not in d.columns.get_level_values(0):
                continue
            x = d[t].dropna(subset=["Open", "High", "Low", "Close"])
            out[t] = [[str(k)[:10], float(o), float(h), float(lo), float(c)]
                      for k, o, h, lo, c in zip(x.index, x["Open"], x["High"], x["Low"], x["Close"])]
    return out


def update(path=None, have=None, store=None, now=None, fetch=None, log=print, legacy=None):
    """يحدّث الملف لو فيه جديد. have = {سهم: شموع} من الفحص نفسه؛ اللي ناقص بس بيتجاب. بيرجّع True لو اتكتب."""
    path = path or default_path()
    snaps = freeze_log.load_all(store or freeze_log.default_store())
    through = last_closed(now)
    rows = freeze_log.first_per_day(snaps)
    if not rows or not stale(_load(path), snaps, through):
        return False
    bars = {t: b for t, b in (have or {}).items() if b and str(b[-1][0])[:10] >= through}
    legacy = legacy_rows() if legacy is None else legacy
    first = min(r["session"] for r in rows + legacy)
    need = {r["t"] for r in rows + legacy} | {"SPY"}
    miss = need - set(bars)
    if miss:
        bars.update((fetch or fetch_bars)(miss, first, log=log))
    if not bars.get("SPY") or len(need - set(bars)) > len(need) * 0.5:
        log("  دقة السكرينر: شموع Yahoo ما رجعتش (%d من %d) — الملف القديم فضل زي ما هو" % (len(need & set(bars)), len(need)))
        return False
    out = build(snaps, bars.get, through, now, legacy)
    out["retry"] = len(need - set(bars)) > len(need) * MAX_MISSING
    tmp = path + ".part"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False)
    os.replace(tmp, path)
    log("  دقة السكرينر: %d توقع من %d جلسة لحد إقفال %s" % (out["total"], len(out["sessions"]), through))
    return True


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=default_path())
    print("written" if update(ap.parse_args().out) else "nothing new")
