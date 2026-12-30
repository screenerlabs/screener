"""أسهم عليها صفقة استحواذ معلنة، وسعر العرض لو مكتوب: data/api/takeovers.json.

علامة تحذير على الكارت بس: مش بتغيّر درجة ولا ترتيب ولا خطة.

المصدر إفصاحات الشركة نفسها عند SEC، من نفس الرد اللي filings_feed.py جابه (من غير طلب زيادة):
  1) نماذج بتتقدم في صفقات الاستحواذ: PREM14A / DEFM14A / SC 14D9 / SC 13E3.
  2) قبلها بأسابيع، يوم الإعلان: 8-K بند 1.01 ومعاه DEFA14A في نفس اليومين. ده لازم نصه يأكد إن الشركة هي المستهدفة.
السعر بيتقرا من نص الإفصاح. لو الرقم مش واضح، أو الشركة ممكن تكون هي المشتري، السعر بيفضل null والصفحة تكتب «غير متاح».
SC TO لوحده مش كفاية: المشتري كمان بيظهر عليه.

stocks: {"BILL": {form, filed, url, price, currency, plus, at}}. plus = فيه مقابل مشروط (CVR) فوق السعر.
سهم مش في الملف معناه «ما لقيناش»، مش «مفيش صفقة». السهم اللي إفصاحه ما اتقراش بيتسجل في unread.
"""
import collections
import datetime as dt
import html
import json
import os
import re

FILE = os.path.join("data", "api", "takeovers.json")
RULE = 1                 # بيزيد لما قراية النص تتغير، فالإفصاحات المحفوظة تتقري من جديد
LOOKBACK = 365
TENDER_DAYS = 120        # عرض SC 14D9 بيبقى مفتوح أسابيع وكل مد ليه بيتقدم بتعديل. ساكت أكتر من كده = خلص
KEEP_HOURS = 96          # زي filings.json: قراية أقدم من كده بتتشال
MAX_DOCS = 60            # إفصاحات جديدة في الرن الواحد. الباقي في الرن اللي بعده
MAX_FAILS = 4
MAX_CHARS = 900_000      # السعر دايماً في أول الإفصاح، والملاحق بتوصل لملايين الحروف
DEAL = re.compile(r"^(PREM14[AC]|DEFM14[AC]|SC ?14D9C?|SC ?13E3|SCHEDULE 14D9C?|SCHEDULE 13E3)(/A)?$")
TENDER = re.compile(r"14D9")
ANNOUNCE_DAYS = 2        # DEFA14A بيتقدم مع الـ8-K أو بعده بيوم

MONEY = r"(US\$|\$|€|EUR|USD|Euro)\s?(\d{1,4}(?:,\d{3})?(?:\.\d{1,2})?)(?![\d,]*\d|\.\d|\s?(?:million|billion|thousand|[mb]n\b))"
PRICE = re.compile(MONEY, re.I)
# الصيغة النهائية للي المساهم هياخده. خلفية الصفقة بتحكي عروض قديمة أكتر من السعر النهائي (CCC: 7.55 قبل 7.75)
FINAL = re.compile(r"(?:right|entitled) to receive\b[^$€]{0,140}$|(?:will|would) (?:each )?receive\b[^$€]{0,60}$", re.I)
GETS = re.compile(r"(right|entitled) to receive|will receive|would receive|to receive|converted into|offer price|merger consideration|acquire[ds]?|purchase price of|tender offer", re.I)
PER = re.compile(r"per\s+(?:[\w.&'’-]+\s+){0,5}?shares?\b|for each (?:[\w.&'’-]+\s+){0,6}?shares?\b|each (?:[\w.&'’-]+\s+){0,6}?shares?\b|per-share|a share\b", re.I)
RAISED = re.compile(r"from\s+" + MONEY + r"[^.$€]{0,60}?\bto\s+" + MONEY, re.I)
MIXED = re.compile(r"^[^.;]{0,60}?(?:\b(?:and|plus)|\+)\s+(?!less\b)(?:[\w()]+\s+){0,4}?(?:\d*\.\d{3,}|exchange ratio|fraction of|(?:validly issued|newly issued|number of) )", re.I)
CVR = re.compile(r"contingent value right|\bCVRs?\b", re.I)
NOT_OFFER = re.compile(r"par value|closing (?:sale |stock |share )?price|traded|trading price|termination fee|exercise price|volume.weighted|dividend|52.week|range of|implied|contingent payment|milestone", re.I)
MERGER = re.compile(r"agreement and plan of merger|merger agreement|business combination agreement|transaction agreement|take.?over|tender offer", re.I)
# شركة بتطلب من مساهميها يوافقوا على إصدار أسهم = هي المشتري أو طرف في اندماج، والسعر المكتوب بتاع شركة تانية
ISSUER = re.compile(r"(?:share|stock) issuance proposal|proposal to approve the issuance|approve the issuance of (?:[\w.&'’-]+\s+){0,8}?(?:shares|common stock)", re.I)
INTO_US = re.compile(r"with and into (?:the )?Company\b|\bCompany,? (?:surviving|continuing|as the surviving)", re.I)
ENDED = re.compile(r"terminat\w+[^.]{0,250}(?:merger|transaction|business combination|purchase) agreement|(?:merger|transaction|business combination) agreement[^.]{0,250}terminat\w+", re.I)


