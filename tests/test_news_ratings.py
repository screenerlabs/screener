"""تقييمات Claude للأخبار: اللي شكله غلط أو فيه نصيحة ما يوصلش للصفحة، والأخبار تفضل شغالة من غيرها."""
import datetime as dt
import os
import re
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import news_feed           # noqa: E402
import news_ratings as nr  # noqa: E402

NOW = dt.datetime(2026, 12, 22, 17, 0, tzinfo=dt.timezone.utc)
HEAD = "JP Morgan Downgrades W.P. Carey to Neutral, Lowers Price Target to $75"


def rating(**kw):
    r = {"id": nr.news_id("WPC", HEAD), "imp": "medium", "dir": "down", "basis": "headline", "at": "2026-12-22T16:00:00+00:00",
         "why_ar": "بنك كبير خفّض رأيه في السهم والسعر المستهدف مع بعض.", "why_en": "A large bank cut both its rating and its price target."}
    r.update(kw)
    return r


class Validate(unittest.TestCase):
    def test_a_good_rating_passes(self):
        self.assertIsNone(nr.problem(rating()))

    def test_normal_words_about_buying_are_not_advice(self):
        self.assertIsNone(nr.problem(rating(why_ar="الشركة بتشتري شركة تانية، وCiti رفع التقييم لشراء.", why_en="Citi upgraded it to a Buy rating.")))

    def test_bad_ratings_are_refused(self):
        for kw in ({"imp": "huge"}, {"dir": "moon"}, {"basis": "guess"}, {"id": "WPC"}, {"at": "today"}, {"why_en": ""},
                   {"why_ar": None}, {"why_ar": "English only"}, {"why_en": "x" * 241}, {"why_en": "<b>hi</b>"},
                   {"why_en": "see https://x.co"}, {"why_en": "You should buy it"}, {"why_ar": "اشتري السهم قبل الفتح"},
                   {"why_ar": "ننصح بالدخول"}):
            self.assertIsNotNone(nr.problem(rating(**kw)), kw)
        self.assertIsNotNone(nr.problem("text"))

    def test_missing_or_broken_file_means_no_ratings(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "r.json")
            self.assertEqual(nr.load(p), {})
            for text in ("{broken", "[]", '{"ratings": 3}'):
                with open(p, "w") as f:
                    f.write(text)
                self.assertEqual(nr.load(p), {}, text)


class Explain(unittest.TestCase):
    def test_longer_explanation_is_optional_and_checked_like_the_reason(self):
        more = {"more_ar": "شرح أطول للخبر.", "more_en": "A longer explanation."}
        self.assertIsNone(nr.problem(rating(**more)))
        self.assertEqual(nr.public(rating(**more))["more_ar"], more["more_ar"])
        self.assertNotIn("more_ar", nr.public(rating()))
        for kw in ({"more_ar": None}, {"more_ar": "English"}, {"more_en": "x" * 701}, {"more_en": "You should buy it"}, {"more_en": "see www.x.co"}):
            self.assertIsNotNone(nr.problem(rating(**{**more, **kw})), kw)


EGX_RSS = """<rss><channel>
<item><title>تراجع مؤشرات البورصة المصرية بنهاية التعاملات</title><link>https://alborsaanews.com/a</link><pubDate>Tue, 22 Dec 2026 12:00:00 +0000</pubDate>
<description><![CDATA[<p>تراجعت مؤشرات البورصة المصرية بنهاية تعاملات اليوم وسط ضغوط بيع على الأسهم القيادية.</p><p>المقال تراجع ظهرت أولاً على <a href="x">جريدة البورصة</a>.</p>]]></description></item>
<item><title>سعر الذهب اليوم بالبورصة المصرية</title><link>https://alborsaanews.com/b</link><pubDate>Tue, 22 Dec 2026 13:00:00 +0000</pubDate></item>
<item><title>توسعات مصنع سيارات</title><link>https://alborsaanews.com/c</link><pubDate>Tue, 22 Dec 2026 11:00:00 +0000</pubDate></item>
<item><title>البورصة المصرية بلا تاريخ</title><link>https://alborsaanews.com/d</link></item>
</channel></rss>"""


