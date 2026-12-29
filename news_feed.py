#!/usr/bin/env python3
"""خانة الأخبار: أحدث خبر لكل سهم في اللوحة، وحدث 8-K لو موجود.

المصدر الأول: instnews.net (تجميع أخبار مربوط بالتيكر، من غير مفتاح، 30 طلب/دقيقة).
المصدر الثاني: xoomar.com (إفصاحات 8-K بأرقام بنود وتسميات مقروءة، 10 طلبات/دقيقة بدون مفتاح).
مفيش خبر ≠ مفيش أحداث: السجل بيسجّل «مفيش خبر في آخر 7 أيام» بدل ما يسيب خانة فاضية.
"""
import email.utils, html, json, os, re, sys, time, urllib.parse, urllib.request
import xml.etree.ElementTree as ET_XML
import datetime as dt
from zoneinfo import ZoneInfo

import bh_session
import news_ratings

ET = ZoneInfo("America/New_York")
HERE = os.path.dirname(os.path.abspath(__file__))
SITE = os.path.join(HERE, "site")
OUT = os.path.join(HERE, "data", "news.json")
PUB = os.path.join(SITE, "data", "api", "news.json")
BOARD = "https://screenerlabs.github.io/screener/data/api/scan.json"
PREOPEN = "https://screenerlabs.github.io/screener/data/api/scan_preopen.json"
RATINGS = os.environ.get("NEWS_RATINGS") or ""      # ملف تقييمات Claude، لو الـworkflow لقاه
GAINERS = {"minGap": 10.0, "minPrice": 1, "maxPrice": 20, "max": 25}   # نفس حدود كروت Gainers في bh-playbook.js
UA = {"User-Agent": "BessHawk screener (news field)"}
YUA = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}      # نفس هيدر الـworker
DAYS = 7
# أخبار السوق كله لتاب «السوق»، مش مربوطة بسهم. المفتاح بيدخل في رقم الخبر زي التيكر
MARKET_NAMES = {"MARKET-US": "US stock market as a whole", "MARKET-EGX": "Egyptian Exchange as a whole"}
MARKET_DAYS, MARKET_MAX, BRIEF_MAX = 4, 10, 400
MARKET_URL = "https://www.instnews.net/api/news?tickers=SPY&limit=60"
# خبر بيتكلم عن السوق أو الاقتصاد نفسه بيتقدّم على التصريحات السياسية
MARKET_WORDS = re.compile(
    r"\b(stocks?|equit(y|ies)|futures|wall street|s&p|nasdaq|dow|fed|fomc|powell|rates?|inflation|cpi|pce|ppi|gdp|jobs|payrolls|jobless"
    r"|unemployment|tariffs?|yields?|treasur(y|ies)|oil|crude|opec|recession|earnings|retail sales|consumer|ism|pmi|shutdown|dollar)\b", re.I)
# المصري: خدمة RSS الرسمية لجريدة البورصة. قسم «البورصة والشركات» كله، ومن الباقي اللي عنوانه عن السوق بس.
# (Google News شغال، بس شروطه بتمنع عرض نتايجه على موقع عام)
EGX_SOURCE = "جريدة البورصة"
EGX_URLS = ("https://alborsaanews.com/category/" + urllib.parse.quote("البورصة-والشركات") + "/feed", "https://alborsaanews.com/feed/")
EGX_WORDS = re.compile(r"البورصة المصرية|بالبورصة|مؤشرات? البورصة|EGX|سعر الفائدة|أسعار الفائدة|التضخم|البنك المركزي|سعر الجنيه|الطروحات|السيولة الأجنبية", re.I)
EGX_SKIP = re.compile(r"الذهب|عيار|لـ ?[\"«“”]البورصة")         # أسعار الدهب، وحوارات «جريدة البورصة»


def log(m): print(m, flush=True)


def get_json(url, timeout=20, ua=UA):
    req = urllib.request.Request(url, headers=ua)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def in_range(px):
    return isinstance(px, (int, float)) and GAINERS["minPrice"] <= px <= GAINERS["maxPrice"]


def preopen_gainers(board, today):
    """الأسهم الطالعة 10%+ في ملف ما قبل الفتح، الأعلى الأول. ملف يوم تاني = ولا سهم."""
    made = news_ratings.when(board.get("generated_at"))
    if not made or made.astimezone(ET).date().isoformat() != today:
        return []
    out = []
    for s in board.get("stocks") or []:
        px, pc = s.get("price"), s.get("prevClose")
        if s.get("ticker") and in_range(px) and isinstance(pc, (int, float)) and pc > 0 and (px / pc - 1) * 100 >= GAINERS["minGap"]:
            out.append((px / pc, {"t": s["ticker"], "name": s.get("name") or ""}))
    return [p for _, p in sorted(out, key=lambda x: -x[0])]