def _iso(d):
    return d.strftime("%Y-%m-%dT%H:%M:%SZ")


def _day(s):
    try:
        return dt.date.fromisoformat(str(s)[:10])
    except ValueError:
        return None


def plain(raw):
    s = re.sub(r"(?is)<(script|style|ix:header)\b.*?</\1>", " ", raw[:MAX_CHARS * 6])
    s = html.unescape(re.sub(r"(?s)<[^>]+>", " ", s))
    return re.sub(r"\s+", " ", s).replace(" ,", ",").replace(" .", ".")[:MAX_CHARS]


def filings_of(rec, today):
    """إفصاحات الصفقة من filings.recent، الأحدث الأول. قايمة فاضية = مفيش صفقة شايفينها."""
    n = len(rec.get("form") or [])
    g = lambda k, i: ((rec.get(k) or [])[i] if i < len(rec.get(k) or []) else None) or ""
    since = (today - dt.timedelta(days=LOOKBACK)).isoformat()
    rows = [{"form": str(g("form", i)).upper(), "filed": g("filingDate", i), "items": g("items", i),
             "acc": g("accessionNumber", i), "doc": g("primaryDocument", i)} for i in range(n)]
    rows = [r for r in rows if r["filed"] >= since and r["acc"]]
    adds = [_day(r["filed"]) for r in rows if r["form"] == "DEFA14A"]
    out = []
    for r in rows:
        if re.search(r"14D9(/A)?$", r["form"]) and r["filed"] < (today - dt.timedelta(days=TENDER_DAYS)).isoformat():
            continue
        if DEAL.match(r["form"]):
            out.append(dict(r, why="deal"))
        elif r["form"].startswith("8-K") and re.search(r"\b1\.01\b", r["items"]):
            d = _day(r["filed"])
            if any(abs((a - d).days) <= ANNOUNCE_DAYS for a in adds):
                out.append(dict(r, why="8k"))
        elif r["form"].startswith("8-K") and re.search(r"\b1\.02\b", r["items"]):
            out.append(dict(r, why="end"))
        elif r["form"].startswith("8-K") and re.search(r"\b2\.01\b", r["items"]):
            out.append(dict(r, why="done"))
    out.sort(key=lambda r: r["filed"], reverse=True)
    return out if any(r["why"] in ("deal", "8k") for r in out) else []


def _cur(c):
    return "EUR" if c.lower() in ("€", "eur", "euro") else "USD"


def _num(s):
    return round(float(s.replace(",", "")), 2)