class Market(unittest.TestCase):
    def row(self, title, hours, **kw):
        return dict({"title": title, "published": (NOW - dt.timedelta(hours=hours)).isoformat(), "source": "Nasdaq", "link": "https://x.co/a", "summary": ""}, **kw)

    def test_market_stories_come_first_then_newest_without_repeats(self):
        rows = [self.row(f"Senator number{i} comments{i} politics{i}", 1 + i / 10) for i in range(12)]
        rows += [self.row("Wall Street ends modestly lower today", 20), self.row("Wall Street ends modestly lower", 19),
                 self.row("Stocks tumble long ago", 24 * 5), self.row("Stocks chatter", 1, source="Twitter/@x"), {"title": "Fed no date"}]
        got = [x["headline"] for x in news_feed.pick_market(rows, NOW)]
        self.assertEqual(len(got), news_feed.MARKET_MAX)
        self.assertEqual(got[-1], "Wall Street ends modestly lower")
        self.assertEqual(got[0], "Senator number0 comments0 politics0")
        self.assertFalse({"Stocks tumble long ago", "Stocks chatter", "Wall Street ends modestly lower today"} & set(got))

    def test_egypt_takes_the_market_section_and_only_market_stories_from_the_rest(self):
        real = news_feed.get_text
        try:
            news_feed.get_text = lambda u: (EGX_RSS if u == news_feed.EGX_URLS[1] else "<rss><channel></channel></rss>").encode()
            rest = news_feed.pick_market(news_feed.egx_rows(), NOW, news_feed.EGX_WORDS)
            news_feed.get_text = lambda u: EGX_RSS.encode()
            both = news_feed.pick_market(news_feed.egx_rows(), NOW, news_feed.EGX_WORDS)
        finally:
            news_feed.get_text = real
        self.assertEqual([x["headline"] for x in rest], ["تراجع مؤشرات البورصة المصرية بنهاية التعاملات"])
        self.assertEqual(rest[0]["brief"], "تراجعت مؤشرات البورصة المصرية بنهاية تعاملات اليوم وسط ضغوط بيع على الأسهم القيادية.")
        self.assertEqual([x["headline"] for x in both], ["تراجع مؤشرات البورصة المصرية بنهاية التعاملات", "توسعات مصنع سيارات"])

    def test_brief_drops_links_markup_and_repeats_of_the_headline(self):
        self.assertEqual(news_feed.brief("https://x.com/a/status/1?s=20"), "")
        self.assertEqual(news_feed.brief("<p>Shares fell after the regulator opened a formal &amp; wide inquiry.</p> https://x.co"), "Shares fell after the regulator opened a formal & wide inquiry.")
        h = "A long enough headline that is repeated in the summary"
        self.assertEqual(news_feed.brief(h + ".", h), "")
        self.assertLessEqual(len(news_feed.brief("word " * 300)), news_feed.BRIEF_MAX + 1)

    def test_market_news_is_listed_for_rating_and_keeps_its_rating(self):
        m = {"MARKET-US": {"name": "US stock market as a whole", "items": [{"headline": "Stocks fall", "brief": "Why they fell"}]}}
        todo = nr.todo({"market": m, "tickers": {}}, {})
        self.assertEqual([(x["t"], x["brief"]) for x in todo], [("MARKET-US", "Why they fell")])
        r = rating(id=todo[0]["id"])
        self.assertEqual(news_feed.attach_ratings(m, {r["id"]: r}, {}), 1)
        again = {"MARKET-US": {"items": [{"headline": "Stocks fall"}]}}
        self.assertEqual(news_feed.attach_ratings(again, {}, {"market": m}), 1)

    def test_a_dead_source_keeps_the_last_market_news_and_says_so(self):
        real, now = news_feed.get_json, dt.datetime.now(dt.timezone.utc)
        def down(*a, **k): raise OSError("down")
        real_text, news_feed.get_text = news_feed.get_text, lambda *a, **k: EGX_RSS.encode()
        news_feed.get_json = down
        try:
            old = {"market": {"MARKET-US": {"checked": "T", "items": [{"at": now.isoformat(), "headline": "Before"}, {"at": "2026-01-01T00:00:00+00:00", "headline": "Old"}]}}}
            got = news_feed.market_news(old)
            rec, eg = got["MARKET-US"], got["MARKET-EGX"]
        finally:
            news_feed.get_json, news_feed.get_text = real, real_text
        self.assertNotIn("failed", eg)           # سوق واقع ما يوقّعش التاني
        self.assertEqual((rec["failed"], rec["checked"], [x["headline"] for x in rec["items"]]), (True, "T", ["Before"]))