def live_gainers(lists):
    """نفس اختيار كروت Gainers في الـworker (momScanRoute): طالع 10%+ دلوقتي أو فتح على فجوة 10%+، والسعر 1-20$."""
    pool = {}
    for quotes in lists:
        for q in quotes:
            t = str(q.get("symbol") or "")
            if re.fullmatch(r"[A-Z.\-]+", t) and q.get("quoteType", "EQUITY") == "EQUITY":
                pool[t] = q
    out = []
    for t, q in pool.items():
        op, pc, chg = q.get("regularMarketOpen"), q.get("regularMarketPreviousClose"), q.get("regularMarketChangePercent") or 0
        gap = (op / pc - 1) * 100 if op and pc else 0
        if in_range(q.get("regularMarketPrice")) and max(chg, gap) >= GAINERS["minGap"]:
            out.append((chg, {"t": t, "name": q.get("shortName") or q.get("longName") or ""}))
    return [p for _, p in sorted(out, key=lambda x: -x[0])]


def yahoo_lists():
    out = []
    for k in ("day_gainers", "small_cap_gainers", "most_actives", "most_active_penny_stocks"):
        try:
            d = get_json("https://query1.finance.yahoo.com/v1/finance/screener/predefined/saved?scrIds=" + k + "&count=100", ua=YUA)
            out.append(d["finance"]["result"][0].get("quotes") or [])
        except Exception as e:
            log(f"  yahoo {k}: {str(e)[:60]}")
    return out


def gainers():
    try:
        pre = get_json(PREOPEN, 30)
    except Exception:
        pre = {}                    # الملف موجود قبل الفتح بس
    out, seen = [], set()
    for p in preopen_gainers(pre, dt.datetime.now(ET).date().isoformat()) + live_gainers(yahoo_lists()):
        if p["t"] not in seen:
            seen.add(p["t"])
            out.append(p)
    return out[:GAINERS["max"]]


def yahoo_items(t, rows, now):
    """نفس فلتر أخبار كارت Gainers (dayNews في الـworker): مربوط بالسهم وعمره أقل من 4 أيام."""
    out = []
    for x in rows:
        at = x.get("providerPublishTime") or 0
        rel = x.get("relatedTickers")
        if x.get("title") and (not rel or t in rel) and now - at < 4 * 86400:
            out.append({"at": dt.datetime.fromtimestamp(at, dt.timezone.utc).isoformat(), "headline": x["title"].strip(),
                        "source": x.get("publisher") or "", "link": x.get("link") or ""})
    return out


def one_gainer(p):
    """أخبار سهم من كروت Gainers، من نفس مصدر الكارت، عشان التقييم يبقى على نفس العنوان."""
    rec = {"items": [], "count": 0, "newest": None, "note": None, "name": p["name"], "gainer": True}
    try:
        d = get_json("https://query2.finance.yahoo.com/v1/finance/search?q=" + urllib.parse.quote(p["t"]) + "&newsCount=8&quotesCount=0", ua=YUA)
        items = yahoo_items(p["t"], d.get("news") or [], time.time())
        rec.update(items=items[:3], count=len(items), newest=items[0]["at"] if items else None)
        if not items:
            rec["note"] = "no news in the last 4 days"
    except Exception as e:
        rec.update(note=f"yahoo failed: {str(e)[:60]}", failed=True)
    time.sleep(0.3)
    return rec


def picks():
    try:
        d = get_json(BOARD, 30)
    except Exception as e:
        log(f"  board unavailable: {e}")
        return []
    return [p for p in (d.get("picks") or []) if p.get("t")]


def attach_ratings(tickers, rated, old):
    """يحط تقييم Claude على الخبر بتاعه. لو ملف التقييمات مش متاح، التقييم المنشور قبل كده بيفضل."""
    before = {}
    for t, rec in [*((old or {}).get("tickers") or {}).items(), *((old or {}).get("market") or {}).items()]:
        for x in rec.get("items") or []:
            if x.get("ai"):
                before[news_ratings.news_id(t, x.get("headline"))] = x["ai"]
    k = 0
    for t, rec in tickers.items():
        for x in rec["items"]:
            i = news_ratings.news_id(t, x["headline"])
            ai = news_ratings.public(rated[i]) if i in rated else before.get(i)
            if ai:
                x["ai"] = ai
                k += 1
    return k


def fresh(iso, days=DAYS):
    try:
        t = dt.datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
    except Exception:
        return False
    return (dt.datetime.now(dt.timezone.utc) - t).days <= days


