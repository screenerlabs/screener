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
# نفس شروط قايمة Most Active (RULES في bh-ma.js)، بهامش أوسع شوية: القايمة بتتغير مع كل فحص للوحة، والأخبار بتتجاب قبلها
ACTIVE = {"minPrice": 2, "minDollar": 150e6, "minRel": 1.0, "minAbsChg": 3, "slack": 0.75, "max": 40, "items": 5}
UA = {"User-Agent": "BessHawk screener (news field)"}
YUA = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}      # نفس هيدر الـworker
DAYS = 7
OLDER_DAYS = 30       # كارت Most Active اللي مالوش خبر جديد عن شركته: لحد فين نرجع ندوّر على آخر خبر مهم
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


def actives(stocks):
    """أسهم Most Active من اللوحة المنشورة: اللي في الشروط الأول، وبعده القريب منها، والأعلى قيمة تداول الأول.
    الحجم النسبي بيرتّب بس وما بيستبعدش: بيتقاس على يوم كامل، فأول الجلسة كله تحت 1 والأسهم بتدخل القايمة واحد واحد. كده خبرها بيبقى جاهز قبلها."""
    num = lambda v: v if isinstance(v, (int, float)) and not isinstance(v, bool) else 0
    out = []
    for s in stocks or []:
        px = num(s.get("price"))
        dollar = max(num(s.get("dollar20")), px * num(s.get("volume")))
        near = min(dollar / ACTIVE["minDollar"], abs(num(s.get("changePct"))) / ACTIVE["minAbsChg"])
        if s.get("ticker") and px >= ACTIVE["minPrice"] and near >= ACTIVE["slack"]:
            out.append((near < 1 or num(s.get("relVolume")) < ACTIVE["minRel"], -dollar, {"t": str(s["ticker"]).upper(), "name": s.get("name") or ""}))
    return [p for *_, p in sorted(out, key=lambda x: x[:2])][:ACTIVE["max"]]


GENERIC = re.compile(r"^(the|inc|corp|corporation|company|co|ltd|limited|plc|lp|llc|sa|nv|ag|group|holdings?|new|first|american|united|global|international|national|general|class|common|stock)$", re.I)


def names_it(title, t, name):
    """العنوان فيه تيكر السهم أو أول كلمة مميزة من اسمه (زي nameHits في bh-playbook.js). التيكر الحرف الواحد مش دليل."""
    w = next((x for x in re.split(r"[^\w&]+", name or "") if len(x) > 2 and not GENERIC.match(x)), "")
    return bool((w and re.search(rf"(?<!\w){re.escape(w)}(?!\w)", title, re.I))
                or (len(t) > 1 and re.search(rf"(?<!\w){re.escape(t)}(?!\w)", title)))


# خبر عن حدث حصل، مش رأي ولا مقارنة. بيرتّب العناوين بس، ومالوش أي تأثير على الاختيار أو الخطة
EVENT = re.compile(
    r"\b(offering|private placement|notes|bankruptcy|chapter 11|delist\w*|fraud|investigat\w+|probe|subpoena|lawsuit|sued|short report|recalls?|breach|halt\w*"
    r"|acquir\w+|acquisition|merger|takeover|buyout|to buy|stake in|fda|cms|medicare|phase [123]|approv\w+|clearance|earnings|results|revenue|guidance|outlook"
    r"|contract|awarded|partnership|deal|resign\w*|steps? down|appoint\w*|names? new|layoffs|downgrad\w+|upgrad\w+|buyback|repurchase|dividend|stock split|reverse split"
    r"|s&p (?:500|midcap|smallcap)|nasdaq-100|russell|index inclusion|short seller"
    r"|(?:insiders?|ceo|cfo|chairman|president|directors?|founder)(?:['’]s)?\b.{0,40}\b(?:sells?|sold|sales?|buys|bought|purchase[sd]?))\b", re.I)