class Merge(unittest.TestCase):
    def test_first_rating_stays_and_old_ones_expire(self):
        first, old = rating(), rating(id="a" * 16, at="2026-12-01T00:00:00+00:00")
        rows, bad = nr.merge({first["id"]: first, old["id"]: old}, [rating(imp="high"), rating(id="b" * 16, imp="x")], NOW)
        self.assertEqual({i: r["imp"] for i, r in rows.items()}, {first["id"]: "medium"})
        self.assertEqual(bad, [("b" * 16, "bad importance")])


class Feed(unittest.TestCase):
    def tick(self):
        return {"WPC": {"items": [{"headline": HEAD, "link": "x"}, {"headline": "Other", "link": "y"}]}}

    def test_rating_lands_on_its_own_headline_only(self):
        t, r = self.tick(), rating(extra="not published")
        self.assertEqual(news_feed.attach_ratings(t, {r["id"]: r}, {}), 1)
        self.assertEqual(set(t["WPC"]["items"][0]["ai"]), {"imp", "dir", "why_ar", "why_en", "basis", "at", "about"})
        self.assertNotIn("ai", t["WPC"]["items"][1])
        self.assertEqual([x["headline"] for x in nr.todo({"tickers": t}, {})], ["Other"])

    def test_published_rating_survives_when_the_ratings_file_is_unavailable(self):
        old, new = self.tick(), self.tick()
        news_feed.attach_ratings(old, {rating()["id"]: rating()}, {})
        self.assertEqual(news_feed.attach_ratings(new, {}, {"tickers": old}), 1)
        self.assertEqual(new["WPC"]["items"][0]["ai"]["imp"], "medium")

    def test_preopen_gainers_follow_the_card_limits_and_todays_file_only(self):
        st = [{"ticker": "UP", "price": 5.6, "prevClose": 5}, {"ticker": "TOP", "price": 9, "prevClose": 5},
              {"ticker": "FLAT", "price": 5.2, "prevClose": 5}, {"ticker": "BIG", "price": 60, "prevClose": 50},
              {"ticker": "NOPC", "price": 5, "prevClose": None}]
        b = {"generated_at": "2026-12-22T14:00:00Z", "stocks": st}
        self.assertEqual([p["t"] for p in news_feed.preopen_gainers(b, "2026-12-22")], ["TOP", "UP"])
        self.assertEqual(news_feed.preopen_gainers(b, "2026-12-23"), [])
        self.assertEqual(news_feed.preopen_gainers({}, "2026-12-22"), [])

    def test_live_gainers_match_the_workers_choice(self):
        def q(t, px, chg, op=None, pc=None, **kw):
            return dict({"symbol": t, "regularMarketPrice": px, "regularMarketChangePercent": chg, "regularMarketOpen": op,
                         "regularMarketPreviousClose": pc, "quoteType": "EQUITY", "shortName": t + " Inc"}, **kw)
        lists = [[q("UAMY", 2.57, 17.9), q("BIG", 60, 30), q("SLOW", 5, 4, 5.1, 5), q("GAPUP", 5, 2, 5.6, 5)],
                 [q("UAMY", 2.57, 17.9), q("FUND", 5, 20, quoteType="ETF"), q("X.WS1", 5, 20)]]
        self.assertEqual(news_feed.live_gainers(lists), [{"t": "UAMY", "name": "UAMY Inc"}, {"t": "GAPUP", "name": "GAPUP Inc"}])

    def test_most_active_rule_matches_the_page(self):
        with open(os.path.join(ROOT, "bh-ma.js"), encoding="utf-8") as f:
            js = f.read()
        for k, name in (("minPrice", "minPrice"), ("minDollar", "minDollar20"), ("minRel", "minRel"), ("minAbsChg", "minAbsChg")):
            self.assertEqual(float(re.search(name + r": ([\d.e]+)", js).group(1)), news_feed.ACTIVE[k], k)
        def s(t, px, chg, rel, dollar, vol=0):
            return {"ticker": t, "name": t, "price": px, "changePct": chg, "relVolume": rel, "dollar20": dollar, "volume": vol}
        rows = [s("NEAR", 10, -2.5, 1.2, 9e8), s("WULF", 9.79, -7.73, 1.12, 452e6, 52880767), s("TODAY", 10, 5, 3, 1e6, 6e7),
                s("QUIET", 50, 0.4, 1.5, 9e9), s("THIN", 10, 9, 5, 1e6, 1000), s("PENNY", 1.5, 9, 5, 9e9), s("NONE", 10, None, None, None, None)]
        self.assertEqual([p["t"] for p in news_feed.actives(rows)], ["TODAY", "WULF", "NEAR"])
        early = [s("EARLY", 10, 4, 0.1, 9e8), s("IN", 10, 4, 1.1, 2e8)]      # أول الجلسة: الحجم النسبي لسه صغير
        self.assertEqual([p["t"] for p in news_feed.actives(early)], ["IN", "EARLY"])

    def test_most_active_news_puts_the_company_first_without_repeats(self):
        def x(at, h):
            return {"at": f"2026-12-30T{at}:00+00:00", "headline": h, "source": "", "link": ""}
        got = news_feed.pick_active({"t": "WULF", "name": "TeraWulf Inc."}, [
            x("09:59", "Terawulf Insider Sold Shares Worth $5,004,250"), x("23:00", "Applied Digital Is Down 59%"),
            x("17:10", "TeraWulf Shares Drop After CEO Stock Sale"), x("17:05", "TeraWulf shares drop after CEO stock sale")])
        self.assertEqual([i["at"][11:16] for i in got], ["17:10", "09:59", "23:00"])
        self.assertFalse(news_feed.names_it("Our S pick is up", "S", "SentinelOne, Inc."))

    def test_an_older_event_is_not_pushed_out_by_newer_opinion_pieces(self):
        def x(hour, h):
            return {"at": f"2026-12-30T{hour:02d}:00:00+00:00", "headline": h, "source": "", "link": ""}
        noise = ["IonQ vs. Rigetti: which wins", "Prediction: IonQ could be worth a lot", "Is IonQ worth investing in", "IonQ narrative and valuation shift",
                 "Should you own IonQ now", "Quantum shares slide on Tuesday"]
        got = news_feed.pick_active({"t": "IONQ", "name": "IonQ, Inc."}, [x(1, "IonQ to Join S&P MidCap 400 Index")] + [x(9 + i, h) for i, h in enumerate(noise)])
        self.assertEqual((got[0]["headline"], len(got)), ("IonQ to Join S&P MidCap 400 Index", 5))

    def test_sec_filings_reach_the_card_without_any_news_site(self):
        def form4(*rows):
            t = "".join(f"<nonDerivativeTransaction><transactionCoding><transactionCode>{c}</transactionCode></transactionCoding><transactionAmounts><transactionShares><value>{n}</value>"
                        f"</transactionShares><transactionPricePerShare><value>{p}</value></transactionPricePerShare></transactionAmounts></nonDerivativeTransaction>" for c, n, p in rows)
            return ("<ownershipDocument><issuer><issuerCik>0001083301</issuerCik></issuer><reportingOwner><reportingOwnerRelationship><isDirector>1</isDirector>"
                    f"<officerTitle>CEO</officerTitle></reportingOwnerRelationship></reportingOwner><nonDerivativeTable>{t}</nonDerivativeTable></ownershipDocument>")
        self.assertEqual(news_feed.insider_trade(form4(("S", 1000, 10.5), ("S", 500, 10)), 1083301), {"side": "sell", "usd": 15500, "who": "CEO"})
        self.assertIsNone(news_feed.insider_trade(form4(("A", 1000, 0), ("F", 500, 10)), 1083301))     # منحة وضرايب
        self.assertIsNone(news_feed.insider_trade(form4(("S", 1000, 10)), 99))
        day = dt.datetime.now(news_feed.ET).date()
        ago = lambda n: (day - dt.timedelta(days=n)).isoformat()
        cols = {"form": ["4", "144", "8-K", "8-K", "SCHEDULE 13G", "8-K"], "filingDate": [ago(0), ago(0), ago(1), ago(1), ago(2), ago(20)],
                "items": ["", "", "7.01,9.01", "1.01,9.01", "", "2.02"]}
        cols.update({k: ["x"] * 6 for k in ("acceptanceDateTime",)}, accessionNumber=["0-1-2"] * 6, primaryDocument=["xslF345X06/f.xml"] * 6)
        asked = []

        def get(url):
            asked.append(url)
            if "company_tickers" in url:
                return '{"0": {"ticker": "WULF", "cik_str": 1083301}}'
            return news_feed.json.dumps({"filings": {"recent": cols}}) if "submissions" in url else form4(("S", 1000, 10))
        tickers = {"WULF": {"items": []}, "LOST": {"items": []}}
        news_feed.add_sec(tickers, ["WULF", "LOST"], get)
        self.assertEqual([(r["form"], r.get("usd"), r.get("items")) for r in tickers["WULF"]["sec"]], [("4", 10000, None), ("144", None, None), ("8-K", None, ["1.01"])])
        self.assertTrue(tickers["LOST"]["secFailed"])
        self.assertTrue(asked[-1].endswith("/1083301/012/f.xml"))

        def down(url):
            raise OSError("403")
        news_feed.add_sec(tickers := {"WULF": {"items": []}}, ["WULF"], down)
        self.assertEqual(tickers["WULF"], {"items": [], "secFailed": True})

    def test_an_empty_yahoo_answer_is_asked_again_and_never_read_as_no_news(self):
        row = {"title": "Rubrik wins", "providerPublishTime": dt.datetime.now().timestamp() - 60, "relatedTickers": ["RBRK"]}
        p = {"t": "RBRK", "name": "Rubrik, Inc."}
        with mock.patch.object(news_feed.time, "sleep"), mock.patch.object(news_feed, "get_json", side_effect=[{"news": []}, {"news": [row]}]):
            self.assertEqual(news_feed.one_gainer(p, 20)["count"], 1)
        with mock.patch.object(news_feed.time, "sleep"), mock.patch.object(news_feed, "get_json", return_value={"news": []}):
            self.assertTrue(news_feed.one_gainer(p, 20)["failed"])
            self.assertNotIn("failed", news_feed.one_gainer(p))

    def test_most_active_with_one_dead_source_keeps_the_other_and_says_so(self):
        at = dt.datetime.now(dt.timezone.utc).isoformat()
        good = {"items": [{"at": at, "headline": "TeraWulf CEO sells"}], "count": 1, "newest": at, "note": None}
        dead = {"items": [], "count": 0, "newest": None, "note": "yahoo failed: 429", "failed": True}
        with mock.patch.object(news_feed, "one", return_value=good), mock.patch.object(news_feed, "one_gainer", return_value=dead):
            rec = news_feed.one_active({"t": "WULF", "name": "TeraWulf Inc."}, 0)
        self.assertEqual((rec["count"], rec["failed"]), (1, True))
        tickers = {"WULF": rec}
        news_feed.recover(tickers, {"tickers": {"WULF": {"items": [{"at": at, "headline": "Older"}]}}}, lambda t: rec, wait=0)
        self.assertEqual([i["headline"] for i in tickers["WULF"]["items"]], ["TeraWulf CEO sells"])

    def test_a_stock_without_new_company_news_gets_its_last_important_older_news(self):
        def rec(t, name, rows):
            now = dt.datetime.now().timestamp()
            rows = [{"title": h, "providerPublishTime": now - d * 86400, "relatedTickers": [t], "link": f"https://x/{i}"} for i, (d, h) in enumerate(rows)]
            none = {"items": [], "count": 0, "newest": None, "note": "no news in the last 7 days"}
            with mock.patch.object(news_feed.time, "sleep"), mock.patch.object(news_feed, "one", return_value=none), mock.patch.object(news_feed, "get_json", return_value={"news": rows}):
                return news_feed.one_active({"t": t, "name": name}, 0)
        old = [(14, "Olin, Huntsman Expect to Complete Merger by Jan. 4"), (20, "Olin (OLN) Stock Could Be Trading At A Discount To Sales"), (45, "Olin Reports Results")]
        olin = rec("OLN", "Olin Corporation", old)
        self.assertEqual((olin["count"], olin["older"]["headline"]), (0, old[0][1]))
        self.assertNotIn("older", rec("OLN", "Olin Corporation", old[1:]))                         # رأي، وخبر أقدم من 30 يوم
        self.assertNotIn("older", rec("OLN", "Olin Corporation", [(1, "Olin names new CFO")] + old))   # عليه خبر جديد
        other = rec("OLN", "Olin Corporation", [(1, "BC-Most Active Stocks")] + old)               # الجديد مش عن الشركة
        self.assertEqual((other["count"], other["older"]["headline"]), (1, old[0][1]))

    def test_gainer_news_uses_the_cards_filter(self):
        now = 1_800_000_000
        rows = [{"title": "Mine", "providerPublishTime": now - 60, "relatedTickers": ["UAMY", "MP"]},
                {"title": "Theirs", "providerPublishTime": now - 60, "relatedTickers": ["MP"]},
                {"title": "Old", "providerPublishTime": now - 5 * 86400, "relatedTickers": ["UAMY"]}]
        self.assertEqual([x["headline"] for x in news_feed.yahoo_items("UAMY", rows, now)], ["Mine"])
        self.assertEqual([x["headline"] for x in news_feed.yahoo_items("UAMY", rows, now, 7)], ["Mine", "Old"])

    def test_news_about_another_company_is_labelled(self):
        self.assertIsNone(nr.problem(rating(about="other")))
        self.assertIsNotNone(nr.problem(rating(about="maybe")))
        self.assertEqual(nr.public(rating())["about"], "company")