def brief(text, headline=""):
    """ملخص المصدر نفسه من غير لينكات ولا HTML. قصير أو تكرار للعنوان = مفيش ملخص."""
    x = html.unescape(re.sub(r"<[^>]*>", " ", str(text or "")))
    x = " ".join(re.sub(r"https?://\S+|www\.\S+", " ", x).split())
    x = re.sub(r"\s*See more headlines & perspectives on Google News$", "", x)
    h = re.sub(r"\W+", " ", str(headline).lower()).strip()
    if len(x) < 40 or (h and len(re.sub(r"\W+", " ", x.lower()).strip().replace(h, "")) < 40):
        return ""
    if len(x) > BRIEF_MAX or not re.search(r"[.!?…)\"'”’]$", x):      # مقطوع عندنا أو من المصدر نفسه
        return (x[:BRIEF_MAX].rsplit(" ", 1)[0] if " " in x else x) + "…"
    return x


def with_brief(item, text):
    b = brief(text, item["headline"])
    return dict(item, brief=b) if b else item


def words(title):
    return {w for w in re.findall(r"\w+", title.lower()) if len(w) > 3}


def pick_market(rows, now, match=MARKET_WORDS):
    """أخبار السوق: من غير تويتر ولا تكرار، اللي عن السوق نفسه الأول، والناتج من الأحدث للأقدم."""
    out, seen = [], []
    good = []
    for x in rows:
        at, title = news_ratings.when(x.get("published")), " ".join(str(x.get("title") or "").split())
        if not title or not at or str(x.get("source") or "").startswith("Twitter") or not -3600 <= (now - at).total_seconds() < MARKET_DAYS * 86400:
            continue
        good.append((at, title, x))
    good.sort(key=lambda g: g[0], reverse=True)
    for at, title, x in [g for g in good if match.search(g[1])] + [g for g in good if not match.search(g[1])]:
        w = words(title)
        if len(out) >= MARKET_MAX or any(w and len(w & s) / len(w | s) >= 0.5 for s in seen):
            continue
        seen.append(w)
        out.append((at, with_brief({"at": at.isoformat(), "headline": title[:240], "source": x.get("source") or "", "link": x.get("link") or ""}, x.get("summary"))))
    return [i for _, i in sorted(out, key=lambda o: o[0], reverse=True)]


def rss_rows(raw, source):
    """RSS بنفس شكل صفوف instnews. خبر من غير وقت أو لينك بيتساب."""
    out = []
    for x in ET_XML.fromstring(raw).iter("item"):
        title, link = html.unescape((x.findtext("title") or "").replace("\u200b", "")).strip(), (x.findtext("link") or "").strip()
        try:
            at = email.utils.parsedate_to_datetime(x.findtext("pubDate") or "").isoformat()
        except (TypeError, ValueError):
            continue
        text = re.sub(r"<p>\s*(المقال|The post)\s.*", "", x.findtext("description") or "", flags=re.S)
        if title and link.startswith("https://") and not EGX_SKIP.search(title):
            out.append({"title": title, "published": at, "source": source, "link": link, "summary": text})
    return out


def egx_rows():
    board, rest = (rss_rows(get_text(u), EGX_SOURCE) for u in EGX_URLS)
    have = {x["link"] for x in board}
    return board + [x for x in rest if x["link"] not in have and EGX_WORDS.search(x["title"])]


def get_text(url, timeout=20):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return r.read()


def market_news(old):
    """{MARKET-US: سجل، MARKET-EGX: سجل}، كل سوق لوحده. المصدر وقع = آخر أخبار منشورة ومعاها failed، مش «مفيش أخبار»."""
    now = dt.datetime.now(dt.timezone.utc)
    get = {"MARKET-US": lambda: pick_market(get_json(MARKET_URL).get("items") or [], now),
           "MARKET-EGX": lambda: pick_market(egx_rows(), now, EGX_WORDS)}
    out = {}
    for k, name in MARKET_NAMES.items():
        rec = out[k] = {"items": [], "name": name, "checked": bh_session.iso(dt.datetime.now(ET))}
        try:
            rec["items"] = get[k]()
        except Exception as e:
            log(f"  {k} news failed: {str(e)[:60]}")
            was = ((old or {}).get("market") or {}).get(k) or {}
            rec.update(items=[x for x in was.get("items") or [] if fresh(x.get("at"), MARKET_DAYS)], failed=True, checked=was.get("checked"))
        log(f"  {k} news: {len(rec['items'])}")
    return out


def one(t, delay):
    rec = {"items": [], "count": 0, "newest": None, "note": None}
    try:
        d = get_json("https://www.instnews.net/api/news?tickers=" + urllib.parse.quote(t) + "&limit=5")
        items = d.get("items") or []
        keep = []
        for x in items:
            pub = x.get("published") or x.get("fetched_at")
            if not fresh(pub):
                continue
            keep.append(with_brief({"at": pub, "headline": (x.get("title") or (x.get("summary") or "")[:160]).strip(),
                                    "source": x.get("source") or "", "link": x.get("link") or ""}, x.get("summary")))
        rec["items"] = keep[:3]
        rec["count"] = len(keep)
        rec["newest"] = keep[0]["at"] if keep else None
        if not keep:
            rec["note"] = f"no news in the last {DAYS} days"
    except Exception as e:
        rec.update(note=f"instnews failed: {str(e)[:60]}", failed=True)
    time.sleep(delay)
    return rec


