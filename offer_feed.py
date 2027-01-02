#!/usr/bin/env python3
"""أخبار طرح أسهم جديدة لكل سهم: data/offers.json. الصفحة بتقراه وبتكتب تحذير على السهم في كل المودات.

الأمريكي (آخر 30 يوم): إفصاحات SEC نفسها، وبنقرا صفحة الغلاف عشان نعرف هي إيه:
  - 424B: بيع أسهم اتسعّر (priced)، أو برنامج بيع على دفعات في السوق (atm)
  - S-1 / F-1: طرح متقدّم ولسه ما تمّش (filed)، وRW بيسحبه
  - 8-K بند 3.02: بيع أسهم خاص لمستثمرين مقابل فلوس (private)
  مش بيتحسب: السندات، وبيع مساهم حالي لأسهمه، والطرح الأول لشركة بتدخل البورصة، وS-3 لوحده (تصريح بالبيع في المستقبل، مش طرح)
المصري لسه مش هنا: التركيز دلوقتي على السوق الأمريكي.

data/offers_log.json: كل اللي اتقرا قبل كده، عشان الإفصاح ما يتقراش مرتين. الصفحة مش بتحمّله.
مصدر وقع = آخر تحذيرات منشورة بتفضل، ووقت آخر قراية ناجحة (checked) ما بيتغيرش.
"""
import concurrent.futures as cf
import datetime as dt
import json
import os
import re
import sys
import time

import delist_feed as D

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "data", "offers.json")
LOG = os.path.join(HERE, "data", "offers_log.json")
DAYS = 30
OVERLAP = 3
MIN_PRIVATE = 1e6
MAX_DOCS, MAX_SECONDS = 2500, 420
# 424B3 و424B7 برّه عن قصد: اتراجع 900 إفصاح، والنوعين دول بيع مساهمين واندماجات وسندات بنوك
FORMS = ("424B1", "424B4", "424B5", "S-1", "S-1/A", "F-1", "F-1/A", "RW")
QUERIES = tuple((f, "") for f in FORMS) + (("8-K", '"Item 3.02"'),)
LISTED = ("Nasdaq", "NYSE", "CBOE")
LEVEL = {"priced": "now", "private": "now", "atm": "now", "filed": "plan"}
DUMP = None                     # ci/check_offers.py بيجمع فيه النصوص
log = D.log

STOCK = r"(?:common stock|ordinary shares?|common shares?|american depositary shares|\bADSs?\b|pre-funded warrants|class [ab] shares|voting shares)"
DEBT = r"\b(?:notes? due|senior notes|subordinated notes|debentures|bonds due|medium-term notes|preferred stock|preferred shares|preference shares)\b"
NOT_SHARES = r"convertible (?:senior |promissory |secured )*notes?|promissory notes?|debentures?|merger agreement|agreement and plan of merger|business combination|consideration for the acquisition|membership interests"
NUM = r"(\d[\d,]*(?:\.\d+)?)"


def number(s, unit=""):
    v = float(s.replace(",", ""))
    return v * {"b": 1e9, "m": 1e6}.get((unit or "")[:1].lower(), 1)


def figures(text, kind):
    """سعر السهم في الطرح وقيمة الطرح، زي ما هم مكتوبين. مش واضحين = مش بيتكتبوا."""
    out = {}
    m = re.search(r"(?:public |combined |purchase |offering )+price (?:of|is|was|equal to) (?:US)?\$" + NUM + r" per (?:share|ADS|ordinary share|common share|class a ordinary share)", text, re.I)
    if m and kind == "priced" and 0 < number(m.group(1)) < 5000:
        out["px"] = number(m.group(1))
    rx = (r"(?:aggregate (?:gross )?(?:offering|sales) (?:price|amount|proceeds)|\bsell)[^.$]{0,60}(?:US)?\$" + NUM + r"( [mb]illion)?" if kind == "atm"
          else r"gross proceeds (?:to (?:us|the company)[^.$]{0,40})?(?:of |are |is |will be |were |was )?(?:expected to be )?(?:approximately |up to |about )*(?:US)?\$" + NUM + r"( [mb]illion)?")
    m = (re.search(r"\bup to (?:US)?\$" + NUM + r"( [mb]illion)?", text[:4000], re.I) if kind == "atm" else None) or re.search(rx, text, re.I)
    if m:
        v = number(m.group(1), (m.group(2) or "").strip())
        if 1e5 <= v <= 1e11:
            out["usd"] = round(v)
    return out


