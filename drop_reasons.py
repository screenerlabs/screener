#!/usr/bin/env python3
"""ليه السهم نزل من قمته: ملف صغير لكل سهم، والصفحة بتعرضه جوه تفاصيل الكارت في كل المودات.

القمة = أعلى سعر في آخر 52 أسبوع من الشموع اليومية. بعدها بناخد أكبر أيام نزول من القمة لآخر إقفال،
ولكل يوم بندوّر على سبب له مصدر:
  - الأمريكي: إفصاحات SEC اللي السوق اتداول عليها اليوم ده (8-K و6-K بعنوان البيان نفسه، ونشرات بيع الأسهم)،
    وأخبار data/news.json اللي بتتجمع هنا من يوم ليوم، وأخبار instnews لآخر أسبوع
  - المصري: أرشيف سنة من عناوين جريدة البورصة اللي فيها اسم الشركة
  - السوقين: السوق كله نزل اليوم ده؟ وأسهم نفس النشاط نزلت؟ وتوزيع أرباح؟
مفيش سبب بمصدر = اليوم بينزل من غير سبب، والصفحة بتقول كده. ارتباط في التوقيت بس، مش إثبات.

usage: drop_reasons.py OUT_DIR [--us] [--egx] [--movers] [--only T1,T2]
OUT_DIR نسخة من فرع drop-data: us/T.json وegx/T.json للصفحة، وcache/ للشغل نفسه.
"""
import concurrent.futures as cf
import datetime as dt
import html
import json
import os
import re
import statistics
import sys
import time
import urllib.parse
from zoneinfo import ZoneInfo

import delist_feed as D
import news_feed as N

LIVE = "https://screenerlabs.github.io/screener/data/api/"
CHART = "https://query{}.finance.yahoo.com/v8/finance/chart/{}?range=1y&interval=1d&events=div%2Csplit"
WP = "https://alborsaanews.com/wp-json/wp/v2/posts?categories=10&per_page=100&_fields=date,link,title"
MK = {"us": {"tz": ZoneInfo("America/New_York"), "close": 16 * 60, "day": -4.0, "mkt": -1.5},
      "egx": {"tz": ZoneInfo("Africa/Cairo"), "close": 14 * 60 + 30, "day": -3.0, "mkt": -1.2}}
PEER_DROP, PEER_MIN = -3.0, 5
MAX_DAYS, MAX_WHY, NEAR, RECENT = 5, 3, -5.0, 5
MAX_DOCS, DOC_SECONDS, DOC_BYTES = 6000, 900, 600_000
KEEP_NEWS = 370
CACHE_V = 1

ITEMS = (("1.03", "bankruptcy"), ("3.01", "delist"), ("4.02", "restate"), ("2.02", "earnings"), ("3.02", "offering"), ("2.06", "impair"),
         ("2.05", "restruct"), ("2.01", "deal"), ("5.02", "mgmt"), ("2.03", "debt"), ("1.02", "ended"), ("1.01", "agreement"), ("8.01", "filing"), ("7.01", "filing"))
MOVE = re.compile(r"\b(shares?|stock)\b.{0,40}\b(drop|fall|fell|slid|slide|sink|sank|plunge|tumbl|plummet|declin|down|lower|crash|div(?:e|ing))|\bwhy\b.{0,60}\b(down|falling|dropping|lower)\b|(سهم|أسهم).{0,40}(يتراجع|تتراجع|يهبط|تهبط|ينخفض|تنخفض|يفقد|تراجع|هبوط)", re.I)
RISE = re.compile(r"\b(shares?|stock)\b.{0,40}\b(jump|soar|surg|ris(?:e|ing)|rally|rallies|climb|gain|up\b|higher|spik|skyrocket|pop)|(سهم|أسهم).{0,40}(يقفز|تقفز|يرتفع|ترتفع|يصعد|تصعد|صعود|ارتفاع)", re.I)      # خبر بيحكي عن طلوع مش سبب نزول
LISTS = re.compile(r"\b(stocks (moving|to watch|making)|biggest movers|movers|top (gainers|losers)|\d+ stocks|premarket|pre-market session|52-week)\b", re.I)
EG_FALL = re.compile(r"تراجع|يتراجع|تتراجع|هبوط|يهبط|تهبط|خسائر|يخسر|تخسر|نزيف|انخفاض|ينخفض|تنخفض|يفقد|تفقد")
EG_KIND = (("capital", re.compile(r"زيادة رأس ?(?:ال)?مال|حقوق (?:ال)?اكتتاب|أسهم مجانية|تجزئة|خفض رأس")), ("earnings", re.compile(r"(أرباح|خسائر|إيرادات|مبيعات|نتائج).{0,60}(الربع|النصف|أشهر|شهور|العام المالي|خلال|20\d\d)")),
           ("dividend", re.compile(r"توزيع(?:ات)?\b|كوبون")), ("deal", re.compile(r"استحواذ|تستحوذ|اندماج|تخارج")), ("mgmt", re.compile(r"استقالة|رئيس(?:ا|ًا) (?:تنفيذي|لمجلس)|تشكيل مجلس")))
