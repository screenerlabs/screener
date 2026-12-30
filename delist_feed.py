#!/usr/bin/env python3
"""أخبار الشطب لكل سهم: data/delist.json. الصفحة بتقراه وبتكتب تحذير على السهم في كل المودات.

الأمريكي: إفصاحات SEC نفسها، من فهرس البحث الرسمي (efts.sec.gov)، وبنقرا نص كل إفصاح عشان نعرف نوعه:
  - 8-K بند 3.01 (إنذار أو قرار شطب) و6-K للشركات الأجنبية
  - نموذج 25 (إلغاء القيد نفسه)، للأسهم العادية بس مش السندات والـwarrants
  - «رجعت للالتزام» و«نقلت القيد لبورصة تانية» بيشيلوا التحذير
المصري: عناوين جريدة البورصة اللي فيها «شطب»، واسم الشركة بيتطابق مع أسماء TradingView العربي.

data/delist_log.json: كل اللي اتقرا قبل كده، عشان الإفصاح ما يتقراش مرتين. الصفحة مش بتحمّله.
مصدر وقع = آخر تحذيرات منشورة بتفضل، ووقت آخر قراية ناجحة (checked) ما بيتغيرش.
"""
import concurrent.futures as cf
import datetime as dt
import html
import json
import os
import re
import sys
import threading
import time
import urllib.parse
import urllib.request

import news_feed

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "data", "delist.json")
LOG = os.path.join(HERE, "data", "delist_log.json")
SEC_UA = os.environ.get("SEC_UA") or "BessHawk screener (contact through the repository)"
DAYS = 180                      # مهلة Nasdaq وNYSE المعتادة 6 شهور
OVERLAP = 4                     # كل مرة بنعيد آخر كام يوم: الفهرس ممكن يتأخر
MAX_DOCS, MAX_SECONDS = 1500, 420
EFTS = "https://efts.sec.gov/LATEST/search-index?"
QUERIES = (
    ("8-K", '"Continued Listing Rule or Standard"'),
    ("8-K", '"regained compliance" "listing"'),
    ("6-K", '"minimum bid price" "notification"'),
    ("6-K", '"regained compliance" "listing"'),
    ("6-K", '"delisting" "determination"'),
    ("25-NSE,25", ""),
)
MONTH = r"(?:January|February|March|April|May|June|July|August|September|October|November|December)"
LEVEL = {"form25": "final", "delist": "final", "voluntary": "final", "mandatory": "final", "merger": "merger", "notice": "risk", "study": "risk", "threat": "risk"}
CLEAR = ("regained", "transfer", "cancelled")
REASONS = (
    ("bid", r"minimum (?:closing )?(?:bid|share) price|bid price requirement|average closing (?:share )?price|\$1\.00 per share|5450\(a\)\(1\)|5550\(a\)\(2\)|802\.01C"),
    ("late", r"timely fil|5250\(c\)|802\.01E|delay(?:ed)? in filing|failure to file|not (?:yet )?filed its (?:Annual|Quarterly)"),
    ("equity", r"stockholders.{0,3} equity|shareholders.{0,3} equity|5550\(b\)|5450\(b\)|1003\(a\)"),
    ("value", r"market value of (?:listed|publicly)|market capitalization|MVLS|MVPHS|802\.01B"),
    ("board", r"audit committee|independent director|5605"),
    ("meeting", r"annual meeting of (?:stock|share)holders? (?:within|no later)|5620\(a\)|failure to hold an annual"),
)


def log(m):
    print(m, flush=True)


class Pace:
    """SEC بتسمح بـ10 طلبات في الثانية. إحنا تحتها."""
    def __init__(self, per_second=7):
        self.gap, self.next, self.lock = 1 / per_second, 0.0, threading.Lock()

    def wait(self):
        with self.lock:
            now = time.monotonic()
            at = max(now, self.next)
            self.next = at + self.gap
        time.sleep(max(0, at - now))