def classify(text, form):
    """نوع الطرح، أو None لو مش أسهم جديدة بتتباع. text: النص من غير HTML."""
    if form.startswith("8-K"):
        # بند 1.01 فيه تفاصيل العقد، و3.02 كتير بيقول «راجع بند 1.01»
        m = re.search(r"Item\s*1\.01\.?\s", text, re.I) or re.search(r"Item\s*3\.02\.?\s", text, re.I)
        if not m or not re.search(r"Item\s*3\.02", text, re.I):
            return None
        body = text[m.end():m.end() + 9000]
        stock, other = re.search(STOCK + r"|(?<!preferred )\bshares of (?:the company's|its) common", body, re.I), re.search(DEBT + "|" + NOT_SHARES, body, re.I)
        if not stock or (other and other.start() < stock.start()):
            return None
        if re.search(r"equity line|right,? but not the obligation,? to (?:sell|issue|direct)|committed equity|equity facility", body[:1800], re.I):
            return "atm"
        # شركة استحواذ لسه داخلة البورصة، أو مبادلة، أو شراء شركة: مش بيع أسهم جديدة بفلوس
        if re.search(r"initial public offering|\bIPO\b|exchange agreement|equity interests|outstanding shares of (?:common|capital) stock of|\bacquisition\b|lock-up agreements|collaboration|licen[sc]e agreement", body[:1500], re.I):
            return None
        sale = re.search(r"private placement|securities purchase agreement|subscription agreements?|registered direct|\bPIPE\b|(?:share|stock) purchase agreement", body[:2500], re.I) and re.search(r"(?:issu|sell|sold|sale|purchase)[^.]{0,250}\b(?:shares|units|warrants)\b", body[:2500], re.I)
        cash = re.search(r"gross proceeds|aggregate (?:cash )?(?:purchase price|proceeds)|net proceeds|purchase price (?:of|per)", body, re.I)
        return "private" if sale and cash else None
    if form.startswith(("S-1", "F-1")):     # الغلاف بعد صفحة التسجيل وجدول العناوين
        m = re.search(r"subject to completion|(?:preliminary )?prospectus is not complete|preliminary prospectus", text, re.I)
        text = text[m.start():] if m else text
    cover = text[:9000]
    if re.search(r"prospectus supplement no\.? ?\d+", cover[:2500], re.I) and not re.search(r"sales agreement|at[- ]the[- ]market offering", cover, re.I):
        return None                     # تحديث متكرر لنشرة قديمة، مش طرح جديد
    stock, debt = re.search(STOCK, cover, re.I), re.search(DEBT, cover, re.I)
    if not stock or (debt and debt.start() < stock.start()):
        return None
    if re.search(r"prospectus (?:supplement )?relates to the (?:offer and |potential |proposed |possible )*(?:resale|sale or other disposition|resale or other disposition)", cover, re.I) and not re.search(r"\bwe are offering\b", cover[:3500], re.I):
        return None
    if re.search(r"selling (?:stock|share|security)\s?-?holders?[^.]{0,160}\b(?:is|are) offering", cover[:4000], re.I) and not re.search(r"\bwe are offering\b", cover[:4000], re.I):
        return None
    ours = re.search(r"\bwe (?:are|may) (?:offer|sell)\w*|\b(?:we are|is) (?:hereby )?(?:offering|selling)\b|being offered by us|offered by (?:us|the company)|we have entered into", cover, re.I)
    if re.search(r"\bselling (?:stock|share|security|securit(?:y|ies))\s?-?holders?\b|\bresale\b", cover, re.I) and not ours:
        return None
    if re.search(r"initial public offering of|\bour initial public offering|this is (?:the|an|our) initial public|no public market for our|prior to this offering,? there (?:has been|was) no", cover, re.I):
        return None
    if re.search(r"exchange[- ]traded (?:fund|product)|shares of beneficial interest|\bthe \"?sponsor\"? of the trust|closed-end", cover, re.I):
        return None
    if form.startswith(("S-1", "F-1")):
        return "filed"
    if re.search(r"at[- ]the[- ]market offering|\"?at the market\"? (?:offering|program)|equity distribution agreement|(?:open market|ATM) sales? agreement|sales agreement|from time to time through", cover, re.I):
        return "atm"
    return "priced"


def rows_of(hits, form):
    """صف لكل إفصاح. الفهرس بيرجّع الملف الأساسي ومرفقاته، وإحنا عايزين الأساسي."""
    out = {}
    for h in hits:
        s, (adsh, _, name) = h.get("_source") or {}, str(h.get("_id") or "").partition(":")
        if not adsh or not s.get("ciks"):
            continue
        if form == "8-K" and "3.02" not in (s.get("items") or []):
            continue
        main = str(s.get("file_type") or "").upper() == form
        if adsh not in out or main:
            out[adsh] = {"id": adsh, "ciks": [int(c) for c in s["ciks"]], "form": str(s.get("form") or form), "date": s.get("file_date"), "name": name}
    return list(out.values())


def excerpt(text, form):
    m = re.search(r"Item\s*1\.01\.?\s|Item\s*3\.02\.?\s" if form.startswith("8-K") else r"subject to completion|preliminary prospectus", text, re.I) if not form.startswith("424B") else None
    return text[m.start() if m else 0:][:3000]