class SourceFailure(unittest.TestCase):
    def rec(self, *heads, **kw):
        at = dt.datetime.now(dt.timezone.utc).isoformat()
        return dict({"items": [{"at": at, "headline": h} for h in heads], "count": len(heads), "newest": at if heads else None, "note": None}, **kw)

    def test_failed_request_is_retried_then_keeps_the_last_news_and_says_so(self):
        old = {"tickers": {"ZBH": self.rec("Before"), "ICE": self.rec("Before")}}
        old["tickers"]["ZBH"]["items"].append({"at": "2026-01-01T00:00:00+00:00", "headline": "Too old"})
        t = {"OK": self.rec("Fine", name="Ok Inc"), **{k: self.rec(failed=True, note="timeout", name=k) for k in ("ZBH", "ICE", "MPLX")}}
        bad, still = news_feed.recover(t, old, lambda k: self.rec("New") if k == "ICE" else self.rec(failed=True, note="429"), wait=0)
        self.assertEqual((bad, still), (["ZBH", "ICE", "MPLX"], ["ZBH", "MPLX"]))
        self.assertEqual([x["headline"] for x in t["ZBH"]["items"]], ["Before"])
        self.assertEqual([x["headline"] for x in t["ICE"]["items"]], ["New"])
        self.assertNotIn("failed", t["ICE"])
        self.assertTrue(t["MPLX"]["failed"])
        self.assertEqual((t["MPLX"]["items"], t["MPLX"]["name"], t["OK"]["items"][0]["headline"]), ([], "MPLX", "Fine"))

    def test_no_retry_when_the_whole_source_is_down(self):
        t = {k: self.rec(failed=True, note="timeout", name=k) for k in ("A", "B", "C")}
        bad, still = news_feed.recover(t, {"tickers": {"A": self.rec("Before")}}, lambda k: self.fail("retried"), wait=0, most=2)
        self.assertEqual((bad, still), (["A", "B", "C"], ["A", "B", "C"]))
        self.assertEqual((t["A"]["items"][0]["headline"], t["A"]["name"]), ("Before", "A"))


if __name__ == "__main__":
    unittest.main()