HEAD = re.compile(r"\b(announc\w*|report\w*|pric(?:es|ed|ing)|complet\w*|clos(?:es|ed|ing)|enter\w*|provid\w*|appoint\w*|receiv\w*|commenc\w*|launch\w*|sign\w*|updat\w*|results|agree\w*|offering|acqui\w*|names|declares|files|terminat\w*|withdraw\w*|resign\w*|transition\w*|regain\w*|guidance)\b", re.I)


def log(m):
    print(m, flush=True)


def load(path, empty=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {} if empty is None else empty


def save(path, doc):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    os.replace(path + ".tmp", path)


# ---------- الشموع ----------
def bars_of(result, tz, now):
    """[(يوم, أعلى, إقفال)] للجلسات اللي خلصت بس، والتوزيعات {يوم: مبلغ}، وأعلى 52 أسبوع عند Yahoo."""
    meta, q = result.get("meta") or {}, ((result.get("indicators") or {}).get("quote") or [{}])[0]
    day = lambda ts: dt.datetime.fromtimestamp(ts, tz).date().isoformat()
    out = {}
    for ts, h, c in zip(result.get("timestamp") or [], q.get("high") or [], q.get("close") or []):
        if c and h and c > 0:
            out[day(ts)] = (max(h, c), c)
    at, px, hi = meta.get("regularMarketTime"), meta.get("regularMarketPrice"), meta.get("regularMarketDayHigh")
    if at and px and out and day(at) > max(out):
        out[day(at)] = (max(hi or px, px), px)
    div = {day(int(v["date"])): v["amount"] for v in ((result.get("events") or {}).get("dividends") or {}).values() if v.get("amount")}
    return [(d, *v) for d, v in sorted(out.items())], div, meta.get("fiftyTwoWeekHigh")


def finished(bars, mk, now):
    """جلسة لسه شغالة مش بتتحسب: الصفحة بتقول حركة النهارده من الكارت نفسه."""
    loc = now.astimezone(MK[mk]["tz"])
    done = loc.date().isoformat() if loc.hour * 60 + loc.minute >= MK[mk]["close"] + 10 else (loc.date() - dt.timedelta(days=1)).isoformat()
    return [b for b in bars if b[0] <= done]


def chart(sym, mk, now):
    for k in (1, 2, 1):
        try:
            r = N.get_json(CHART.format(k, urllib.parse.quote(sym)), 20, ua=N.YUA)["chart"]["result"][0]
            return bars_of(r, MK[mk]["tz"], now)
        except Exception as e:
            err = e
            if "404" in str(e):
                break
            time.sleep(1.5)
    log(f"  bars {sym}: {str(err)[:60]}")
    return [], {}, None


def charts(syms, mk, now, suffix=""):
    out = {}
    with cf.ThreadPoolExecutor(8) as ex:
        for t, r in zip(syms, ex.map(lambda t: chart(t + suffix, mk, now), syms)):
            if len(r[0]) >= 2:
                out[t] = r
    return out


def peak_at(bars):
    return max(range(len(bars)), key=lambda i: bars[i][1])


def moves(bars):
    return {bars[i][0]: (bars[i][2] / bars[i - 1][2] - 1) * 100 for i in range(1, len(bars))}


def big_days(bars, i, limit):
    """أكبر أيام نزول من يوم القمة لآخر إقفال، بترتيب الزمن."""
    mv = moves(bars)
    days = sorted((mv[b[0]], b[0]) for b in bars[max(i, 1):] if mv[b[0]] <= limit)
    top = days[:MAX_DAYS]
    new = [x for x in days[MAX_DAYS:] if x[1] >= bars[-min(RECENT, len(bars))][0]]      # نزول قريب مش من أكبر 5: لازم يبان برضه
    return [(d, c) for c, d in sorted(top + sorted(new, key=lambda x: x[1])[-1:], key=lambda x: x[1])], {d for _, d in top}


def since(bars, day):
    """حركة الإقفال من اليوم ده لآخر جلسة. السهم لازم يكون كان بيتداول وقتها."""
    base = [b for b in bars if b[0] <= day]
    return (bars[-1][2] / base[-1][2] - 1) * 100 if base and base[-1][0] >= (dt.date.fromisoformat(day) - dt.timedelta(days=7)).isoformat() else None


def session_of(at, sessions, mk, move=False):
    """الجلسة اللي اتداولت على الخبر: نزل قبل الإقفال = نفس اليوم، وبعده = اللي بعدها.
    خبر بيحكي عن الحركة نفسها («السهم بيتراجع») = جلسة يومه، حتى لو نزل بالليل."""
    loc = at.astimezone(MK[mk]["tz"])
    d = loc.date().isoformat()
    if move:
        past = [s for s in sessions if s <= d]
        return past[-1] if past else None
    if d in sessions and loc.hour * 60 + loc.minute < MK[mk]["close"]:
        return d
    return next((s for s in sessions if s > d), None)


# ---------- إفصاحات SEC ----------
def when(s):
    try:
        t = dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
        return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)
    except ValueError:
        return None


