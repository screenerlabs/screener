"""ليه السهم نزل من قمته (drop_reasons.py): القمة، أيام النزول، وربط كل سبب بجلسته. من غير نت."""
import datetime as dt
import unittest

import drop_reasons as R

UTC = dt.timezone.utc


def ctx(**k):
    base = {"at": "x", "read": True, "market": [("2026-01-02", 100, 100), ("2026-01-09", 101, 101)], "median": lambda d, t: 1.0, "peers": lambda t, d: None,
            "mday": lambda d: None, "pday": lambda t, d: None, "why": {}, "offers": []}
    return dict(base, **k)


BARS = [("2026-01-02", 10, 9.5), ("2026-01-05", 20, 19), ("2026-01-06", 19, 15), ("2026-01-07", 15.2, 14.8), ("2026-01-08", 15, 12), ("2026-01-09", 12.5, 12.2)]
DAYS = [b[0] for b in BARS]


class DropReasons(unittest.TestCase):
    def test_peak_and_big_days(self):
        d = R.build("T", BARS, {}, 20, "us", ctx())
        self.assertEqual((d["peak"]["d"], d["peak"]["p"], d["pct"]), ("2026-01-05", 20, -39.0))
        self.assertEqual([x["d"] for x in d["days"]], ["2026-01-06", "2026-01-08"])      # 1.3% مش يوم نزول كبير
        self.assertEqual(d["sum"], round((15 / 19 * 12 / 14.8 - 1) * 100, 1))

    def test_a_recent_drop_shows_even_when_it_is_not_a_top_one(self):
        days = [f"2026-02-{i:02d}" for i in range(1, 20)]
        px, bars = 100.0, [(days[0], 100, 100)]
        for i, d in enumerate(days[1:], 1):
            px *= .88 if i <= 5 else .95 if i == 17 else 1.0
            bars.append((d, px, px))
        got = R.build("T", bars, {}, 100, "us", ctx(market=bars))["days"]
        self.assertEqual([(x["d"], x.get("new")) for x in got][-1], ("2026-02-18", 1))
        self.assertEqual(len(got), 6)

    def test_cash_paid_out_is_not_a_loss(self):
        self.assertEqual(R.build("T", BARS, {"2026-01-06": 2.5, "2026-01-02": 9}, 20, "us", ctx())["divs"], 2.5)

    def test_no_source_means_no_reason(self):
        self.assertEqual([x["w"] for x in R.build("T", BARS, {}, 20, "us", ctx())["days"]], [[], []])

    def test_sources_disagree_on_the_peak(self):
        d = R.build("T", BARS, {}, 26, "us", ctx())
        self.assertEqual((d["bad"], d["days"]), (26, []))

    def test_near_the_high_explains_nothing(self):
        self.assertEqual(R.build("T", BARS[:2] + [("2026-01-06", 19.8, 19.5)], {}, 20, "us", ctx())["days"], [])

    def test_filing_time_picks_the_session(self):
        f = lambda s: R.session_of(R.when(s), DAYS, "us")
        self.assertEqual(f("2026-01-06T14:00:00.000Z"), "2026-01-06")       # 9 الصبح
        self.assertEqual(f("2026-01-06T21:30:00.000Z"), "2026-01-07")       # بعد الإقفال
        self.assertEqual(f("2026-01-04T15:00:00.000Z"), "2026-01-05")       # الحد
        self.assertIsNone(f("2026-01-09T22:00:00.000Z"))                    # الجلسة الجاية لسه ما اتداولتش

    def test_story_about_the_fall_belongs_to_its_own_day(self):
        self.assertTrue(R.MOVE.search("TeraWulf Shares Drop After CEO Stock Sale"))
        self.assertEqual(R.session_of(R.when("2026-01-06T23:00:00Z"), DAYS, "us", True), "2026-01-06")

    def test_late_8k_counts_on_the_event_day(self):
        row = {"f": "8-K", "at": "2026-01-08T22:00:00.000Z", "on": "2026-01-06", "d": "2026-01-08"}
        self.assertIn("2026-01-06", R.filing_day(row, DAYS))

    def test_headline_of_the_press_release(self):
        doc = "<TYPE>8-K\n<TEXT><p>Item 8.01</p></TEXT><TYPE>EX-99.1\n<TEXT><p>Exhibit 99.1</p><p><b>Acme Announces Pricing of $50 Million Public Offering of Common Stock</b></p><p>NEW YORK, Jan 5 -- Acme (Nasdaq: ACME) today announced</p></TEXT>"
        self.assertEqual(R.headline(doc), "Acme Announces Pricing of $50 Million Public Offering of Common Stock")
        self.assertEqual(R.headline("<TYPE>EX-99.1\n<TEXT><p>Acme (Nasdaq: ACME) today announced a new office in the city of Austin</p>"), "")
        self.assertEqual(R.headline("<TYPE>8-K\n<TEXT><p>Acme Announces something in the body only</p>"), "")

    def test_prospectus_shares_or_debt(self):
        t = lambda x: R.offer_type("<TYPE>424B5\n<TEXT><p>" + x + "</p>")
        self.assertEqual(t("5,000,000 Shares of Common Stock. We are offering"), "equity")
        self.assertEqual(t("$500,000,000 5.25% Senior Notes due 2036"), "debt")
        self.assertEqual(t("Up to 9,000,000 shares of common stock offered by the selling stockholders"), "holders")

    def test_news_must_name_the_company(self):
        self.assertTrue(R.about("TeraWulf Shares Drop", "WULF", "TeraWulf Inc."))
        self.assertFalse(R.about("Bitcoin miners slide", "WULF", "TeraWulf Inc."))
        self.assertFalse(R.about("A big day for all", "A", "Agilent Technologies"))
        self.assertTrue(R.LISTS.search("12 Stocks Moving In Wednesday's Session"))
        self.assertTrue(R.RISE.search("سهم “طلعت مصطفى” يقفز أكثر من 6%"))

    def test_egyptian_bonus_shares_are_not_a_fall(self):
        got = R.unsplit([("2026-01-04", 21, 20), ("2026-01-05", 10.4, 10), ("2026-01-06", 9.9, 9.5)])
        self.assertAlmostEqual(got[0][2], 10)
        self.assertAlmostEqual(R.moves(got)["2026-01-05"], 0)

    def test_open_session_is_left_out(self):
        now = dt.datetime(2026, 1, 9, 16, 0, tzinfo=UTC)
        self.assertEqual(R.finished(BARS, "us", now)[-1][0], "2026-01-08")
        self.assertEqual(R.finished(BARS, "us", now.replace(hour=22))[-1][0], "2026-01-09")

    def test_news_is_kept_between_runs(self):
        store = {"T": [["2024-01-01", "old", "", "u0"]]}
        feed = {"tickers": {"T": {"items": [{"at": "2026-01-06T10:00:00Z", "headline": "T files", "link": "u1"}],
                                  "sec": [{"form": "4", "side": "sell", "usd": 5e6, "who": "CEO", "at": "2026-01-06T11:00:00Z", "url": "u2"}]}}}
        for _ in range(2):
            R.keep_news(store, feed, "2025-01-01")
        self.assertEqual([x[3] for x in store["T"]], ["u1", "u2"])

    def test_peers_need_five_others(self):
        bars = {k: BARS for k in "ABCDE"}
        self.assertIsNone(R.groups(bars, dict.fromkeys("ABCDE", "x"))[0]("A", "2026-01-05"))
        bars["F"] = BARS
        self.assertEqual(R.groups(bars, dict.fromkeys("ABCDEF", "x"))[0]("A", "2026-01-05")["n"], 5)


if __name__ == "__main__":
    unittest.main()