def recover(tickers, old, again, wait=30, most=20):
    """طلب فشل ≠ مفيش خبر: محاولة تانية بعد هدنة، ولو فشلت الأخبار المنشورة قبل كده بتفضل ومعاها failed.
    أكتر من most سهم فاشل = المصدر نفسه واقع: من غير محاولة تانية، عشان الـjob ما يعدّيش وقته."""
    bad = [t for t, r in tickers.items() if r.get("failed")]
    down = len(bad) > most
    if bad and not down:
        time.sleep(wait)
    for t in bad:
        r = tickers[t] if down else again(t)
        if r.get("failed"):
            items = [x for x in (((old or {}).get("tickers") or {}).get(t) or {}).get("items") or [] if fresh(x.get("at"))]
            r.update(items=items, count=len(items), newest=items[0]["at"] if items else None)
        tickers[t] = dict(r, name=tickers[t].get("name") or "")
    return bad, [t for t in bad if tickers[t].get("failed")]


def read_old():
    try:
        with open(OUT, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save(out):
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    log(f"  wrote {OUT}")
    if os.path.isdir(SITE):
        os.makedirs(os.path.dirname(PUB), exist_ok=True)
        with open(PUB, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=1)
        log(f"  copied to {PUB}")


def market_only():
    """بره مواعيد الأسهم (الصبح والويك إند): أخبار السوق بس، وأخبار الأسهم ووقتها زي ما هم."""
    out = read_old()
    if not out.get("tickers"):
        return 0
    market = market_news(out)
    attach_ratings(market, news_ratings.load(RATINGS), out)
    out["market"] = market
    save(out)
    return 0


def main():
    lim = int(os.environ.get("NEWS_LIMIT") or 0)
    ps = picks()
    if lim:
        ps = ps[:lim]
    log(f"  picks: {len(ps)}")
    gs = gainers()
    log(f"  gainers: {len(gs)}")
    if not ps and not gs:
        return 0
    delay = 2.1  # 30 طلب في الدقيقة
    out = {"generated_at": bh_session.iso(dt.datetime.now(ET)), "dataSession": bh_session.block("US", *bh_session.current("US")),
           "updated": dt.datetime.now(ET).isoformat(), "days": DAYS,
           "sources": {"headlines": "instnews.net", "gainers": "Yahoo Finance", "egxMarket": "alborsaanews.com", "filings": "xoomar.com (8-K)"},
           "note": ("newest item only, with its time and source. An empty entry means the source returned nothing in the window, "
                    "not that nothing happened."),
           "tickers": {}}
    for i, p in enumerate(ps, 1):
        t = str(p["t"]).upper()
        out["tickers"][t] = dict(one(t, delay), name=p.get("name") or "")
        if i % 15 == 0:
            log(f"  {i}/{len(ps)}")
    old = read_old()
    bad, still = recover(out["tickers"], old, lambda t: one(t, delay * 2))
    if bad:
        log(f"  source failed for {len(bad)}, still failed after a retry: {', '.join(still) or 'none'}")
    for g in gs:
        rec = one_gainer(g)
        had = out["tickers"].get(g["t"])
        if had:                     # السهم في اللوحة وفي Gainers: خبر الكارتين الاتنين
            rec["items"] += [x for x in had["items"] if x["headline"] not in {y["headline"] for y in rec["items"]}]
            rec["count"] = len(rec["items"])
        out["tickers"][g["t"]] = rec
    got = sum(1 for v in out["tickers"].values() if v["count"])
    log(f"  tickers with news: {got} of {len(out['tickers'])}")
    out["market"] = market_news(old)
    rated = news_ratings.load(RATINGS)
    log(f"  items with a Claude rating: {attach_ratings(out['tickers'], rated, old) + attach_ratings(out['market'], rated, old)}")
    save(out)
    return 0


def gainers_only(path):
    """لتشغيل Claude: عناوين Gainers دلوقتي على طول، من غير ما يستنى تحديث الأخبار الجاي."""
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"tickers": {g["t"]: one_gainer(g) for g in gainers()}}, f, ensure_ascii=False, indent=1)
    return 0


if __name__ == "__main__":
    if sys.argv[1:] == ["--market"]:
        sys.exit(market_only())
    sys.exit(gainers_only(sys.argv[2]) if sys.argv[1:2] == ["--gainers"] and len(sys.argv) == 3 else main())