OPINION = re.compile(
    r"\bvs\.?\s|\?|\b(better buy|prediction|worth investing|should you|time to buy|narrative|undervalued|overvalued|richer|millionaire|could be worth|here['’]s (?:what|why)|what to know"
    r"|things? (?:investors|to)|takeaways|top analyst forecasts|featured highlights|price tag|looks like the|to own)\b", re.I)


def pick_active(p, items):
    """أحداث الشركة الأول (3 بالكتير)، وبعدها أحدث أخبارها، ثم مقالات الرأي، ثم اللي مش مسميها. من غير تكرار نفس العنوان."""
    old = dt.datetime.min.replace(tzinfo=dt.timezone.utc)
    rows, seen, tier = [], [], {0: [], 1: [], 2: [], 3: []}
    for x in sorted(items, key=lambda x: news_ratings.when(x["at"]) or old, reverse=True):
        h = x["headline"]
        w = words(h)
        if any(w and len(w & s) / len(w | s) >= 0.5 for s in seen):
            continue
        seen.append(w)
        k = 3 if not names_it(h, p["t"], p["name"]) else 2 if OPINION.search(h) else 0 if EVENT.search(h) and len(tier[0]) < 3 else 1
        tier[k].append(x)
    for k in tier:
        rows += tier[k]
    return rows[:ACTIVE["items"]]


def last_event(p, items, older):
    """آخر حدث مهم عن الشركة قبل آخر 7 أيام (اندماج مستني يقفل مثلاً)، لما مفيش خبر جديد عن الشركة نفسها. رأي أو خبر شركة تانية مش بيتحسب."""
    mine = lambda x: names_it(x["headline"], p["t"], p["name"]) and not OPINION.search(x["headline"])
    if any(mine(x) for x in items):
        return None
    return max((x for x in older if mine(x) and EVENT.search(x["headline"])), key=lambda x: news_ratings.when(x["at"]), default=None)


# بنود 8-K اللي بتتكتب على الكارت، والباقي روتيني (نشر عرض، مرفقات)
ITEMS_8K = ("1.01", "1.02", "1.03", "1.05", "2.01", "2.02", "2.03", "2.04", "2.05", "2.06", "3.01", "3.02", "4.01", "4.02", "5.01", "5.02", "8.01")
SEC_FORMS = re.compile(r"^(8-K|6-K|144|4|424B\d|S-1|S-3|S-3ASR|F-1|F-3|F-3ASR|SC TO-T|25|25-NSE)(/A)?$")
SEC_DAYS, SEC_MAX = 7, 6


def insider_trade(xml, cik):
    """نموذج 4: البيع (S) والشراء (P) من السوق المفتوح بس. منح الأسهم والضرايب مش بيع ولا شراء = None."""
    root = ET_XML.fromstring(xml)
    if int(root.findtext("issuer/issuerCik") or 0) != int(cik):
        return None                 # الشركة هنا هي المالك في شركة تانية
    usd = {"S": 0.0, "P": 0.0}
    for x in root.iter("nonDerivativeTransaction"):
        code = x.findtext("transactionCoding/transactionCode")
        if code in usd:
            usd[code] += float(x.findtext("transactionAmounts/transactionShares/value") or 0) * float(x.findtext("transactionAmounts/transactionPricePerShare/value") or 0)
    side = "S" if usd["S"] > usd["P"] else "P"
    if not usd[side]:
        return None
    who = root.find("reportingOwner")
    title = (who.findtext("reportingOwnerRelationship/officerTitle") or "").strip() if who is not None else ""
    flag = lambda k: who is not None and str(who.findtext("reportingOwnerRelationship/" + k) or "").strip().lower() in ("1", "true")
    return {"side": "sell" if side == "S" else "buy", "usd": round(usd[side]), "who": title[:60] or ("Director" if flag("isDirector") else "10% owner" if flag("isTenPercentOwner") else "")}