PACE = Pace()
DUMP = None                     # ci/check_delist.py بيجمع فيه النصوص


def sec_get(url, tries=3):
    for k in range(tries):
        PACE.wait()
        try:
            req = urllib.request.Request(url, headers={"User-Agent": SEC_UA, "Accept-Encoding": "identity"})
            with urllib.request.urlopen(req, timeout=25) as r:
                return r.read(3_000_000).decode("utf-8", "replace")
        except Exception:
            if k == tries - 1:
                raise
            time.sleep(1.5 * (k + 1))


def plain(doc):
    t = re.sub(r"(?is)<(script|style|ix:header).*?</\1>", " ", doc)
    t = html.unescape(re.sub(r"<[^>]+>", " ", t))
    return re.sub(r"\s+", " ", t.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')).strip()


def item301(text):
    """نص بند 3.01 لوحده، عشان كلام بند تاني (صفقة أو طرح) ما يغيرش النوع."""
    m = re.search(r"(?<![a-z,;] )(?:Item|ITEM)\s*3\.01\.?(.*?)(?=(?<![a-z,;] )(?<![a-z,;])I(?:tem|TEM)\s*\d\.\d\d|SIGNATURES?\b|$)", text, re.S)
    if not m:
        return ""
    # عنوان البند نفسه فيه «Delisting» و«Failure to Satisfy»: لو اتساب، كل إفصاح هيبان مخالفة
    return re.sub(r"^\W*Notice of Delisting or Failure to Satisfy a Continued Listing (?:Rule|Standard)s?(?: or (?:Standard|Rule)s?)?\W*(?:Transfer of Listing)?\W*", "", m.group(1).strip(), flags=re.I) or " "


def exchange(text):
    if re.search(r"\bNYSE\s+(?:American|MKT)\b", text):
        return "NYSE American"
    a, b = len(re.findall(r"\bNasdaq\b", text, re.I)), len(re.findall(r"\bNYSE\b|New York Stock Exchange", text))
    return None if not a and not b else "Nasdaq" if a >= b else "NYSE"


def reasons(text):
    return [k for k, rx in REASONS if re.search(rx, text, re.I)]


SOFT = re.compile(r"\b(?:if|would|may|might|could|in the event|should the|no assurance|at that time|until such time|as a result of such)\b", re.I)
APPEAL = re.compile(r"unless [^.]{0,80}(?:request|appeal)", re.I)
DECIDED = re.compile(
    r"determin\w+ (?:letter |notice )?(?:to |that [^.]{0,60}should be )(?:delist|commence|remove|suspend)|(?:decided|decision|elected|elects?) to (?:delist|commence proceedings|remove|suspend)|commenc\w+ (?:of )?(?:proceedings to delist|delisting proceedings)"
    r"|(?:will be|was|were|has been|have been|is|are) (?:suspended|delisted|removed from listing)|scheduled (?:for|to be) delist|(?:will file|has filed|filed|intends to file|to file) (?:a |with [^.]{0,60})?(?:notification [^.]{0,60})?Form 25"
    r"|(?:received|issued|receipt of) [^.]{0,120}(?:delist\w* determination|staff determination|determination (?:letter|to delist))|(?:is|are|now) subject to delisting", re.I)
RELIEF = re.compile(r"(?:panel|staff|nasdaq|nyse|exchange)[^.]{0,120}(?:grant\w*|accept\w*|approv\w*)[^.]{0,160}(?:exception|extension|continued listing|plan|additional)", re.I)


def sentences(body):
    return re.split(r"(?<=[a-z0-9)\"])\. +(?=[A-Z(\"●])", body)


def decided(body):
    """قرار شطب فعلي. «لو ما اتصلحتش ممكن يتشطب» كلام ثابت في كل إنذار، مش قرار."""
    said = sentences(body)
    if any(RELIEF.search(x) and not SOFT.search(x) for x in said):
        return False
    return any(DECIDED.search(x) and (APPEAL.search(x) or not SOFT.search(x)) and not re.search(r"\bnot (?:itself |immediately |have |currently )*(?:suspend|result in|commence|affect|an? immediate)|\bTSX|\bASX\b|\bAIM\b|Toronto|London Stock", x) for x in said)


BROKEN = (r"not (?:currently |yet |presently )?in compliance|no longer (?:in compliance|satisf|met\b|meets?|compl)|(?:did|does|do) not (?:currently )?(?:comply|meet|satisfy)|ha[sd] not (?:complied|met|satisfied|demonstrated compliance|filed)|(?:additional|further) (?:exception|extension|\d+ calendar|180)|non-?complian|below (?:the )?(?:\$1|minimum|compliance|required)|"
          r"closed (?:at )?below|(?:not|failed to|failure to|failure of[^.]{0,60} to) (?:timely )?(?:file|comply|complete|maintain|regain|satisfy|hold|meet)|deficien|fallen below|below criteria")


def classify(text, form="8-K"):
    """(النوع، الأسباب، آخر مهلة). None = مش خبر شطب."""
    k8 = form.startswith("8-K")
    body = item301(text) if k8 else text[:6000]        # 6-K الطويل تقرير مالي، والشطب فيه سطر جانبي
    has = lambda rx, s=None: re.search(rx, body if s is None else s, re.I)
    if k8 and not body:
        body = text[:12000]
        if not has(r"(?<!not )(?:has|have|had) (?:now |since )?regained compliance"):
            return None, [], None
    if not exchange(body) or (not k8 and not has(r"delist|listing rule|continued listing|bid price|regained compliance|(?:notice|notification|letter)[^.]{0,80}(?:nasdaq|nyse)")):
        return None, [], None
    why, by = reasons(body), None
    m = has(r"until (" + MONTH + r" \d{1,2}, \d{4}),?[^.]{0,60}\b(?:regain|to (?:cure|comply|submit))") or has(r"(?:regain compliance|cure period)[^.]{0,80}\b(?:by|until|on) (" + MONTH + r" \d{1,2}, \d{4})")
    if m:
        try:
            by = dt.datetime.strptime(m.group(1), "%B %d, %Y").date().isoformat()
        except ValueError:
            pass
    broken = has(BROKEN)
    if has(r"\b(?:units|warrants|rights|notes)\b", body[:900]) and has(r"(?:voluntar\w+|solely)[^.]{0,120}\b(?:units|warrants|rights|notes)\b") and has(r"(?:ordinary shares|common stock|shares)[^.]{0,120}(?:will )?(?:continue|remain)"):
        return None, [], None               # الـunits أو الـwarrants بس، والسهم نفسه مكمّل
    deal = has(r"\bmergers?\b|\bbusiness combination\b|\btender offer\b|scheme of arrangement|plan of arrangement|\bacquisition of the Company\b|\b(?:consummation of|in connection with) the (?:Transactions?|Closing)\b|\bnotified [^.]{0,80} of the Closing\b")
    if k8 and deal and not broken and not has(r"determin\w+ to de-?list|\bchapter 11\b|\bbankruptcy\b") and has(r"effective time|consummat|completion of the|of the closing|closing (?:date|of the)") and has(r"Form 25|suspend(?:ed)? trading|cease[sd]? (?:trading|to be (?:listed|traded))|delist|removal from listing|halt trading"):
        on = has(r"(?:approved for listing|commence[sd]? trading|begin trading|began trading|begun trading|(?:is|are|will be) (?:now )?(?:listed|trading|traded))[^.]{0,120}(?:nasdaq|nyse|new york stock exchange)")
        return ("transfer" if on else "merger"), [], None
    if has(r"voluntar\w+ (?:withdraw|transfer|de-?list)|transfer (?:the|its) (?:stock exchange )?listing|(?:intention|decision|intends) to (?:voluntarily )?(?:withdraw|transfer|de-?list)|dual[- ]list"):
        moved = has(r"(?:transfer|commence|begin|approved|list)[^.]{0,200}\b(?:listing|trading|listed|traded)[^.]{0,120}\b(?:on|to) (?:the )?(?:Nasdaq|New York Stock Exchange|NYSE|Cboe|Texas Stock Exchange)")
        if moved and not decided(body) and (not broken or has(r"voluntar\w+ transfer")):
            return "transfer", [], None
        near = [x for x in sentences(body) if re.search(r"voluntar\w+[^.]{0,40}(?:de-?list|withdraw)|(?:de-?list|withdraw)\w*[^.]{0,20}voluntar", x, re.I) and re.search(r"nasdaq|nyse|new york stock", x, re.I)]
        if near and (k8 or body.find(near[0][:60]) < 3500):
            return "voluntary", why, None
    if has(r"(?<!not )(?<!if it )(?:has|have|had) (?:now |since )?regained compliance|(?:matter|matters) (?:is|are) now closed") and not has(r"is not in compliance|no longer (?:in compliance|satisf|meet)|still not|remains? (?:out of|not in)"):
        return "regained", why, None
    if decided(body):
        return "delist", why, by
    if broken and (k8 or has(r"received (?:a |an |the )?(?:\w+ ){0,6}(?:notice|notification|letter|determination)")):
        return "notice", why, by
    return None, [], None


def common_class(xml):
    """نموذج 25 بيتقدّم كمان للسندات والـwarrants. ده للسهم نفسه بس."""
    m = re.search(r"<descriptionClassSecurity>(.*?)</descriptionClassSecurity>", xml, re.S | re.I)
    d = plain(m.group(1)) if m else ""
    if not d:
        m = re.search(r"([^()]{3,260})\(\s*Description of class", plain(xml), re.I)
        d = m.group(1) if m else ""
    first = re.split(r"[,;(]| and ", d.strip(), maxsplit=1)[0]
    if re.search(r"\b(warrants?|units?|notes?|debentures?|preferred|preference|rights?|bonds?|ETN|ETF|fund|trust|securities due)\b", first, re.I):
        return False
    return bool(re.search(r"\b(common|ordinary|class [ab]\b|depositary|capital stock)", d, re.I))


def search(form, q, start, end):
    out, at = [], 0
    while at < 5000:
        p = {"forms": form, "dateRange": "custom", "startdt": start, "enddt": end, "from": at}
        if q:
            p["q"] = q
        hits = (json.loads(sec_get(EFTS + urllib.parse.urlencode(p))).get("hits") or {}).get("hits") or []
        out += hits
        at += len(hits)
        if len(hits) < 100:
            break
    return out


def hit_rows(hits):
    out = {}
    for h in hits:
        s, (adsh, _, name) = h.get("_source") or {}, str(h.get("_id") or "").partition(":")
        form = str(s.get("form") or s.get("file_type") or "")
        if not adsh or not s.get("ciks"):
            continue
        items = s.get("items") or []
        # بند 3.01 هو الأصل. «رجعت للالتزام» ساعات بيتكتب في 8.01 أو 7.01
        out.setdefault(adsh, {"id": adsh, "ciks": [int(c) for c in s["ciks"]], "form": form, "date": s.get("file_date"), "name": name, "items": items})
        if str(s.get("file_type") or "").upper().startswith(("8-K", "6-K", "25")):
            out[adsh]["name"] = name
    return list(out.values())


def read_filing(r):
    url = "https://www.sec.gov/Archives/edgar/data/%d/%s/%s" % (r["ciks"][-1], r["id"].replace("-", ""), r["name"])
    doc = sec_get(url)
    ev = {"id": r["id"], "ciks": r["ciks"], "date": r["date"], "form": r["form"], "url": url, "kind": None}
    if r["form"].startswith("25"):
        if DUMP is not None:
            DUMP[r["id"]] = [r["form"], r["date"], r["ciks"], plain(doc)[:3000] + " || " + " ".join(re.findall(r"<descriptionClassSecurity>.*?</descriptionClassSecurity>", doc, re.S))]
        if common_class(doc):
            ev.update(kind="form25", ex=exchange(plain(doc)))
    else:
        t = plain(doc)
        if DUMP is not None:
            DUMP[r["id"]] = [r["form"], r["date"], r["ciks"], ("Item 3.01 " + item301(t) if item301(t) else t)[:6000]]
        kind, why, by = classify(t, r["form"])
        ev.update(kind=kind, why=why, by=by if by and by > r["date"] else None, ex=exchange(item301(t) or t[:12000]))
    return {k: v for k, v in ev.items() if v or k == "kind"}


def us_events(old, today, done_through=None):
    """بيرجّع (الأحداث، نجح ولا لأ). اللي ما اتقراش المرة دي بيتقري المرة الجاية."""
    seen = {e["id"]: e for e in old if not e["id"].startswith("egx:") and e["date"] >= (today - dt.timedelta(days=DAYS)).isoformat()}
    last = max((e["date"] for e in seen.values()), default="")
    start = today - dt.timedelta(days=DAYS)
    todo, ok = {}, True
    if done_through:
        start = max(start, dt.date.fromisoformat(done_through) - dt.timedelta(days=OVERLAP))
    for form, q in QUERIES:
        try:
            for r in hit_rows(search(form, q, start.isoformat(), today.isoformat())):
                if r["id"] not in seen:
                    todo.setdefault(r["id"], r)
        except Exception as e:
            ok = False
            log(f"  SEC search {form} {q} failed: {str(e)[:80]}")
    rows = sorted(todo.values(), key=lambda r: r["date"], reverse=True)
    log(f"  SEC: {len(rows)} new filings to read since {start} (known {len(seen)}, last {last or '-'})")
    if len(rows) > MAX_DOCS:
        ok = False
    end, bad = time.monotonic() + MAX_SECONDS, 0

    def job(r):
        return read_filing(r) if time.monotonic() < end else None
    with cf.ThreadPoolExecutor(6) as ex:
        for f in cf.as_completed([ex.submit(job, r) for r in rows[:MAX_DOCS]]):
            try:
                ev = f.result()
                if ev is None:
                    ok = False
                else:
                    seen[ev["id"]] = ev
            except Exception as e:
                bad += 1
                if bad <= 3:
                    log(f"  SEC document failed: {str(e)[:80]}")
    if bad:
        ok = False
        log(f"  SEC documents failed: {bad}")
    return list(seen.values()), ok


def done_deal(e, exch, today):
    """نموذج 25 بيتنفذ في 10 أيام. السهم لسه مقيد بعدها = النموذج كان لسندات، أو القيد اتنقل، أو التكر بقى لشركة تانية."""
    return e["kind"] in ("form25", "merger") and exch in ("Nasdaq", "NYSE", "CBOE") and (today - dt.date.fromisoformat(e["date"])).days > 15


def us_current(events, tickers, today):
    """أحداث الشركة بالترتيب -> التحذير الساري دلوقتي لكل تكر. tickers: {cik: [(تكر، بورصة)]}"""
    by = {}
    for e in events:
        if e.get("kind"):
            for c in e.get("ciks") or []:
                by.setdefault(int(c), []).append(e)
    out = {}
    for cik, evs in by.items():
        for t, exch in tickers.get(cik, []):
            cur = resolve([e for e in evs if not done_deal(e, exch, today)])
            if cur:
                out[t] = cur
    return out


def resolve(evs):
    """الأقدم للأحدث: إنذار بيفضل لحد «رجعت للالتزام» لنفس السبب، ونقل القيد بيلغي اللي قبله ونموذج 25 بتاعه."""
    live, moved = [], None
    for e in sorted(evs, key=lambda x: (x["date"], x["kind"] in CLEAR)):
        k = e["kind"]
        if k in CLEAR:
            if k == "transfer":
                moved = dt.date.fromisoformat(e["date"])
            why = set(e.get("why") or [])
            live = [x for x in live if k == "regained" and why and x.get("why") and not why & set(x["why"])]
        elif k == "form25" and moved and (dt.date.fromisoformat(e["date"]) - moved).days <= 45:
            continue
        else:
            live.append(e)
    if not live:
        return None
    rank = {"final": 2, "merger": 2, "risk": 1}
    top = max(live, key=lambda e: (rank[LEVEL[e["kind"]]], e["kind"] != "form25", e["date"]))
    e = {"level": LEVEL[top["kind"]], "kind": top["kind"], "date": top["date"], "url": top["url"], "src": top.get("src") or "SEC " + top.get("form", "")}
    for k in ("ex", "why", "by", "title"):
        if top.get(k):
            e[k] = top[k]
    return e


# ---------- البورصة المصرية ----------
EGX_FEED = "https://alborsaanews.com/?" + urllib.parse.urlencode({"s": "شطب", "feed": "rss2"})
TV = "https://scanner.tradingview.com/egypt/scan"
# شركات اسمها عند TradingView بالإنجليزي بس، أو الجرايد بتكتبها باسم تاني
ALIAS = {
    "DGTZ": ["ديجيتايز"], "EFIH": ["إي فاينانس"], "FWRY": ["فوري"], "ACTF": ["أكت فاينانشال"], "CPME": ["كاتليست", "كاتليست بارتنرز"], "PHGC": ["بريميم هيلثكير"],
    "OFH": ["أو بي المالية", "أو بي فاينانشال"], "KORA": ["قرة", "قرة للطاقة"], "LUTS": ["لوتس", "لوتس للتنمية الزراعية"], "FTNS": ["فيتنس برايم"], "GOUR": ["جورميه"], "HALN": ["حالا", "إم إن تي حالا"],
    "MCRO": ["ماكرو", "ماكرو جروب"], "NAPR": ["ناشيونال برنتنج", "الوطنية للطباعة"], "BONY": ["بنيان"], "RMDA": ["راميدا", "العاشر من رمضان للصناعات الدوائية"], "CIRA": ["سيرا", "سيرا للتعليم"],
    "CNFN": ["كونتكت", "كونتكت المالية"], "GTEX": ["جي تكس"], "GDWA": ["جدوى", "جدوى للتنمية الصناعية"], "GGRN": ["جو جرين"], "ACAP": ["إيه كابيتال"], "TAQA": ["طاقة عربية"],
    "PRDC": ["بايونيرز بروبرتيز"], "KRDI": ["نهر الخير"], "IEEC": ["المشروعات الصناعية", "المشروعات الصناعية والهندسية"], "AIDC": ["أرابيا إنفستمنتس"], "SPMD": ["سبيد ميديكال"],
    "MISR": ["إيجي ستون"], "OCAP": ["أو جي كابيتال"], "GTHE": ["جلوبال تيليكوم"], "MOIL": ["ماريدايف"], "ETRS": ["إيجيترانس", "إيجيترانس نوسكو"], "BINV": ["بي إنفستمنتس"],
    "TALM": ["تعليم", "تعليم لخدمات الإدارة"], "VALU": ["فاليو"], "SPRK": ["سبارك"], "UBEE": ["المصرف المتحد"], "VLMR": ["فالمور", "فالمور القابضة"], "NCGC": ["النيل لحليج الأقطان"],
    "SINA": ["سيناء للمنجنيز"], "SNFI": ["سوهاج الوطنية للصناعات الغذائية"], "SMPP": ["الشروق الحديثة", "الشروق الحديثة للطباعة والتغليف"], "WATP": ["الحديثة للمواد العازلة"],
    "SUCE": ["السويس للأسمنت"], "TORA": ["أسمنت طرة", "طرة للأسمنت"], "PACH": ["البويات والصناعات الكيماوية", "باكين"], "NBKE": ["بنك الكويت الوطني"], "TANM": ["تنمية للاستثمار العقاري"],
}
EGX_NOT = re.compile(r"شطب (?:و\w+ )?(?:أسهم خزينة|أسهم الخزينة|السجل|قروض|ديون|مديوني|مخالف|مراقب|سندات|صكوك|شهادات|تراخيص|ترخيص|القضي|الدعو|شركات? (?:وساطة|سمسرة))")


def norm(s):
    s = re.sub(r"[\u064b-\u0652\u0640\u200b-\u200f]", "", str(s))
    s = s.translate(str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ى": "ي", "ة": "ه", "ؤ": "و", "ئ": "ي"}))
    return " ".join(re.findall(r"\w+", s))


def egx_names():
    body = json.dumps({"options": {"lang": "ar"}, "columns": ["name", "description"], "range": [0, 500]}).encode()
    req = urllib.request.Request(TV, data=body, headers={"User-Agent": "Mozilla/5.0", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=25) as r:
        rows = json.loads(r.read().decode("utf-8", "replace")).get("data") or []
    out = {str(x["d"][0]): [x["d"][1]] if re.search(r"[ء-ي]", x["d"][1] or "") else [] for x in rows}
    for t, names in ALIAS.items():
        if t in out:
            out[t] += names
    return {t: [norm(x) for x in v] for t, v in out.items() if v}


def egx_match(title, names):
    """تكر واحد أو None. اسم ناقص بيتقبل لو كلمتين على الأقل، عشان «القاهرة» لوحدها تطابق عشر شركات."""
    quoted = [norm(x) for x in re.findall(r"[“”\"«]([^“”\"«»]{2,60})[“”\"»]", title)]
    whole = f" {norm(title)} "
    hit = set()
    for t, ns in names.items():
        for nm in ns:
            exact = any(q == nm for q in quoted) or (len(nm.split()) >= 2 and f" {nm} " in whole)
            part = any((q + " ").startswith(nm + " ") or (nm + " ").startswith(q + " ") for q in quoted if len(q.split()) >= 2 and len(nm.split()) >= 2)
            if exact or part:
                hit.add(t)
    return hit.pop() if len(hit) == 1 else None


def egx_kind(title):
    if not re.search(r"شطب|الشطب", title) or EGX_NOT.search(title):
        return None
    has = lambda rx: re.search(rx, title)
    if has(r"رفض|ترفض|إلغاء|تلغي|تراجع|تتراجع|العدول|تعدل عن|صرف النظر") and not has(r"تظلم|طعن|التماس"):
        return "cancelled"
    if has(r"[إا]جباري"):
        return "mandatory" if not has(r"تجنب|مهلة|تهدد|مهدد|تحذر|إنذار") else "threat"
    if has(r"تدرس|ترجئ|تؤجل|تأجيل|تتلقى|عرض استحواذ|تناقش|تبحث|تقترح|دراسة|دعوة|مهلة|تهدد|مهدد|تحذر|إنذار|تجنب|تنفي"):
        return "cancelled" if has(r"تنفي") else "threat" if has(r"مهلة|تهدد|مهدد|تحذر|إنذار|تجنب") else "study"
    if has(r"اختياري"):
        return "voluntary"
    return "delist" if has(r"تعتمد|تقرر|توافق|تقر|قرار|تنفيذ|تشطب|شطب أسهم|شطب قيد") else "threat"


def egx_page(page):
    for k in range(2):
        try:
            return news_feed.rss_rows(news_feed.get_text(EGX_FEED + (f"&paged={page}" if page > 1 else ""), 15), news_feed.EGX_SOURCE)
        except Exception as e:
            if k:
                raise
            log(f"  alborsaanews page {page}: {str(e)[:60]}, one retry")
            time.sleep(2)


def egx_events(old, today, back=1):
    """(الأحداث، آخر صفحة قديمة اتقرت). الموقع بيرفض الطلبات الكتير ورا بعض: الصفحة الأولى كل مرة، وصفحتين لورا لحد 6 شهور. back = 0: خلصنا."""
    floor = (today - dt.timedelta(days=DAYS)).isoformat()
    seen = {e["id"]: e for e in old if e["id"].startswith("egx:") and e["date"] >= floor}
    names, lost = egx_names(), []
    for page in [1] + ([back + 1, back + 2] if back else []):
        try:
            rows = egx_page(page)
        except Exception as e:
            if page == 1:
                raise
            log(f"  alborsaanews page {page} failed: {str(e)[:60]}")
            break
        for x in rows:
            kind, date = egx_kind(x["title"]), x["published"][:10]
            if not kind or date < floor:
                continue
            t = egx_match(x["title"], names)
            if not t:
                lost.append(x["title"])
                continue
            seen["egx:" + x["link"]] = {"id": "egx:" + x["link"], "t": t, "date": date, "kind": kind, "url": x["link"], "title": x["title"], "src": x["source"]}
        if page > 1:
            back = 0 if not rows or rows[-1]["published"][:10] < floor or page >= 14 else page
            if not back:
                break
        time.sleep(3)
    for x in dict.fromkeys(lost):
        log(f"::notice::خبر شطب مصري ما اتعرفش تكر شركته: {x}")
    return list(seen.values()), back


def egx_current(events):
    by = {}
    for e in events:
        by.setdefault(e["t"], []).append(e)
    return {t: c for t, v in by.items() for c in [resolve(v)] if c}


def load(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save(path, doc):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        f.write(json.dumps(doc, ensure_ascii=False, indent=0, sort_keys=True))
    os.replace(path + ".tmp", path)


def main():
    pub, state = load(OUT), load(LOG)
    now = dt.datetime.now(dt.timezone.utc)
    stamp, today = now.strftime("%Y-%m-%dT%H:%M:%SZ"), now.date()
    old = state.get("events") or []
    checked, us, eg = dict(pub.get("checked") or {}), pub.get("us") or {}, pub.get("egx") or {}
    ev_us = [e for e in old if not e["id"].startswith("egx:")]
    ev_eg = [e for e in old if e["id"].startswith("egx:")]
    try:
        tickers = {}
        co = json.loads(sec_get("https://www.sec.gov/files/company_tickers_exchange.json"))
        at = [co["fields"].index(k) for k in ("cik", "ticker", "exchange")]
        for v in co["data"]:
            tickers.setdefault(int(v[at[0]]), []).append((str(v[at[1]]).upper(), v[at[2]]))
        ev_us, ok = us_events(old, today, state.get("usThrough"))
        if ok or ev_us:             # البحث وقع ومفيش سجل محفوظ: المنشور يفضل زي ما هو
            us = us_current(ev_us, tickers, today)
        if ok:
            checked["us"], state["usThrough"] = stamp, today.isoformat()
    except Exception as e:
        log(f"::warning::أخبار الشطب الأمريكي ما اتقرتش: {str(e)[:100]}")
    try:
        ev_eg, state["egxBack"] = egx_events(old, today, state.get("egxBack", 1))
        eg = egx_current(ev_eg)
        checked["egx"] = stamp
    except Exception as e:
        log(f"::warning::أخبار الشطب المصري ما اتقرتش: {str(e)[:100]}")
    save(OUT, {"checked": checked, "days": DAYS, "us": us, "egx": eg})
    save(LOG, {"usThrough": state.get("usThrough"), "egxBack": state.get("egxBack", 1), "events": sorted(ev_us + ev_eg, key=lambda e: (e["date"], e["id"]))})
    n = {}
    for v in us.values():
        n[v["kind"]] = n.get(v["kind"], 0) + 1
    log(f"  delisting: US {len(us)} tickers {n} · EGX {len(eg)} {({t: v['kind'] for t, v in eg.items()})}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