def offer(text):
    """(السعر، العملة، فيه CVR، سبب عدم السعر). السعر بيرجع بس لو نقدي ومكتوب صراحة إنه لكل سهم.

    الجمل النهائية (FINAL) ليها الأولوية، والباقي بيتقري بس لو مفيش ولا واحدة منها. لازم أول رقم في الإفصاح
    (خطاب المساهمين) يكون هو نفسه الأكتر تكراراً. لو اختلفوا مفيش سعر: رقم غلط أسوأ من «غير متاح»."""
    hits = {True: [], False: []}
    for m in PRICE.finditer(text):
        before, after = text[max(0, m.start() - 260):m.start()], text[m.end():m.end() + 160]
        near = before[-60:] + " " + after[:40]
        if not re.search(r"\bcash\b", after[:70] + " " + before[-60:], re.I):
            continue
        if not GETS.search(before) or not (PER.search(before) or PER.search(after)) or NOT_OFFER.search(near):
            continue
        k = (_num(m.group(2)), _cur(m.group(1)))
        if k[0] > 0:
            hits[bool(FINAL.search(before))].append((k, bool(MIXED.search(after) and not CVR.search(after)), bool(CVR.search(after))))
    use = hits[True] or hits[False]
    if not use:
        return None, None, False, "none"
    votes = collections.Counter(k for k, _, _ in use)
    k, top = use[0][0], max(votes.values())
    # عرض اتزوّد: «increases ... from $27.00 to $30.00» يبقى الجديد هو العرض
    raised = None
    for m in RAISED.finditer(text):
        old, new = (_num(m.group(2)), _cur(m.group(1))), (_num(m.group(4)), _cur(m.group(3)))
        if old in votes and new[0] > old[0] and re.search(r"\b(increas|rais|amend)", text[max(0, m.start() - 250):m.start()], re.I):
            raised = (old, new)
    if raised and set(votes) <= set(raised):
        k = raised[1]
    elif votes[k] < top or list(votes.values()).count(top) > 1:
        return None, None, False, "unclear"
    mine = [x for x in use if x[0] == k or (raised and x[0] in raised)]
    if sum(x[1] for x in mine) * 2 >= len(mine):
        return None, None, False, "mixed"
    return k[0], k[1], sum(x[2] for x in mine) * 2 >= len(mine), ""


def read_filing(r, raw_texts):
    """نتيجة إفصاح واحد: {ok, target, price, currency, plus}. ok=False يعني النص مش بتاع صفقة على الشركة."""
    text = " ".join(plain(x) for x in raw_texts)
    if r["why"] == "end":
        return {"ok": bool(ENDED.search(text))}
    if r["why"] == "8k":
        # المشتري كمان بيعلن بند 1.01: لازم الاندماج يكون جوه الشركة نفسها
        if not (MERGER.search(text) and INTO_US.search(text)):
            return {"ok": False}
    elif not MERGER.search(text) and "14D9" not in r["form"]:
        return {"ok": False}
    if ISSUER.search(text):
        return {"ok": r["why"] == "deal", "target": False, "price": None}
    price, cur, plus, why = offer(text)
    # يوم الإعلان: السعر مكتوب بس مش محسوم (كاش وأسهم مثلاً). العلامة بتبان من غير سعر
    told = r["why"] == "8k" and why in ("unclear", "mixed")
    return {"ok": r["why"] == "deal" or price is not None or told, "target": price is not None or told or bool(TENDER.search(r["form"])),
            "price": price, "currency": cur, "plus": plus}