def rows_of(rec, floor):
    out, g = [], lambda k, i: (rec.get(k) or [])[i] if i < len(rec.get(k) or []) else ""
    for i, form in enumerate(rec.get("form") or []):
        if (g("filingDate", i) or "") < floor:
            continue
        f = str(form).upper()
        if f in ("8-K", "6-K", "10-Q", "10-K", "20-F", "NT 10-K", "NT 10-Q") or re.fullmatch(r"424B[13457]", f):
            out.append({"f": f, "d": g("filingDate", i), "at": g("acceptanceDateTime", i), "on": g("reportDate", i), "it": g("items", i) or "", "acc": g("accessionNumber", i)})
    return out


def item_kind(f, items):
    if f.startswith("424B"):
        return "offering"
    if f.startswith("NT"):
        return "late"
    if f in ("10-Q", "10-K", "20-F"):
        return "report"
    return next((k for i, k in ITEMS if i in items), "filing")


def filing_day(r, sessions):
    """8-K ممكن يتقدم بعد الحدث بكام يوم: لو يوم الحدث المكتوب جلسة واتقدم بعدها، يبقى يوم الحدث."""
    at = when(r["at"])
    day = session_of(at, sessions, "us") if at else r["d"] if r["d"] in sessions else None
    return {day, r["on"]} if r["f"] == "8-K" and r["on"] in sessions and day and r["on"] < day else {day}


def lines_of(doc):
    doc = re.sub(r"(?is)<(script|style|head|ix:header)\b.*?</\1>", " ", doc)
    doc = re.sub(r"(?i)<(/?(p|div|tr|h\d|li|table)\b[^>]*|br\s*/?)>", "\n", doc)
    doc = html.unescape(re.sub(r"<[^>]+>", " ", doc))
    return [x for x in (re.sub(r"\s+", " ", v).strip() for v in doc.split("\n")) if x]


def headline(raw):
    """عنوان البيان الصحفي المرفق (EX-99) زي ما الشركة كتبته. مفيش عنوان واضح = فاضي."""
    for m in re.finditer(r"(?is)<TYPE>EX-99[^\n<]*(.*?)(?=<TYPE>|\Z)", raw):
        got = lines_of(re.sub(r"(?is)^.*?<TEXT>", "", m.group(1), count=1))[:45]
        for i, x in enumerate(got):
            if re.search(r"^(exhibit|press release|for immediate|contact|source)\b|forward-looking|auditor|@|https?:|www\.", x, re.I) or not 25 <= len(x) <= 260 or not HEAD.search(x):
                continue
            if re.search(r"\((nasdaq|nyse|nyse american|otc\w*)\b|/\s*(PRNewswire|GLOBE NEWSWIRE|Business Wire)|–{1,2} .*\bannounced\b|\b(today|we|our)\b", x, re.I):
                break                      # وصلنا لنص البيان نفسه: مفيش عنوان قبله
            nxt = got[i + 1] if i + 1 < len(got) else ""
            if len(x) < 90 and re.search(r"(\b(of|and|the|for|to|in|with|its|a|on|by)|,)$", x, re.I) and len(nxt) < 140:
                x = f"{x} {nxt}"           # عنوان على سطرين
            return x.strip(" *•-–")
    return ""