def sec_rows(cik, recent, get, today):
    """إفصاحات آخر أسبوع اللي ليها معنى على الكارت، الأحدث الأول."""
    since, out = (today - dt.timedelta(days=SEC_DAYS)).isoformat(), []
    for form, filed, at, items, acc, doc in zip(*(recent.get(k) or [] for k in ("form", "filingDate", "acceptanceDateTime", "items", "accessionNumber", "primaryDocument"))):
        if filed < since or len(out) >= SEC_MAX:
            break
        if not SEC_FORMS.match(form):
            continue
        base = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-', '')}/"
        row = {"form": form, "filed": filed, "at": at, "url": base + doc}
        if form.startswith("8-K"):
            row["items"] = [i for i in (items or "").split(",") if i in ITEMS_8K]
            if not row["items"]:
                continue
        elif form in ("4", "4/A"):
            trade = insider_trade(get(base + doc.split("/")[-1]), cik)
            if not trade:
                continue
            row.update(trade)
        out.append(row)
    return out


def add_sec(tickers, names, get=None):
    """إفصاحات SEC نفسها لأسهم Most Active، من غير ما نستنى موقع أخبار يكتب عنها. SEC ما ردتش = secFailed، مش «مفيش إفصاحات»."""
    if get is None:
        import delist_feed          # بيستورد الملف ده، فالاستيراد هنا مش فوق
        get = delist_feed.sec_get
    try:
        cik = {str(v["ticker"]).upper(): v["cik_str"] for v in json.loads(get("https://www.sec.gov/files/company_tickers.json")).values()}
    except Exception as e:
        log(f"  SEC tickers failed: {str(e)[:60]}")
        cik = None
    n, bad, today = 0, 0, dt.datetime.now(ET).date()
    for t in names:
        rec = tickers[t]
        try:
            c = cik[t if t in cik else t.replace(".", "-")]
            rec["sec"] = sec_rows(c, json.loads(get("https://data.sec.gov/submissions/CIK%010d.json" % int(c)))["filings"]["recent"], get, today)
            n += len(rec["sec"])
        except Exception:
            rec["secFailed"] = True
            bad += 1
    log(f"  SEC filings: {n} for {len(names)} most active, failed for {bad}")


def one_active(p, delay):
    """أخبار سهم من Most Active من المصدرين مع بعض. مصدر واحد وقع = failed، عشان الكارت ما يقولش «مفيش خبر» من غير ما يتأكد."""
    a, b = one(p["t"], delay, 5), one_gainer(p, 20)
    items = pick_active(p, a["items"] + b["items"])
    rec = {"items": items, "count": len(items), "newest": max((x["at"] for x in items), key=news_ratings.when, default=None),
           "note": None, "name": p["name"]}
    if a.get("failed") or b.get("failed"):
        rec.update(failed=True, note=a["note"] if a.get("failed") else b["note"])
    elif not items:
        rec["note"] = a["note"]
    last = last_event(p, items, b.get("older") or [])
    if last:
        rec["older"] = last         # بره items عن قصد: مش خبر جديد، وما يدخلش في أي حساب
    return rec


def yahoo_items(t, rows, now, days=4):
    """نفس فلتر أخبار كارت Gainers (dayNews في الـworker): مربوط بالسهم وعمره أقل من 4 أيام."""
    out = []
    for x in rows:
        at = x.get("providerPublishTime") or 0
        rel = x.get("relatedTickers")
        if x.get("title") and (not rel or t in rel) and now - at < days * 86400:
            out.append({"at": dt.datetime.fromtimestamp(at, dt.timezone.utc).isoformat(), "headline": x["title"].strip(),
                        "source": x.get("publisher") or "", "link": x.get("link") or ""})
    return out


def yahoo_search(t, tries=3):
    """Yahoo ساعات بيرد 200 بقايمة فاضية لسهم عليه أخبار (RBRK، 31 ديسمبر). القايمة بتيجي بالقديم والجديد، فالفاضية مش إجابة: نسأل تاني."""
    for k in range(tries):
        d = get_json(f"https://query{2 - k % 2}.finance.yahoo.com/v1/finance/search?q=" + urllib.parse.quote(t) + "&newsCount=20&quotesCount=0", ua=YUA)
        if d.get("news"):
            return d["news"]
        time.sleep(1 + k)
    return []


