"""إفصاحات SEC في آخر 30 يوم لأسهم الفحص وأسهم الحركة: data/api/filings.json.

خانة «حلّل» بتسأل SEC لحظياً عن طريق الـWorker. لما SEC ترفض الـWorker، بتقرا الملف ده بدلها وبتكتب وقت القراية.

كل فحص كامل:
  1) أسهم الحركة (gainers / small caps / most active / losers) وأسهم A/B: كل مرة، لأنها اللي بتتكتب في الخانة
     واللي عليها خطة (علامة الاستحواذ في takeovers.py بتتقري من نفس الرد).
  2) باقي أسهم اللوحة بالدور، الأقدم قراية الأول، لحد BUDGET طلب.
  3) أسهم Advanced بتتسجل من نفس الرد اللي adv_scan جابه (note)، من غير طلب زيادة.
  4) نماذج الطرح لكل شركات أمريكا (market): فهرس SEC اليومي لآخر 30 يوم، وقايمة النهارده اللحظية.
     كده أي تكر يتكتب في الخانة يبان له الطرح، حتى لو مش في الفحص. بنود 8-K من قايمة النهارده بس، وبتتجمع مع الأيام.
القراية القديمة بتفضل بوقتها هي. السهم اللي SEC ما ردّتش عليه ما بيتكتبش إنه «مفيش إفصاحات».
"""
import datetime as dt
import html
import json
import os
import re

FILE = os.path.join("data", "api", "filings.json")
LISTS = ("day_gainers", "small_cap_gainers", "most_actives", "day_losers")
DAYS = 30
BUDGET = 300
KEEP_HOURS = 96          # أقدم من كده بتتشال
MAX_FAILS = 4            # رفض ورا بعض: نقف ونسيب SEC
SKIP = {"3", "4", "5", "144", "3/A", "4/A", "5/A", "144/A"}      # تعاملات المطّلعين، القواعد هنا مش بتقراها
MAX_ROWS = 60
OFFER = re.compile(r"^(424B\d|S-1|S-3|S-3ASR|F-1|F-3|F-3ASR)(/A)?$")
CURRENT = ("424B", "S-1", "S-3", "F-1", "F-3", "8-K")
PAGES = 20               # 100 إفصاح في الصفحة: الـ424B2 بتاعة سندات البنوك لوحدها فوق 600 في اليوم
IDX = re.compile(r"^(\S+)\s.*?\s(\d{1,10})\s+(\d{8}|\d{4}-\d\d-\d\d)\s+edgar/\S+\s*$")


def _now():
    return dt.datetime.now(dt.timezone.utc)


def _iso(d):
    return d.strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse(s):
    try:
        return dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None


def rows_of(rec, now=None):
    """صفوف آخر 30 يوم من filings.recent، بنفس حقول /stock في الـWorker."""
    since = ((now or _now()).date() - dt.timedelta(days=DAYS)).isoformat()
    g = lambda k, i: (rec.get(k) or [])[i] if i < len(rec.get(k) or []) else None
    out = []
    for i, form in enumerate(rec.get("form") or []):
        filed = g("filingDate", i)
        if not filed or filed < since or str(form).upper() in SKIP:
            continue
        out.append({"form": form, "filed": filed, "accepted": g("acceptanceDateTime", i), "items": g("items", i) or ""})
    return out[:MAX_ROWS]


def parse_index(text):
    """سطور form.YYYYMMDD.idx: (النموذج، CIK، التاريخ) لنماذج الطرح بس."""
    out = []
    for line in text.splitlines():
        m = IDX.match(line)
        if m and OFFER.match(m.group(1)):
            d = m.group(3)
            out.append((m.group(1), int(m.group(2)), d if "-" in d else f"{d[:4]}-{d[4:6]}-{d[6:]}", ""))
    return out


def parse_current(xml):
    """قايمة SEC اللحظية (atom): (النموذج، CIK، التاريخ، بنود 8-K)، وعدد كل الإفصاحات في الصفحة، وأقدم تاريخ فيها."""
    dates = []
    out, entries = [], re.findall(r"<entry>(.*?)</entry>", xml, re.S)
    for e in entries:
        form = re.search(r'<category[^>]*\bterm="([^"]+)"', e)
        cik = re.search(r"<title>.*?\((\d{10})\)", e, re.S)
        body = html.unescape((re.search(r"<summary[^>]*>(.*?)</summary>", e, re.S) or [None, ""])[1])
        filed = re.search(r"Filed:\s*(?:</b>)?\s*(\d{4}-\d\d-\d\d)", body)
        if not (form and cik and filed):
            continue
        dates.append(filed.group(1))
        f = form.group(1).upper()
        items = ",".join(re.findall(r"Item\s+(\d+\.\d\d)", body))
        if OFFER.match(f) or (f.startswith("8-K") and re.search(r"\b(3\.02|1\.03)\b", items)):
            out.append((f, int(cik.group(1)), filed.group(1), items))
    return out, len(entries), min(dates, default="")