def offer_type(raw):
    """نشرة 424B: أسهم ولا سندات؟ من صفحة الغلاف بس."""
    cover = " ".join(lines_of(re.sub(r"(?is)^.*?<TEXT>", "", raw, count=1)))[:5000]
    stock = re.search(r"\b(shares? of (?:our |the |its )?(?:class \w )?(?:common stock|ordinary shares)|common stock|ordinary shares|common shares|american depositary shares|warrants)\b", cover, re.I)
    debt = re.search(r"\b(notes? due|senior notes|subordinated notes|debentures|bonds due|depositary shares each representing.{0,40}preferred)\b", cover, re.I)
    if debt and (not stock or debt.start() < stock.start()):
        return "debt"
    if not stock:
        return None
    # أسهم بيبيعها مساهمين حاليين مش الشركة نفسها
    return "holders" if re.search(r"\bselling (stock|share|security)\s?holders?\b", cover[:2500], re.I) and not re.search(r"\bwe are offering\b", cover, re.I) else "equity"


def read_docs(jobs, cache, get):
    """jobs: [(cik, صف)] بترتيب الأهمية. اللي اتقرا قبل كده ما بيتقراش تاني، واللي ما لحقناهوش بيكمل الرن الجاي."""
    todo = [j for j in {j[1]["acc"]: j for j in jobs}.values() if (cache.get(j[1]["acc"]) or {}).get("v") != CACHE_V][:MAX_DOCS]
    end, left = time.monotonic() + DOC_SECONDS, 0

    def one(job):
        cik, r = job
        if time.monotonic() > end:
            return None
        try:
            raw = get(f"https://www.sec.gov/Archives/edgar/data/{cik}/{r['acc'].replace('-', '')}/{r['acc']}.txt")
        except Exception:
            return None
        return r["acc"], {"v": CACHE_V, "d": r["d"], "o": offer_type(raw)} if r["f"].startswith("424B") else {"v": CACHE_V, "d": r["d"], "h": headline(raw)[:240]}
    with cf.ThreadPoolExecutor(6) as ex:
        for got in ex.map(one, todo):
            if got:
                cache[got[0]] = got[1]
            else:
                left += 1
    log(f"  SEC texts: read {len(todo) - left}, left for the next run {left}")


def sec_text(url):
    """زي delist_feed.sec_get، بس لحد DOC_BYTES: ملف الإفصاح الكامل ممكن يبقى 50 ميجا."""
    for k in range(3):
        D.PACE.wait()
        try:
            req = D.urllib.request.Request(url, headers={"User-Agent": D.SEC_UA, "Accept-Encoding": "identity"})
            with D.urllib.request.urlopen(req, timeout=25) as r:
                return r.read(DOC_BYTES).decode("utf-8", "replace")
        except Exception:
            if k == 2:
                raise
            time.sleep(1.5 * (k + 1))


# ---------- الأخبار ----------
def about(title, t, name):
    w = next((w for w in re.split(r"[\s,.]+", name or "") if len(w) > 2 and w.lower() not in ("the", "inc", "corp")), "")
    pats = [re.escape(x) for x in (t if len(t) > 1 else "", w) if x]
    return bool(pats) and bool(re.search(rf"(?<![A-Za-z0-9])({'|'.join(pats)})(?![A-Za-z0-9])", title, re.I if len(t) > 3 else 0))


def keep_news(store, feed, floor):
    """أخبار news.json بتتجمع هنا: المصدر بيدّي أسبوع بس، والنزول من القمة ممكن يبقى من شهور."""
    for t, v in (feed.get("tickers") or {}).items():
        add_news(store, t, [(x.get("at"), x.get("headline"), x.get("source"), x.get("link")) for x in v.get("items") or [] if (x.get("ai") or {}).get("about") != "other"])
        for r in v.get("sec") or []:        # بيع الإدارة: news_feed قرا نموذج 4 نفسه
            if str(r.get("form")).startswith("4") and r.get("side") == "sell" and (r.get("usd") or 0) >= 1e6:
                add_news(store, t, [(r.get("at") or r.get("filed"), f"insider:{round(r['usd'])}:{r.get('who') or ''}", "SEC Form 4", r.get("url"))])
    for t in list(store):
        store[t] = [x for x in store[t] if str(x[0]) >= floor]
        if not store[t]:
            del store[t]


def add_news(store, t, rows):
    have = {x[3] or x[1] for x in store.get(t, [])}
    for at, title, src, link in rows:
        if at and title and (link or title) not in have:
            store.setdefault(t, []).append([at, str(title)[:240], src or "", link or ""])
            have.add(link or title)


def week_news(store, tickers):
    """آخر أسبوع من instnews للأسهم اللي نزلت الأسبوع ده. 30 طلب في الدقيقة من غير مفتاح."""
    for i in range(0, min(len(tickers), 300), 6):
        part = tickers[i:i + 6]
        try:
            d = N.get_json("https://www.instnews.net/api/news?limit=50&tickers=" + urllib.parse.quote(",".join(part)), 20)
            for x in d.get("items") or []:
                if x.get("target_asset") in part:
                    add_news(store, x["target_asset"], [(x.get("published"), x.get("title"), x.get("source"), x.get("link"))])
        except Exception as e:
            log(f"  instnews {part[0]}..: {str(e)[:60]}")
        time.sleep(2.2)