class Takeovers:
    def __init__(self, site, now=None):
        self.path = os.path.join(site, FILE)
        self.now = now or dt.datetime.now(dt.timezone.utc)
        self.seen = {}           # تكر: (cik، إفصاحات الصفقة) من الرن ده
        try:
            with open(self.path, encoding="utf-8") as f:
                doc = json.load(f)
        except (OSError, ValueError):
            doc = {}
        floor = _iso(self.now - dt.timedelta(hours=KEEP_HOURS))
        self.stocks = {t: v for t, v in (doc.get("stocks") or {}).items() if str((v or {}).get("at") or "") >= floor}
        self.unread = {t: v for t, v in (doc.get("unread") or {}).items() if str(v) >= floor}
        # الإفصاح ما بيتغيرش بعد نشره، فبيتقرا مرة واحدة
        self.docs = (doc.get("docs") or {}) if doc.get("rule") == RULE else {}

    def note(self, t, rec, cik):
        self.seen[t] = (int(cik), filings_of(rec, self.now.date()))

    def _texts(self, cik, r, get_text, get_json):
        base = "https://www.sec.gov/Archives/edgar/data/%d/%s/" % (cik, r["acc"].replace("-", ""))
        texts = [get_text(base + r["doc"])] if r["doc"] else []
        if r["why"] in ("end", "done") or r["form"].startswith(("DEFM", "PREM")) or offer(" ".join(plain(x) for x in texts))[0]:
            return texts
        # SC 14D9-C والـ8-K ساعات بيبقوا غلاف، والسعر في البيان المرفق (ex-99)
        names = [str(i.get("name") or "") for i in get_json(base + "index.json")["directory"]["item"]]
        ex = [n for n in names if n != r["doc"] and re.search(r"ex[-_]?\w*99", n, re.I) and re.search(r"\.html?$|\.txt$", n, re.I)]
        return texts + [get_text(base + n) for n in ex[:3]]

    def _doc(self, cik, r, get_text, get_json):
        if r["acc"] not in self.docs:
            self.docs[r["acc"]] = dict(read_filing(r, self._texts(cik, r, get_text, get_json)), filed=r["filed"])
        return self.docs[r["acc"]]

    def _deal(self, cik, rows, get_text, get_json):
        """الصفقة الحالية من الأحدث للأقدم، أو None. أول إفصاح فيه سعر هو العرض الحالي."""
        found, done = None, False
        for r in rows:
            if r["why"] == "done":
                done = True
                continue
            d = self._doc(cik, r, get_text, get_json)
            if r["why"] == "end" and not d["ok"] and re.search(r"\b2\.01\b", r["items"]):
                done = True
            if not d["ok"]:
                continue
            if r["why"] == "end":
                break            # كل اللي قبله صفقة اتلغت
            if done and not d.get("target"):
                break            # المشتري خلّص الصفقة: مفيش حاجة معلقة
            if found is None:
                found = (r, d)
            if d.get("price") is not None:
                found = (r, d)
                break
            if d.get("target") is False:
                break
        return found

    def resolve(self, get_text, get_json, first=(), prices=None, log=print):
        """يقرا نص الإفصاحات الجديدة. first: أسهم ليها الأولوية. prices: سعر السوق، لاستبعاد رقم مش منطقي."""
        first, prices = set(first), prices or {}
        start, fails, at = len(self.docs), 0, _iso(self.now)
        for t in sorted(self.seen, key=lambda t: (t not in first, t)):
            cik, rows = self.seen[t]
            if not rows:
                self.stocks.pop(t, None)
                self.unread.pop(t, None)
                continue
            try:
                if fails >= MAX_FAILS or len(self.docs) - start >= MAX_DOCS:
                    raise OSError("الرن وقف قبل السهم ده")
                got = self._deal(cik, rows, get_text, get_json)
                fails = 0
            except Exception as e:
                if fails < MAX_FAILS and len(self.docs) - start < MAX_DOCS:
                    fails += 1
                    log("  استحواذ: إفصاح %s ما اتقراش (%s)" % (t, str(e)[:80]))
                self.unread[t] = at      # القراية القديمة، لو موجودة، بتفضل بوقتها هي
                continue
            self.unread.pop(t, None)
            if got is None:
                self.stocks.pop(t, None)
                continue
            r, d = got
            price, cur, px = d.get("price"), d.get("currency"), prices.get(t)
            if price is not None and cur == "USD" and px and not 0.5 <= price / px <= 2:
                log("  استحواذ: %s سعر العرض المقري %s بعيد عن السوق %s، مش هيتنشر" % (t, price, px))
                price = cur = None       # غالباً سعر شركة تانية في الصفقة، فمش بنقول إن السهم ده هو المستهدف
                d = dict(d, target=bool(TENDER.search(r["form"])))
            self.stocks[t] = {"form": r["form"], "filed": r["filed"], "price": price, "currency": cur,
                              "plus": bool(price is not None and d.get("plus")), "target": bool(d.get("target")), "at": at,
                              "url": "https://www.sec.gov/Archives/edgar/data/%d/%s/%s" % (cik, r["acc"].replace("-", ""), r["doc"])}
        log("  استحواذ: %d سهم عليه صفقة (%d بسعر معلن) · %d إفصاح جديد اتقرا · %d ما اتقراش" % (
            len(self.stocks), sum(v["price"] is not None for v in self.stocks.values()), len(self.docs) - start, len(self.unread)))

    def save(self, write):
        if not (self.seen or self.stocks):
            return
        old = (self.now.date() - dt.timedelta(days=LOOKBACK)).isoformat()
        write(self.path, {"rule": RULE, "stocks": self.stocks, "unread": self.unread,
                          "docs": {a: d for a, d in self.docs.items() if d["filed"] >= old}})
