#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""سجل التجميد: صورة أول جلسة لكل يوم من البايلود المنشور، append-only.

القواعد:
- تاريخ الجلسة بيتحدد من توقيت البيانات نفسها (generated_at) في توقيت نيويورك،
  مش من تاريخ القاهرة. UTC والقاهرة حقول عرض/تدقيق بس.
- السناب شوت اللي مش جلسة شغالة (مقفولة/قبل الفتح/بعد الإغلاق) ما بيتسجلش خالص — بيتخطى.
  السناب شوت لجلسة قديمة (أقدم من آخر جلسة مسجلة) بيتخطى هو كمان.
- أول تسجيل لكل (سوق، جلسة، سهم) بس. أي محاولة تانية لنفس المفتاح بتترفض.
- الملف بيتفتح بـ"x" فمستحيل يكتب فوق ملف موجود.
- التخزين دائم في data/freeze/ جوه الريبو (بيتكوميت على main)، ومابيتلمسش لما مجلد
  الموقع يتولد من جديد. بعد الكتابة بيتنسخ نسخة في مجلد البناء عشان تتنشر في نفس الرن.
- مفيش backfill ومفيش صف بيتخترع.
"""
import datetime as dt
import json
import os
import re
import shutil
import urllib.request

try:
    from zoneinfo import ZoneInfo
    ET = ZoneInfo("America/New_York")
    CAIRO = ZoneInfo("Africa/Cairo")
except Exception:                                    # احتياطي لو zoneinfo مش متاح
    ET = dt.timezone(dt.timedelta(hours=-5), "ET")
    CAIRO = dt.timezone(dt.timedelta(hours=2), "Cairo")

LIVE_BASE = "https://screenerlabs.github.io/screener"
LIVE_STATE = "open"                                  # الحالة الوحيدة اللي بتتسجل
# ملفات محفوظة زي ما هي بس بره القياس، ومش بتمنع تسجيل الجلسة: المفتاح (الجلسة، written_at)
EXCLUDED = {
    ("2026-12-22", "2026-12-22T14:34:58Z"): "429 سهم بس بعد الفتح بـ5 دقايق، واللوحة نفسها اترفضت وما اتنشرتش",
}
_DATE_RX = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def default_store():
    """المكان الدائم: data/freeze جوه الريبو (مش مجلد الموقع اللي بيتولد من جديد)."""
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "freeze")


def _folder(path):
    """بيقبل مجلد موقع أو مجلد السجل نفسه."""
    if not path:
        return None
    return path if os.path.basename(os.path.normpath(path)) == "freeze" else os.path.join(path, "data", "freeze")


def _iso(when):
    return when.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _cairo(when):
    return when.astimezone(CAIRO).strftime("%Y-%m-%dT%H:%M:%S%z")


def _parse_ts(v):
    """ISO 8601 UTC من البايلود -> datetime واعي. None لو مش صالح."""
    if not isinstance(v, str) or not v.strip():
        return None
    s = v.strip().replace("Z", "+00:00")
    try:
        d = dt.datetime.fromisoformat(s)
    except Exception:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=dt.timezone.utc)
    return d.astimezone(dt.timezone.utc)


def _is_trading_day(d):
    try:
        import market_calendar as mc
        return bool(mc.us_is_trading_day(d))
    except Exception:
        return d.weekday() < 5


def session_date(payload, when=None):
    """تاريخ الجلسة اللي البيانات دي بتمثلها — من generated_at نفسه، مش من ساعة الكتابة.

    البيانات اللي بعد الإغلاق بتمثل آخر جلسة تداول اتنفذت، واللي جوه الجلسة بتمثل جلسة
    نفس اليوم في نيويورك. لو مفيش generated_at صالح -> None (ومنكتبش حاجة).
    """
    gen = _parse_ts((payload or {}).get("generated_at"))
    if gen is None:
        return None
    d = gen.astimezone(ET).date()
    while not _is_trading_day(d):
        d -= dt.timedelta(days=1)
    return d.isoformat()


def _snap_session(sn):
    """تاريخ الجلسة لملف محفوظ — الشكل الجديد session، والقديم day."""
    s = (sn or {}).get("session")
    if isinstance(s, str) and _DATE_RX.match(s):
        return s
    d = (sn or {}).get("day")
    return d if isinstance(d, str) and _DATE_RX.match(d) else None


def is_excluded(sn):
    return (_snap_session(sn), (sn or {}).get("written_at")) in EXCLUDED


def _snap_market(sn):
    return (sn or {}).get("market") or "US"


def snapshot(payload, build, when=None, market="US"):
    """الصفوف اللي بتتكتب في ملف الجلسة."""
    when = when or dt.datetime.now(dt.timezone.utc)
    sess = session_date(payload)
    rows = []
    for s in (payload or {}).get("stocks") or []:
        t = s.get("ticker")
        if not t:
            continue
        rows.append({
            "t": t, "market": market, "session": sess,
            "grade": s.get("grade"), "fin": s.get("fin"), "price": s.get("price"),
            "plan": ({"target": (s.get("plan") or {}).get("target"),
                      "stop": (s.get("plan") or {}).get("stop")} if s.get("plan") else None),
            "finSource": s.get("finSource"), "finFacts": s.get("finFacts"),
            "at_utc": _iso(when), "at_cairo": _cairo(when),
            "state": (payload or {}).get("session"),
            "build": build, "generated_at": (payload or {}).get("generated_at"),
        })
    return {"session": sess, "market": market, "written_at": _iso(when), "build": build,
            "generated_at": (payload or {}).get("generated_at"),
            "state": (payload or {}).get("session"), "rows": rows}


def index_files(folder):
    """فولدر السجل نفسه (مش مجلد موقع)."""
    if not folder or not os.path.isdir(folder):
        return []
    return sorted(n for n in os.listdir(folder) if n.endswith(".json") and n != "index.json")


def _write_index(folder):
    """فهرس الملفات — بياخد مكانه مع الملفات في الريبو وفي الموقع."""
    os.makedirs(folder, exist_ok=True)
    names = index_files(folder)
    with open(os.path.join(folder, "index.json"), "w", encoding="utf-8") as f:
        json.dump({"files": names, "updated": _iso(dt.datetime.now(dt.timezone.utc))}, f, ensure_ascii=False)
    return names


def write(site, payload, build, when=None, market="US", store=None):
    """يكتب ملف الجلسة في المخزن الدائم وينسخه للبناء. بيرجّع (المسار, None) أو (None, سبب التخطي)."""
    state = (payload or {}).get("session")
    if state != LIVE_STATE:
        return None, "skipped: session=%s — مش جلسة شغالة" % (state,)
    sess = session_date(payload)
    if not sess:
        return None, "skipped: مفيش generated_at صالح في البايلود"
    store = store or default_store()
    os.makedirs(store, exist_ok=True)
    site_folder = _folder(site)
    snaps = load_all(store)
    if site_folder and os.path.abspath(site_folder) != os.path.abspath(store):
        snaps += load_all(site_folder)
    for sn in snaps:
        if _snap_market(sn) == market and _snap_session(sn) == sess and not is_excluded(sn):
            return None, "skipped: %s %s متسجلة خلاص (أول تسجيل بس)" % (market, sess)
    prev = [_snap_session(sn) for sn in snaps if _snap_market(sn) == market and _snap_session(sn)]
    if prev and sess < max(prev):
        return None, "skipped: جلسة %s أقدم من آخر جلسة مسجلة %s" % (sess, max(prev))
    snap = snapshot(payload, build, when, market)
    seq = 1
    while True:
        path = os.path.join(store, "%s.%02d.json" % (sess, seq))
        try:
            with open(path, "x", encoding="utf-8") as f:      # x = ممنوع الكتابة على موجود
                json.dump(snap, f, ensure_ascii=False)
            break
        except FileExistsError:
            seq += 1
    names = _write_index(store)
    if site_folder:
        os.makedirs(site_folder, exist_ok=True)
        for n in names:
            dst = os.path.join(site_folder, n)
            if not os.path.exists(dst):          # ممنوع نكتب فوق ملف موجود، حتى في النسخة
                shutil.copyfile(os.path.join(store, n), dst)
        _write_index(site_folder)
    return path, None


def _http_get(url, timeout=20):
    try:
        req = urllib.request.Request(url, headers={"Cache-Control": "no-cache", "User-Agent": "besshawk-freeze"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read()
    except Exception:
        return None


def carry(store, base=None, fetch=None):
    """bootstrap: لو المخزن الدائم فاضي، بينقل السجل المنشور من الحي.

    بيرجّع (عدد اللي اتنقل, قايمة أسماء اتخطت, سبب فشل أو None).
    الملف اللي مش سناب شوت جلسة شغالة بيتخطى — مفيش backfill.
    """
    base = (base or LIVE_BASE).rstrip("/")
    fetch = fetch or _http_get
    folder = store
    os.makedirs(folder, exist_ok=True)
    idx = fetch(base + "/data/freeze/index.json")
    if not idx:
        return 0, [], None                       # مفيش سجل منشور لسه — أول مرة
    try:
        names = json.loads(idx.decode("utf-8")).get("files") or []
    except Exception:
        return 0, [], "فهرس السجل المنشور مش مقروء"
    got, skipped = 0, []
    for name in names:
        if not name.endswith(".json") or "/" in name:
            continue
        body = fetch(base + "/data/freeze/" + name)
        if not body:
            skipped.append(name)
            continue
        try:
            snap = json.loads(body.decode("utf-8"))
        except Exception:
            skipped.append(name)
            continue
        if snap.get("state") != LIVE_STATE or _snap_session(snap) != name.split(".")[0]:
            skipped.append(name)
            continue
        with open(os.path.join(folder, name), "wb") as f:
            f.write(body)
        got += 1
    if got:
        _write_index(folder)
    return got, skipped, None


def load_all(path):
    """path = مجلد موقع أو مجلد سجل. بيدوّر في الاتنين."""
    folder = _folder(path)
    if folder and not os.path.isdir(folder):
        folder = path if os.path.isdir(path or "") else folder
    out = []
    if not folder or not os.path.isdir(folder):
        return out
    for name in sorted(os.listdir(folder)):
        if not name.endswith(".json") or name == "index.json":
            continue
        try:
            with open(os.path.join(folder, name), encoding="utf-8") as f:
                out.append(json.load(f))
        except Exception:
            continue
    return out


def is_live_snap(sn):
    """الملف متسجل من جلسة شغالة؟ الشكل القديم كان بيكتب الحالة في session بدل state.

    الملف المقفول بيفضل محفوظ زي ما هو (immutable) بس مابيدخلش القياس.
    """
    sn = sn or {}
    state = sn.get("state")
    if state is None:
        s = sn.get("session")
        if isinstance(s, str) and not _DATE_RX.match(s):
            state = s                                # الشكل القديم: session = "closed" / "open"
    return state is None or state == LIVE_STATE


def first_per_day(snaps):
    """أول تسجيل لكل (سوق، جلسة، سهم) من الجلسات الشغالة بس — عشان العينة ما تتحسبش مرتين."""
    seen, rows = set(), []
    for sn in sorted(snaps, key=lambda z: (_snap_session(z) or "", z.get("written_at") or "")):
        if not is_live_snap(sn) or is_excluded(sn):
            continue
        for r in sn.get("rows") or []:
            key = (_snap_market(sn), _snap_session(sn), r.get("t"))
            if key in seen:
                continue
            seen.add(key)
            rows.append(dict(r, session=_snap_session(sn), market=_snap_market(sn)))
    return rows


def row_fin(r):
    """(مصدر المالية, عدد الوقائع) — الحقل الغايب أو غير المعروف = غير متاح (None, None)."""
    src = (r or {}).get("finSource")
    src = src if src in ("sec", "yahoo", "none") else None
    n = (r or {}).get("finFacts")
    n = n if isinstance(n, int) and not isinstance(n, bool) else None
    return src, n


def has_fin_fields(r):
    """الصف اتسجل بعد إضافة حقول التغطية؟ (صف من بناء أقدم = مش معروف، مش «اتغيّر»)."""
    return (r or {}).get("finSource") is not None or (r or {}).get("finFacts") is not None


def stable_sec_tickers(rows):
    """الأسهم اللي مصدرها SEC وعدد وقائعها ما اتغيرش في كل الصفوف اللي فيها حقول التغطية."""
    by = {}
    for r in rows:
        if r.get("t") and has_fin_fields(r):
            by.setdefault(r["t"], set()).add(row_fin(r))
    return {t for t, got in by.items()
            if len(got) == 1 and all(src == "sec" and n is not None for src, n in got)}


def _grade_stats(rows, price_after, spy_after, min_samples):
    out = {}
    for grade in ("A", "B", "C"):
        g = [r for r in rows if str(r.get("grade") or "").upper() == grade]
        got = []
        for r in g:
            p0, p1 = r.get("price"), price_after(r.get("t"), r.get("session"))
            if p0 and p1:
                got.append((p1 / p0 - 1, r))
        if len(got) < min_samples:
            out[grade] = {"n": len(got), "avg": None, "vs_spy": None,
                          "why": "مش متاح: العينة %d أقل من %d" % (len(got), min_samples)}
            continue
        avg = sum(x[0] for x in got) / len(got)
        spy = [v for v in (spy_after(r.get("session")) for _ret, r in got) if v is not None]
        out[grade] = {"n": len(got), "avg": avg, "vs_spy": (avg - sum(spy) / len(spy)) if spy else None,
                      "why": ""}
    return out


def performance(snaps, price_after, spy_after, min_samples=10):
    """مقارنة بعد N جلسة: العائد لكل تقدير من نفس سعر التسجيل، ونتيجة الخطة، ومقارنة SPY.

    بيرجّع الأرقام الكاملة + شريحة stable_sec: نفس الحساب على الأسهم اللي مصدرها SEC
    وعدد وقائعها ثابت من أول تسجيل — عشان نفصل أثر القواعد عن أثر تغيّر التغطية.
    """
    rows = first_per_day(snaps)
    out = _grade_stats(rows, price_after, spy_after, min_samples)
    keep = stable_sec_tickers(rows)
    sub = [r for r in rows if r.get("t") in keep and has_fin_fields(r)]
    out["stable_sec"] = _grade_stats(sub, price_after, spy_after, min_samples)
    out["stable_sec"]["tickers"] = len(keep)
    out["all"] = {"tickers": len({r.get("t") for r in rows})}
    return out


MAX_DAYS = 20                                        # زي RULES.maxDays في bh-rules.js


def plan_result(row, bars, max_days=MAX_DAYS):
    """نتيجة خطة واحدة على الشموع اليومية بعد جلسة التسجيل — نفس قواعد paperStep في bh-rules.js.

    bars: [[date, open, high, low, close, ...], ...] من الأقدم للأحدث.
    الدخول على فتح أول جلسة بعد التسجيل، والستوب والهدف بنفس المسافة المنشورة من سعر التسجيل.
    الستوب والهدف في نفس الشمعة = ستوب (الأسوأ).
    بيرجّع "target" / "stop" / "time" / "open" / "none" (مفيش خطة صالحة).
    """
    row = row or {}
    plan = row.get("plan") or {}
    px, stop, target = row.get("price"), plan.get("stop"), plan.get("target")
    if not px or stop is None or target is None or not (stop < px < target):
        return "none"
    sess = row.get("session") or ""
    after = [b for b in (bars or [])
             if str(b[0])[:10] > sess and all(v is not None for v in b[1:5])][:max_days]
    if not after:
        return "open"
    entry = after[0][1]
    s, g = entry - (px - stop), entry + (target - px)
    for b in after:
        h, l = b[2], b[3]
        if l <= s:
            return "stop"
        if h >= g:
            return "target"
    return "time" if len(after) >= max_days else "open"


def plan_outcome(rows, bars_after, max_days=MAX_DAYS):
    """عدد الخطط لكل نتيجة. bars_after(سهم، جلسة) بترجّع الشموع اليومية، مش سعر واحد:
    السعر الأخير لوحده بيخبّي ستوب اتضرب والسهم رجع بعده."""
    out = {"target": 0, "stop": 0, "time": 0, "open": 0, "none": 0}
    for r in rows:
        has = bool((r or {}).get("plan"))
        out[plan_result(r, bars_after(r.get("t"), r.get("session")) if has else None, max_days)] += 1
    return out