def eg_archive(posts, today):
    """عناوين قسم «البورصة والشركات» لسنة. أول مرة حوالي 40 صفحة، وبعدها الجديد بس. النقص بيتعوض الرن الجاي."""
    floor = (today - dt.timedelta(days=KEEP_NEWS)).isoformat()
    done = False
    keep = {p[1]: p for p in posts.get("rows") or [] if p[0][:10] >= floor}
    after = posts.get("through") or floor + "T00:00:00"
    try:
        for page in range(1, 60):
            for k in range(3):
                try:
                    rows = json.loads(N.get_text(f"{WP}&order=asc&after={after}&page={page}", 30))
                    break
                except Exception as e:
                    if "400" in str(e):       # بعد آخر صفحة
                        rows = []
                        break
                    if k == 2:
                        raise
                    time.sleep((60 if "429" in str(e) else 6) * (k + 1))
            for r in rows:
                keep[r["link"]] = [r["date"], r["link"], html.unescape(re.sub(r"<[^>]+>", "", r["title"]["rendered"]))]
            if len(rows) < 100:
                done = True
                break
            time.sleep(5)
    except Exception as e:
        log(f"::warning::أرشيف جريدة البورصة ما كملش: {str(e)[:80]}")
    rows = sorted(keep.values())
    return {"rows": rows, "through": rows[-1][0] if rows else None, "done": done}      # done: الأرشيف واصل لحد النهارده


# ---------- التجميع ----------
def r1(x):
    return None if x is None else round(x, 1)


def build(t, bars, div, hi52, mk, ctx):
    """ملف سهم واحد. ctx: السوق، والنشاط، والأسباب المؤرخة {يوم: [سبب]}."""
    i = peak_at(bars)
    peak, last = bars[i], bars[-1]
    pct = (last[2] / peak[1] - 1) * 100
    out = {"t": t, "at": ctx["at"], "peak": {"d": peak[0], "p": round(peak[1], 4), "c": round(peak[2], 4)}, "last": {"d": last[0], "p": round(last[2], 4)}, "pct": r1(pct),
           "from": bars[0][0], "read": ctx["read"], "mkt": r1(since(ctx["market"], peak[0])) if mk == "us" else r1(ctx["median"](peak[0], t)), "days": []}
    if hi52 and abs(peak[1] / hi52 - 1) > .03:      # مصدرين مختلفين على القمة: ما نشرحش نزول مش متأكدين منه
        out["bad"] = round(hi52, 4)
        return out
    paid = sum(v for d, v in div.items() if d > peak[0])
    if paid >= .03 * peak[1]:                       # توزيعات كبيرة: السعر بينزل بقيمتها والمساهم بياخدها كاش
        out["divs"] = round(paid, 4)
    p = ctx["peers"](t, peak[0])
    if p:
        out["peers"] = p
    if ctx.get("offers"):
        off = [o for o in ctx["offers"] if o["d"] >= peak[0]]
        if off:
            out["offers"] = {"n": len(off), "d": off[0]["d"], "u": off[0]["u"]}
    if pct > NEAR:
        return out
    mv = moves(bars)
    days, top = big_days(bars, i, MK[mk]["day"])
    for d, c in days:
        day = {"d": d, "c": r1(c), "w": []}
        if d not in top:
            day["new"] = 1
        m, q = ctx["mday"](d), ctx["pday"](t, d)
        if m is not None and m <= MK[mk]["mkt"]:
            day["m"] = r1(m)
        if q is not None and q <= PEER_DROP:
            day["p"] = r1(q)
        prev = bars[[b[0] for b in bars].index(d) - 1][2]
        if div.get(d) and div[d] / prev >= .02:
            day["w"].append({"k": "dividend", "t": str(round(div[d], 4)), "s": "Yahoo Finance"})
        seen = set()
        for w in sorted(ctx["why"].get(d, []), key=lambda w: w["o"]):
            if w.get("t") in seen and w.get("t"):
                continue
            seen.add(w.get("t"))
            day["w"].append({k: v for k, v in w.items() if k != "o" and v})
        day["w"] = day["w"][:MAX_WHY]
        out["days"].append(day)
    if out["days"]:
        left = 1.0
        for d in top:
            left *= 1 + mv[d] / 100
        out["sum"] = r1((left - 1) * 100)
    return out