class Feed:
    def __init__(self, site, now=None, deals=None):
        self.deals = deals       # takeovers.Takeovers: بياخد من نفس الرد إفصاحات صفقات الاستحواذ
        self.path = os.path.join(site, FILE)
        self.now = now or _now()
        self.stocks = {}
        try:
            with open(self.path, encoding="utf-8") as f:
                doc = json.load(f)
        except (OSError, ValueError):
            doc = {}
        old, mk = doc.get("stocks") or {}, doc.get("market") or {}
        since = (self.now.date() - dt.timedelta(days=DAYS)).isoformat()
        # market: at = آخر مرة القايمة اللحظية والفهرس اتقروا كاملين. byCik: {"CIK": [[form, filed, items]]}
        self.market = {"at": mk.get("at"), "days": [d for d in mk.get("days") or [] if d >= since],
                       "byCik": {c: k for c, v in (mk.get("byCik") or {}).items() for k in [[x for x in v if x[1] >= since]] if k}}
        floor = self.now - dt.timedelta(hours=KEEP_HOURS)
        for t, v in old.items():
            at = _parse((v or {}).get("at"))
            if at and at >= floor:
                self.stocks[t] = v

    def note(self, t, rec, cik=None):
        self.stocks[t] = {"at": _iso(_now()), "rows": rows_of(rec, self.now)}
        if self.deals is not None and cik:
            self.deals.note(t, rec, cik)

    def refresh(self, movers, board, skip, cik_of, get, log=print):
        """movers كل مرة، وبعدهم board بالدور. skip: أسهم هتتقري بعدين في نفس الرن."""
        movers = list(dict.fromkeys(movers))
        seen = set(movers)
        turn = sorted((t for t in dict.fromkeys(board) if t not in seen and t not in skip),
                      key=lambda t: (self.stocks.get(t) or {}).get("at") or "")
        done = fails = 0
        for t in (movers + turn)[:BUDGET]:
            cik = cik_of(t)
            if not cik:
                continue
            try:
                sub = get("https://data.sec.gov/submissions/CIK%010d.json" % int(cik))
                self.note(t, (sub.get("filings") or {}).get("recent") or {}, cik)
                done, fails = done + 1, 0
            except Exception as e:
                fails += 1
                if fails >= MAX_FAILS:
                    log(f"  إفصاحات SEC: وقفنا بعد {fails} رفض ورا بعض ({str(e)[:80]})")
                    break
        log(f"  إفصاحات SEC: اتقرا {done} سهم (الأولوية لـ{len(movers)} سهم من قوايم الحركة وA/B)")
        return done

    def _add(self, rows):
        """أحدث إفصاح من كل نموذج لكل شركة: البنوك بتنزّل مئات الـ424B2 في الشهر."""
        for form, cik, filed, items in rows:
            v = self.market["byCik"].setdefault(str(cik), [])
            same = next((x for x in v if x[0] == form and x[2] == items), None)
            if same is None:
                v.append([form, filed, items])
            elif filed > same[1]:
                same[1] = filed

    def read_market(self, get_json, get_text, log=print):
        """نماذج الطرح لكل السوق. at بيتجدد بس لو مفيش يوم ناقص والقايمة اللحظية اتقرت كلها."""
        today, since = self.now.date(), self.now.date() - dt.timedelta(days=DAYS)
        started, ok, new = _iso(_now()), True, 0
        try:
            days = {}
            for y, q in sorted({(d.year, (d.month + 2) // 3) for d in (since, today)}):
                base = f"https://www.sec.gov/Archives/edgar/daily-index/{y}/QTR{q}/"
                for it in get_json(base + "index.json")["directory"]["item"]:
                    m = re.fullmatch(r"form\.(\d{4})(\d\d)(\d\d)\.idx", it.get("name") or "")
                    if m and "-".join(m.groups()) >= since.isoformat():
                        days["-".join(m.groups())] = base + it["name"]
            for d in sorted(set(days) - set(self.market["days"])):
                self._add(parse_index(get_text(days[d])))
                self.market["days"].append(d)
                new += 1
        except Exception as e:
            ok = False
            log("  إفصاحات الطرح: الفهرس اليومي ما اتقراش كله (%s)" % str(e)[:80])
        # القايمة بترجع لأيام ورا: نقف عند آخر يوم الفهرس غطّاه. بنود 8-K مش في الفهرس، فبتقف عند آخر قراية كاملة
        seen, last = 0, max(self.market["days"], default="")
        prev = _parse(self.market["at"])
        stop8 = (prev - dt.timedelta(days=1)).date().isoformat() if prev else ""
        for form in CURRENT:
            try:
                for page in range(PAGES):
                    rows, count, oldest = parse_current(get_text("https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent&type=%s&owner=include&count=100&start=%d&output=atom" % (form, page * 100)))
                    self._add(rows)
                    seen += count
                    if count < 100 or (oldest and oldest <= (stop8 if form == "8-K" else last)):
                        break
                else:
                    if form != "8-K":
                        ok = False
            except Exception as e:
                ok = False
                log("  إفصاحات الطرح: قايمة %s اللحظية ما اتقرتش (%s)" % (form, str(e)[:80]))
        if ok and self.market["days"]:
            self.market["at"] = started
        log("  إفصاحات الطرح لكل السوق: %d يوم جديد من الفهرس (%d محفوظ) · %d إفصاح لحظي · %d شركة · %s" % (
            new, len(self.market["days"]), seen, len(self.market["byCik"]), "كاملة" if ok else "ناقصة"))
        return ok

    def save(self, write):
        if self.stocks or self.market["byCik"]:
            write(self.path, {"days": DAYS, "stocks": self.stocks, "market": self.market})