def read_filing(r):
    url = "https://www.sec.gov/Archives/edgar/data/%d/%s/%s" % (r["ciks"][-1], r["id"].replace("-", ""), r["name"])
    ev = {"id": r["id"], "date": r["date"], "kind": "withdrawn" if r["form"] == "RW" else None}
    if r["form"] != "RW":
        text = D.plain(D.sec_get(url))
        ev["kind"] = classify(text, r["form"])
        if ev["kind"]:
            ev.update(figures(text[:14000], ev["kind"]))
        if ev["kind"] == "private" and ev.get("usd", MIN_PRIVATE) < MIN_PRIVATE:
            ev = {"id": r["id"], "date": r["date"], "kind": None}     # بيع صغير لمدير أو مستثمر واحد، مش خبر طرح
        if DUMP is not None:
            DUMP[r["id"]] = [r["form"], r["date"], r["ciks"], ev, excerpt(text, r["form"])]
    if ev["kind"]:
        ev.update(ciks=r["ciks"], form=r["form"], url=url)
    return ev


def us_events(old, today, tickers, done_through=None):
    """بيرجّع (الأحداث، نجح ولا لأ). اللي ما اتقراش المرة دي بيتقري المرة الجاية."""
    floor = today - dt.timedelta(days=DAYS)
    seen = {e["id"]: e for e in old if e["date"] >= floor.isoformat()}
    start = max(floor, dt.date.fromisoformat(done_through) - dt.timedelta(days=OVERLAP)) if done_through else floor
    todo, ok = {}, True
    for form, q in QUERIES:
        try:
            for r in rows_of(D.search(form, q, start.isoformat(), today.isoformat()), form):
                if r["id"] not in seen and any(c in tickers for c in r["ciks"]):
                    todo.setdefault(r["id"], r)
        except Exception as e:
            ok = False
            log(f"  SEC search {form} failed: {str(e)[:80]}")
    rows = sorted(todo.values(), key=lambda r: r["date"], reverse=True)
    log(f"  SEC: {len(rows)} new offering filings to read since {start} (known {len(seen)})")
    if len(rows) > MAX_DOCS:
        ok = False
    end, bad = time.monotonic() + MAX_SECONDS, 0
    with cf.ThreadPoolExecutor(6) as ex:
        for f in cf.as_completed([ex.submit(lambda r: read_filing(r) if time.monotonic() < end else None, r) for r in rows[:MAX_DOCS]]):
            try:
                ev = f.result()
                if ev is None:
                    ok = False
                else:
                    seen[ev["id"]] = ev
            except Exception as e:
                ok, bad = False, bad + 1
                if bad <= 3:
                    log(f"  SEC document failed: {str(e)[:80]}")
    if bad:
        log(f"  SEC documents failed: {bad}")
    return list(seen.values()), ok


def resolve(evs):
    """أحدث طرح ساري. اللي اتباع فعلاً قبل اللي لسه متقدّم، والسحب بيلغي الطلب اللي قبله."""
    live = []
    for e in sorted(evs, key=lambda x: (x["date"], x["kind"] == "withdrawn")):
        if e["kind"] == "withdrawn":
            live = [x for x in live if x["kind"] != "filed"]
        elif e["kind"] in LEVEL:
            live.append(e)
    if not live:
        return None
    top = max(live, key=lambda e: (LEVEL[e["kind"]] == "now", e["kind"] != "atm", e["date"], "px" in e))
    out = {"level": LEVEL[top["kind"]], "kind": top["kind"], "date": top["date"], "url": top["url"], "src": "SEC " + top["form"]}
    out.update({k: top[k] for k in ("px", "usd") if top.get(k)})
    return out


def us_current(events, tickers):
    by, out = {}, {}
    for e in events:
        for c in e.get("ciks") or [] if e.get("kind") else []:
            by.setdefault(int(c), []).append(e)
    for cik, evs in by.items():
        cur = resolve(evs)
        for t in tickers.get(cik, []) if cur else []:
            out[t] = cur
    return out


def main():
    pub, state = D.load(OUT), D.load(LOG)
    now = dt.datetime.now(dt.timezone.utc)
    stamp, today = now.strftime("%Y-%m-%dT%H:%M:%SZ"), now.date()
    old = state.get("events") or []
    checked, us = dict(pub.get("checked") or {}), pub.get("us") or {}
    ev_us = old
    try:
        co, tickers = json.loads(D.sec_get("https://www.sec.gov/files/company_tickers_exchange.json")), {}
        at = [co["fields"].index(k) for k in ("cik", "ticker", "exchange")]
        for v in co["data"]:
            if v[at[2]] in LISTED:
                tickers.setdefault(int(v[at[0]]), []).append(str(v[at[1]]).upper())
        ev_us, ok = us_events(old, today, tickers, state.get("usThrough"))
        if ok or ev_us:
            us = us_current(ev_us, tickers)
        if ok:
            checked["us"], state["usThrough"] = stamp, today.isoformat()
    except Exception as e:
        log(f"::warning::أخبار الطرح الأمريكي ما اتقرتش: {str(e)[:100]}")
    D.save(OUT, {"checked": checked, "days": DAYS, "us": us})
    D.save(LOG, {"usThrough": state.get("usThrough"), "events": sorted(ev_us, key=lambda e: (e["date"], e["id"]))})
    n = {}
    for v in us.values():
        n[v["kind"]] = n.get(v["kind"], 0) + 1
    log(f"  offerings: US {len(us)} tickers {n}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