def capital_since(why, day):
    """زيادة رأس مال أو أسهم مجانية بعد القمة: سعر السهم بيتعدّل، فجزء من النزول ممكن ما يبقاش خسارة. أحدث خبر."""
    got = sorted((w for d, v in why.items() if d and d > day for w in v if w["k"] == "capital"), key=lambda w: w["at"])
    return {k: v for k, v in got[-1].items() if k != "o"} if got else None


def groups(all_bars, key):
    """أسهم نفس النشاط: الوسيط من غير السهم نفسه، ولازم 5 أسهم على الأقل."""
    by, mv = {}, {t: moves(b) for t, b in all_bars.items()}
    for t in all_bars:
        if key.get(t):
            by.setdefault(key[t], []).append(t)
    others = lambda t: [x for x in by.get(key.get(t), []) if x != t]

    def period(t, day):
        v = [x for x in (since(all_bars[o], day) for o in others(t)) if x is not None]
        return {"n": len(v), "c": r1(statistics.median(v))} if len(v) >= PEER_MIN else None

    def one(t, d):
        v = [mv[o][d] for o in others(t) if d in mv[o]]
        return statistics.median(v) if len(v) >= PEER_MIN else None
    return period, one


def run_us(out, now, only=None, movers=False):
    at, floor = now.strftime("%Y-%m-%dT%H:%M:%SZ"), (now.date() - dt.timedelta(days=KEEP_NEWS)).isoformat()
    cache = load(os.path.join(out, "cache", "us.json"))
    docs, news, sic = cache.setdefault("docs", {}), cache.setdefault("news", {}), cache.setdefault("sic", {})
    for a in [a for a, v in docs.items() if v.get("d", "") < floor]:
        del docs[a]
    keep_news(news, load(N.OUT), floor)
    names, board = {}, []
    for s in N.get_json(LIVE + "scan.json", 40).get("stocks") or []:
        names[s["ticker"]] = s.get("name") or ""
        board.append(s["ticker"])
    live = []
    for q in (x for rows in N.yahoo_lists() for x in rows):
        t = str(q.get("symbol") or "")
        if re.fullmatch(r"[A-Z.\-]+", t) and q.get("quoteType", "EQUITY") == "EQUITY":
            names.setdefault(t, q.get("shortName") or "")
            live.append(t)
    if movers:                              # وقت الجلسة: الأسهم المتحركة اللي مالهاش ملف من آخر إقفال
        want = [t for t in dict.fromkeys(live) if not os.path.exists(os.path.join(out, "us", t + ".json"))]
    else:
        seen = [f[:-5] for f in (os.listdir(os.path.join(out, "us")) if os.path.isdir(os.path.join(out, "us")) else [])]
        want = list(dict.fromkeys(live + board + seen))
    want = [t for t in want if not only or t in only] if not only else list(only)
    if not want:
        log("  us: nothing new")
        return 0
    got = charts(want + ["SPY"], "us", now)
    if "SPY" not in got:
        raise RuntimeError("no SPY bars")
    bars = {t: b for t, r in got.items() for b in [finished(r[0], "us", now)] if len(b) >= 2}
    spy = bars.pop("SPY")
    sessions, mday = [b[0] for b in spy], moves(spy)
    log(f"  us: bars for {len(bars)}/{len(want)}")
    ciks = {v["ticker"].upper(): v["cik_str"] for v in json.loads(D.sec_get("https://www.sec.gov/files/company_tickers.json")).values()}
    fall = {t: big_days(b, peak_at(b), MK["us"]["day"])[0] if b[-1][2] / b[peak_at(b)][1] - 1 <= NEAR / 100 else [] for t, b in bars.items()}

    def filings(t):
        cik = ciks.get(t) or ciks.get(t.replace(".", "-"))
        if not cik:
            return None
        try:
            j = json.loads(D.sec_get(f"https://data.sec.gov/submissions/CIK{int(cik):010d}.json"))
            sic[t] = j.get("sic") or ""
            return cik, rows_of(j["filings"]["recent"], bars[t][peak_at(bars[t])][0])
        except Exception:
            return None
    with cf.ThreadPoolExecutor(6) as ex:
        subs = dict(zip(bars, ex.map(filings, bars)))
    jobs, offers = [], {}
    for t in bars:
        if not subs[t]:
            continue
        cik, rows = subs[t]
        days = {d for d, _ in fall[t]}
        for r in rows:
            r["days"] = filing_day(r, sessions) & days
            if r["f"] in ("8-K", "6-K") and r["days"]:
                jobs.append((cik, r))
        offers[t] = [r for r in rows if r["f"].startswith("424B")][:6]
        jobs += [(cik, r) for r in offers[t]]
    read_docs(jobs, docs, sec_text)
    recent = (now.date() - dt.timedelta(days=8)).isoformat()
    week_news(news, [t for t in bars if any(d >= recent for d, _ in fall[t])])
    link = lambda cik, acc: f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace('-', '')}/{acc}-index.htm"
    period, pday = groups(bars, sic)
    n = 0
    for t, b in bars.items():
        why, off = {}, []
        for r in (subs[t][1] if subs[t] else []):
            doc, kind = docs.get(r["acc"]) or {}, item_kind(r["f"], r["it"])
            if kind == "offering" and r["f"].startswith("424B"):
                if doc.get("o") not in (("equity", "holders") if re.search(r"[145]$", r["f"]) else ("holders",)):      # B3 وB7 ممكن يبقوا أسهم اندماج
                    continue
                kind = "offering" if doc["o"] == "equity" else "holders"
                if kind == "offering":
                    off.append({"d": r["d"], "u": link(subs[t][0], r["acc"])})
            for d in r.get("days") or ():
                why.setdefault(d, []).append({"k": kind, "t": doc.get("h") or "", "u": link(subs[t][0], r["acc"]), "s": "SEC " + r["f"], "at": r["at"],
                                              "o": 1 if doc.get("h") or kind == "offering" else 3 if kind not in ("filing", "report") else 4})
        for a, title, src, url in news.get(t, []):
            w = when(a)
            if w and title.startswith("insider:"):
                _, usd, who = title.split(":", 2)
                why.setdefault(session_of(w, sessions, "us"), []).append({"k": "insider", "usd": int(usd), "t": who, "u": url, "s": src, "at": a, "o": 1})
                continue
            if not w or LISTS.search(title) or RISE.search(title) or not about(title, t, names.get(t)):
                continue
            mvt = bool(MOVE.search(title))
            d = session_of(w, sessions, "us", mvt)
            why.setdefault(d, []).append({"k": "news", "t": title, "u": url, "s": src, "at": a, "o": 0 if mvt else 2})
        doc = build(t, b, got[t][1], got[t][2], "us", {"at": at, "read": bool(subs[t]), "market": spy, "peers": period, "mday": mday.get, "pday": pday, "why": why, "offers": off})
        doc["news"] = min((x[0][:10] for v in news.values() for x in v), default=None)
        save(os.path.join(out, "us", t + ".json"), doc)
        n += 1
    save(os.path.join(out, "cache", "us.json"), cache)
    found = [bool(x["w"] or x.get("m") or x.get("p")) for t in bars for x in load(os.path.join(out, "us", t + ".json"))["days"]]
    log(f"  us: wrote {n} · SEC unread {sum(not v for v in subs.values())} · big drop days {len(found)}, with something found {sum(found)}")
    return n


