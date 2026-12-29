#!/usr/bin/env python3
"""قراية Claude للأخبار: أهمية كل خبر، واتجاه تأثيره المحتمل، والسبب. شرح بس، ومالهاش أي تأثير على الاختيار أو الخطة.

التقييمات بيكتبها تشغيل Claude بمواعيد على فرع بيانات لوحده (claude/news-ratings)، وnews_feed.py بيقراها من هناك.
الملف ده هو الباب الوحيد بينهم: أي تقييم شكله غلط أو فيه كلام نصيحة بيترفض، والعنوان نفسه ما بيتاخدش من ملف التقييمات.

  python3 news_ratings.py todo  --news data/news.json [gainers.json] --ratings news_ratings.json   -> الأخبار اللي لسه ما اتقيّمتش
  python3 news_ratings.py merge --ratings news_ratings.json --add new.json          -> يفحص الجديد ويضيفه ويشيل القديم
  python3 news_ratings.py check --ratings news_ratings.json                         -> كود خروج 1 لو فيه تقييم مرفوض
"""
import argparse
import datetime as dt
import hashlib
import json
import os
import re
import sys

IMPORTANCE = ("high", "medium", "low", "routine")
DIRECTION = ("up", "down", "unclear", "none")
BASIS = ("headline", "article")
ABOUT = ("company", "other")          # other = الخبر عن شركة تانية أو القطاع، مش عن السهم ده
MAX_WHY = 240
MAX_MORE = 700                        # الشرح الأوفى (more_ar/more_en): اختياري، ولازم الاتنين مع بعض
KEEP_DAYS = 10
# كلام نصيحة أو توقع مضمون: الكارت بيشرح بس. ("Buy rating" و"بتشتري شركة" عاديين ومش ممنوعين)
ADVICE = re.compile(
    r"\b(you|investors|traders) should\b|\bwe recommend\b|\bbuy (now|the dip|this stock|the stock)\b"
    r"|\bsell (now|this stock|the stock)\b|\bguaranteed\b"
    r"|ننصح|أنصحك|انصحك|(?<![\u0600-\u06FF])(اشتري|اشترى|بيع|بِيع) (السهم|دلوقتي|الآن)|مضمون", re.I)
MARKUP = re.compile(r"[<>]|https?://|www\.", re.I)


def news_id(ticker, headline):
    """نفس الخبر لنفس السهم = نفس الرقم، حتى لو اللينك اتغيّر."""
    key = str(ticker).upper() + "|" + " ".join(str(headline).split())
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]


def problem(r):
    """سبب رفض التقييم، أو None لو سليم."""
    if not isinstance(r, dict):
        return "not an object"
    if not re.fullmatch(r"[0-9a-f]{16}", str(r.get("id") or "")):
        return "bad id"
    if r.get("imp") not in IMPORTANCE:
        return "bad importance"
    if r.get("dir") not in DIRECTION:
        return "bad direction"
    if r.get("basis") not in BASIS:
        return "bad basis"
    if r.get("about", "company") not in ABOUT:
        return "bad about"
    if when(r.get("at")) is None:
        return "bad time"
    more = [k for k in ("more_ar", "more_en") if r.get(k) is not None]
    if len(more) == 1:
        return "more_ar and more_en go together"
    for k in ("why_ar", "why_en", *more):
        t = r.get(k)
        if not isinstance(t, str) or not t.strip():
            return f"{k} is missing"
        if len(t) > (MAX_MORE if k in more else MAX_WHY):
            return f"{k} is too long"
        if MARKUP.search(t):
            return f"{k} has a link or markup"
        if ADVICE.search(t):
            return f"{k} reads as advice"
    for k in ("why_ar", *more[:1]):
        if not re.search(r"[\u0600-\u06FF]", r[k]):
            return f"{k} is not Arabic"
    return None


def when(v):
    try:
        t = dt.datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else None


def public(r):
    """الحقول اللي بتوصل للصفحة بس."""
    keys = ("imp", "dir", "why_ar", "why_en", "basis", "at") + (("more_ar", "more_en") if r.get("more_ar") else ())
    return dict({k: r[k] for k in keys}, about=r.get("about", "company"))


def load(path):
    """{id: تقييم سليم}. ملف ناقص أو بايظ = مفيش تقييمات، والأخبار تفضل شغالة عادي."""
    try:
        with open(path, encoding="utf-8") as f:
            rows = json.load(f).get("ratings")
    except (OSError, ValueError, AttributeError):
        return {}
    return {r["id"]: r for r in rows if problem(r) is None} if isinstance(rows, list) else {}


def todo(news, rated):
    out = []
    for t, rec in [*(news.get("market") or {}).items(), *(news.get("tickers") or {}).items()]:
        for x in rec.get("items") or []:
            i = news_id(t, x.get("headline"))
            if x.get("headline") and i not in rated and not x.get("ai"):
                out.append({**({"brief": x["brief"]} if x.get("brief") else {}), "id": i, "t": t, "name": rec.get("name") or "", "at": x.get("at"), "source": x.get("source"),
                            "headline": x["headline"], "link": x.get("link")})
    return out


def merge(old, new, now):
    """-> (التقييمات كلها، المرفوض). التقييم المنشور ما بيتغيرش بعدين، عشان الدقة تتقاس عليه."""
    keep = {i: r for i, r in old.items() if (now - when(r["at"])).days <= KEEP_DAYS}
    bad = []
    for r in new:
        p = problem(r)
        if p:
            bad.append((r.get("id") if isinstance(r, dict) else None, p))
        else:
            keep.setdefault(r["id"], r)
    return keep, bad


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=("todo", "merge", "check"))
    ap.add_argument("--news", nargs="+", default=["data/news.json"])
    ap.add_argument("--ratings", default="news_ratings.json")
    ap.add_argument("--add")
    a = ap.parse_args(argv)
    if a.cmd == "todo":
        rows = {}
        for p in a.news:
            with open(p, encoding="utf-8") as f:
                rows.update((x["id"], x) for x in todo(json.load(f), load(a.ratings)))
        print(json.dumps(list(rows.values()), ensure_ascii=False, indent=1))
        return 0
    if a.cmd == "check":
        with open(a.ratings, encoding="utf-8") as f:
            bad = [(r.get("id") if isinstance(r, dict) else None, problem(r)) for r in json.load(f)["ratings"] if problem(r)]
    else:
        now = dt.datetime.now(dt.timezone.utc)
        if not a.add:
            ap.error("merge needs --add")
        with open(a.add, encoding="utf-8") as f:
            new = json.load(f)
        new = new.get("ratings") if isinstance(new, dict) else new
        # وقت التقييم من ساعة الجهاز وقت الكتابة، مش من الملف
        new = [dict(r, at=now.isoformat(timespec="seconds")) if isinstance(r, dict) else r for r in new]
        rows, bad = merge(load(a.ratings), new, now)
        with open(a.ratings, "w", encoding="utf-8") as f:
            json.dump({"updated": now.isoformat(timespec="seconds"), "ratings": sorted(rows.values(), key=lambda r: (r["at"], r["id"]))},
                      f, ensure_ascii=False, indent=1)
        print(f"ratings: {len(rows)}")
    for i, p in bad:
        print(f"rejected {i}: {p}", file=sys.stderr)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