def one_gainer(p, keep=3):
    """أخبار سهم من كروت Gainers، من نفس مصدر الكارت، عشان التقييم يبقى على نفس العنوان."""
    rec = {"items": [], "count": 0, "newest": None, "note": None, "name": p["name"], "gainer": True}
    try:
        rows = yahoo_search(p["t"])
        if not rows and keep > 3:       # Most Active: أسهم كبيرة، فالفاضي معناه إن المصدر ما ردش
            raise ValueError("empty answer")
        items = yahoo_items(p["t"], rows, time.time(), DAYS if keep > 3 else 4)      # كارت Most Active بيقول «آخر 7 أيام»
        rec.update(items=items[:keep], count=len(items), newest=items[0]["at"] if items else None)
        if keep > 3:
            new = {x["link"] for x in items}
            rec["older"] = [x for x in yahoo_items(p["t"], rows, time.time(), OLDER_DAYS) if x["link"] not in new]
        if not items:
            rec["note"] = "no news in the last 4 days"
    except Exception as e:
        rec.update(note=f"yahoo failed: {str(e)[:60]}", failed=True)
    time.sleep(0.3)
    return rec


def board():
    try:
        return get_json(BOARD, 30)
    except Exception as e:
        log(f"  board unavailable: {e}")
        return {}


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


def one(t, delay, most=3):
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
        rec["items"] = keep[:most]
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
            # مصدر واحد وقع والتاني رد: أخباره هي الأحدث
            items = r.get("items") or [x for x in (((old or {}).get("tickers") or {}).get(t) or {}).get("items") or [] if fresh(x.get("at"))]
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
    b = board()
    ps = [p for p in (b.get("picks") or []) if p.get("t")]
    acts = {p["t"]: p for p in actives(b.get("stocks"))}
    if lim:
        ps = ps[:lim]
    log(f"  picks: {len(ps)}")
    gs = gainers()
    log(f"  gainers: {len(gs)} · most active: {len(acts)}")
    if not ps and not gs and not acts:
        return 0
    delay = 2.1  # 30 طلب في الدقيقة
    out = {"generated_at": bh_session.iso(dt.datetime.now(ET)), "dataSession": bh_session.block("US", *bh_session.current("US")),
           "updated": dt.datetime.now(ET).isoformat(), "days": DAYS,
           "sources": {"headlines": "instnews.net", "gainers": "Yahoo Finance", "mostActive": "instnews.net + Yahoo Finance", "egxMarket": "alborsaanews.com", "filings": "xoomar.com (8-K)"},
           "note": ("newest item only, with its time and source. An empty entry means the source returned nothing in the window, "
                    "not that nothing happened."),
           "tickers": {}}
    for i, p in enumerate(ps, 1):
        t = str(p["t"]).upper()
        if t in acts:
            continue               # بيتجاب تحت من المصدرين
        out["tickers"][t] = dict(one(t, delay), name=p.get("name") or "")
        if i % 15 == 0:
            log(f"  {i}/{len(ps)}")
    for t, p in acts.items():
        out["tickers"][t] = one_active(p, delay)
    old = read_old()
    bad, still = recover(out["tickers"], old, lambda t: one_active(acts[t], delay * 2) if t in acts else one(t, delay * 2))
    if bad:
        log(f"  source failed for {len(bad)}, still failed after a retry: {', '.join(still) or 'none'}")
    for g in gs:
        rec = one_gainer(g)
        had = out["tickers"].get(g["t"])
        if had:                     # السهم في اللوحة وفي Gainers: خبر الكارتين الاتنين
            rec["items"] += [x for x in had["items"] if x["headline"] not in {y["headline"] for y in rec["items"]}]
            rec["count"] = len(rec["items"])
            if had.get("failed"):
                rec["failed"] = True
            if had.get("older"):
                rec["older"] = had["older"]
        out["tickers"][g["t"]] = rec
    add_sec(out["tickers"], list(acts))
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