def unsplit(bars):
    """البورصة المصرية ليها حد نزول 20% في اليوم: أكتر من كده بين جلستين = أسهم مجانية أو تجزئة، مش خسارة."""
    k = 1.0
    out = []
    for i in range(len(bars) - 1, -1, -1):
        d, h, c = bars[i]
        out.append((d, h * k, c * k))
        if i and bars[i][2] / bars[i - 1][2] < .78:
            k *= bars[i][2] / bars[i - 1][2]
    return out[::-1]


def run_egx(out, now, only=None):
    at = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    rows = {s["ticker"]: s for f in ("egx/others.json", "egx/scan.json") for s in N.get_json(LIVE + f, 40).get("stocks") or []}
    posts = eg_archive(load(os.path.join(out, "cache", "egx-news.json")), now.date())
    save(os.path.join(out, "cache", "egx-news.json"), posts)
    names = D.egx_names()
    sector, tv = {}, {}
    try:
        body = json.dumps({"columns": ["name", "industry", "price_52_week_high", "price_52_week_high_date"], "range": [0, 500]}).encode()
        req = D.urllib.request.Request(D.TV, data=body, headers={"User-Agent": "Mozilla/5.0", "Content-Type": "application/json"})
        with D.urllib.request.urlopen(req, timeout=25) as r:
            tv = {x["d"][0]: x["d"] for x in json.loads(r.read())["data"]}
            sector = {t: x[1] for t, x in tv.items()}
    except Exception as e:
        log(f"  egx sectors: {str(e)[:60]}")
    got = charts(list(rows), "egx", now, ".CA")
    bars = {}
    for t, r in got.items():
        b, s = finished(r[0], "egx", now), rows[t]
        px, d = s.get("price"), str(s.get("priceDate") or "")
        if b and px and d > b[-1][0] and len(finished([(d, 0, 0)], "egx", now)):       # Yahoo بيتأخر يوم: آخر إقفال من اللوحة نفسها
            b = b + [(d, max(s.get("dayHigh") or px, px), px)]
        if len(b) >= 2 and b[-1][0] >= (now.date() - dt.timedelta(days=12)).isoformat():
            bars[t] = unsplit(b)
    sessions = sorted({b[0] for v in bars.values() for b in v})
    sessions = [d for d in sessions if sum(d in m for m in [{b[0] for b in v} for v in list(bars.values())[:40]]) >= 8]
    mv = {t: moves(b) for t, b in bars.items()}
    mday = {d: statistics.median(v) for d in sessions for v in [[m[d] for m in mv.values() if d in m]] if len(v) >= 30}

    def median(day, t):
        v = [x for x in (since(b, day) for o, b in bars.items() if o != t) if x is not None]
        return statistics.median(v) if len(v) >= 30 else None
    why, market = {}, {}
    for a, url, title in posts["rows"]:
        if RISE.search(title):
            continue
        w = dt.datetime.fromisoformat(a).replace(tzinfo=MK["egx"]["tz"])
        move = bool(EG_FALL.search(title))
        d = session_of(w, sessions, "egx", move)
        t = D.egx_match(title, names)
        if t:
            why.setdefault(t, {}).setdefault(d, []).append({"k": next((k for k, rx in EG_KIND if rx.search(title)), "news"), "t": title[:240], "u": url, "s": N.EGX_SOURCE, "at": w.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "o": 1})
        elif move and re.search(r"البورصة|مؤشر|EGX", title, re.I) and not N.EGX_SKIP.search(title):
            market[d] = {"k": "market", "t": title[:240], "u": url, "s": N.EGX_SOURCE, "at": w.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "o": 5}
    period, pday = groups(bars, sector)
    n = 0
    for t, b in bars.items():
        if only and t not in only:
            continue
        mine = {d: list(v) for d, v in (why.get(t) or {}).items()}
        for d, m in market.items():
            if d and (mday.get(d) or 0) <= MK["egx"]["mkt"]:
                mine.setdefault(d, []).append(m)
        doc = build(t, b, got[t][1], rows[t].get("week52High"), "egx", {"at": at, "read": t in names and posts["done"], "median": median, "peers": period, "mday": mday.get, "pday": pday, "why": mine})
        doc["cap"] = capital_since(why.get(t) or {}, doc["peak"]["d"])
        save(os.path.join(out, "egx", t + ".json"), doc)
        n += 1
    for t, s in rows.items():               # من غير شموع عند Yahoo: القمة وتاريخها من TradingView، وأخبار الشركة من غير ربط بأيام
        px, x = s.get("price"), tv.get(t) or [None] * 4
        if t in bars or not px or not x[2] or not x[3] or (only and t not in only):
            continue
        d = dt.datetime.fromtimestamp(x[3], MK["egx"]["tz"]).date().isoformat()
        mine = sorted((w for k, v in (why.get(t) or {}).items() if k and k > d for w in v), key=lambda w: w["at"], reverse=True)[:3]
        save(os.path.join(out, "egx", t + ".json"), {"t": t, "at": at, "nobars": True, "peak": {"d": d, "p": round(x[2], 4)}, "last": {"d": s.get("priceDate"), "p": px}, "pct": r1((px / x[2] - 1) * 100),
             "mkt": r1(median(d, t)), "read": t in names and posts["done"], "cap": capital_since(why.get(t) or {}, d), "days": [], "posts": [{k: v for k, v in w.items() if k != "o"} for w in mine]})
        n += 1
    docs = [load(os.path.join(out, "egx", t + ".json")) for t in bars if not only or t in only]
    log(f"  egx: wrote {n}/{len(rows)} · archive {len(posts['rows'])} titles · peak mismatch {[d['t'] for d in docs if d.get('bad')]} · big drop days {sum(len(d['days']) for d in docs)}, with something found {sum(bool(x['w'] or x.get('m') or x.get('p')) for d in docs for x in d['days'])}")
    return n


def main(argv):
    out, now = argv[0], dt.datetime.now(dt.timezone.utc)
    only = set(argv[argv.index("--only") + 1].split(",")) if "--only" in argv else None
    bad = 0
    for mk, fn in (("--us", lambda: run_us(out, now, only)), ("--movers", lambda: run_us(out, now, only, True)), ("--egx", lambda: run_egx(out, now, only))):
        if mk in argv:
            try:
                fn()
            except Exception as e:          # سوق وقع: ملفات التاني بتنزل عادي، والقديمة بتفضل بتاريخها
                bad += 1
                log(f"::error::{mk[2:]}: {type(e).__name__} {str(e)[:140]}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
