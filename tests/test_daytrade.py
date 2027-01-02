"""مود Day Trade (daytrade.py): البوابات قبل النقط، والضعيف ما بيظهرش، والمستويات والخطة من شموع قفلت بس."""
import datetime as dt
import json
import os
import re
import subprocess
import tempfile
import unittest

import bh_session as S
import day_levels as L
import daytrade as D

ET, DAY = D.ET, dt.date(2026, 12, 31)
NOW = dt.datetime.combine(DAY, dt.time(11, 0), ET)
TS = NOW.timestamp()
SPY = [{"name": "SPY", "change": 0.5, "time": TS}]


def row(t, **k):
    return {"name": t, "sym": "NASDAQ:" + t, "description": t + " Widgets Inc", "type": "stock", "typespecs": ["common"], "close": 11.0, "change": 10.0, "high": 11.1, "low": 10.5, "volume": 2e6,
            "relative_volume_intraday|5": 6.0, "average_volume_30d_calc": 1e6, "time": TS, "premarket_high": None, "premarket_time": None, **k}


def news(h="%s Widgets wins contract worth $40 million", source="GlobeNewswire", **k):
    return lambda ps, start: {p["t"]: {"items": [{"headline": h % p["t"], "at": NOW.isoformat(), "source": source, "link": "https://x.example/1"}], **k} for p in ps}


def build(rows, n=None, fin=80, **k):
    return D.build(rows, k.pop("idx", SPY), k.pop("now", NOW), news=n or news(), candles=k.pop("candles", lambda ts: {}), fin=lambda t, b: fin, **k)


class Score(unittest.TestCase):
    def test_strong_stock_shows_with_its_points_and_plan(self):
        s = build([row("AAA")])["stocks"][0]
        self.assertEqual(s["pts"], ["gainers", "fin", "news", "volume", "market", "hold"])
        self.assertEqual(s["plan"], {"entry": 11.0, "stop": 10.48, "target": 12.04})
        self.assertIsNone(s["lv"])

    def test_weaker_stocks_are_never_used_to_fill_the_list(self):
        for k in ({"fin": 60}, {"idx": [{"name": "SPY", "change": -0.5, "time": TS}]}, {"idx": []}):
            out = build([row("AAA")], **k)
            self.assertEqual(([], ["AAA"]), (out["stocks"], [x["t"] for x in out["near"]]), k)
        out = build([row("AAA")], fin=60, idx=[])
        self.assertEqual(([], [], 1), (out["stocks"], out["near"], out["weak"]))

    def test_ready_list_counts_and_is_kept_after_the_close(self):
        a = build([row("AAA")], ready=["AAA"])
        self.assertEqual(a["stocks"][0]["score"], 7)
        self.assertEqual(build([row("AAA")], ready=["ZZZ"], old=a)["stocks"][0]["score"], 7)

    def test_early_strength_is_the_mark_from_get_ready(self):
        a = build([row("AAA"), row("BBB")], early=["AAA"])
        self.assertEqual({s["t"]: s["strong"] for s in a["stocks"]}, {"AAA": True, "BBB": False})
        self.assertTrue(build([row("AAA")], old=a)["stocks"][0]["strong"])

    def test_premarket_high_of_today_counts_in_holding(self):
        self.assertNotIn("hold", build([row("AAA", premarket_high=14.0, premarket_time=TS)], ready=["AAA"])["stocks"][0]["pts"])
        self.assertIn("hold", build([row("AAA", premarket_high=14.0, premarket_time=TS - 86400)])["stocks"][0]["pts"])

    def test_no_list_membership_old_price_or_thin_means_out(self):
        bad = [row("LOW", change=1.0), row("OLD", time=TS - 86400), row("THIN", volume=1e4, average_volume_30d_calc=1e4), row("PREF", typespecs=["preferred"])]
        self.assertEqual(D.pool(bad, 1, set(), DAY.isoformat()), [])
        self.assertIsNone(build([row("OLD", time=TS - 86400)]))


class Gates(unittest.TestCase):
    def test_offering_delisting_bankruptcy_and_unconfirmed_filings_block(self):
        for want, n, k in (("offering", news(sec=[{"form": "424B5", "at": NOW.isoformat()}]), {}), ("offering", news("%s Widgets announces pricing of public offering"), {}),
                           ("delist", news("%s Widgets files for Chapter 11"), {}), ("delist", None, {"delisted": ["AAA"]}), ("unsure", news(secFailed=True), {})):
            out = build([row("AAA")], n, **k)
            self.assertEqual(({want: 1}, []), (out["blocked"], out["stocks"]))

    def test_only_material_company_news_gets_the_point(self):
        yes = ["%s Widgets Reports Third Quarter 2026 Financial Results", "%s Widgets Raises Full-Year Guidance", "%s Widgets Completes Acquisition of Gadget Corp", "%s Widgets Receives FDA Approval for X1",
               "%s Widgets Announces Positive Topline Results from Phase 2 Trial"]
        no = ["%s Widgets to Report Third Quarter 2026 Financial Results", "%s Widgets Appoints New Chief Financial Officer", "%s Widgets to Present at Growth Conference", "%s Widgets wins contract",
              "%s Widgets Signs Letter of Intent for $40 Million Order", "%s Widgets to be Acquired by Gadget Corp", "Gadget Corp Completes Acquisition of %s Widgets", "%s Widgets Reports Third Quarter 2026 Results, Lowers Full-Year Guidance",
              "INVESTOR ALERT: %s Widgets Class Action Deadline", "%s Widgets Market Forecast to Grow from $2 Billion to $3 Billion"]
        for want, hs in ((1, yes), (0, no)):
            for h in hs:
                self.assertEqual(len(build([row("AAA")], news(h))["stocks"]), want, h)
        for src in ("Reuters", "MT Newswires", "Zacks", "Benzinga"):     # نفس الحدث من جريدة أو محلل
            self.assertEqual(build([row("AAA")], news(source=src))["stocks"], [], src)
        self.assertEqual(len(build([row("AAA")], news("%s Widgets Raises Full-Year Guidance - Business Wire", source="Earnings_Wires"))["stocks"]), 1)

    def test_filing_counts_by_its_subject(self):
        for items, want in ((["2.02", "9.01"], 1), (["1.01"], 1), (["1.01", "2.03"], 0), (["1.01", "3.02"], 0), (["5.02"], 0), (["8.01"], 0)):
            n = lambda ps, start, i=items: {p["t"]: {"items": [], "sec": [{"form": "8-K", "items": i, "at": NOW.isoformat()}]} for p in ps}
            self.assertEqual(len(build([row("AAA")], n)["stocks"]), want, items)

    def test_news_in_the_session_brings_a_stock_in_and_keeps_its_first_time(self):
        a = build([row("AAA")], news("%s Widgets shares jump", source="Benzinga"))
        later = lambda m: NOW + dt.timedelta(minutes=m)
        b = build([row("AAA", time=later(30).timestamp())], old=a, now=later(30))
        c = build([row("AAA", time=later(60).timestamp())], old=b, now=later(60))
        self.assertEqual(([], S.iso(later(30)), S.iso(later(30))), (a["stocks"], b["stocks"][0]["since"], c["stocks"][0]["since"]))

    def test_bad_news_gets_no_point(self):
        self.assertEqual(build([row("AAA")], news("%s Widgets faces lawsuit and misses estimates, shares plunge"))["stocks"], [])

    def test_news_is_read_again_only_when_old(self):
        a, seen = build([row("AAA")]), []
        spy = lambda ps, st: seen.append(len(ps)) or news()(ps, st)
        build([row("AAA")], spy, old=a, now=NOW + dt.timedelta(minutes=10))
        self.assertEqual(seen, [])
        build([row("AAA")], spy, old=a, now=NOW + dt.timedelta(minutes=50))
        self.assertEqual(seen, [1])


class Plan(unittest.TestCase):
    def test_stop_stays_between_2_and_8_percent(self):
        for low, stop in ((10.99, 10.78), (5.0, 10.12), (None, 10.78)):
            self.assertEqual(D.plan_of({"price": 11.0, "low": low})["stop"], stop)

    def test_move_starts_at_the_first_closed_bar_past_5_percent(self):
        b = lambda h, m, c: (dt.datetime.combine(DAY, dt.time(h, m), ET), c, c, c, c, 1)
        m = D.move_of({"prev": 10.0}, [b(8, 0, 10.2), b(8, 5, 10.6), b(9, 30, 11)])
        self.assertEqual(m, {"from": 10.0, "at": "2026-12-31T13:10:00Z", "early": True})
        self.assertFalse(D.move_of({"prev": 10.0}, [b(9, 30, 11)])["early"])
        self.assertIsNone(D.move_of({"prev": 10.0}, [b(9, 30, 10.1)]))


class Levels(unittest.TestCase):
    def bars(self):
        days = [dt.date(2026, 12, d) for d in (28, 29, 30)]
        p = lambda i: 10 + (i % 12) / 10
        return [(dt.datetime.combine(d, dt.time(9, 30), ET) + dt.timedelta(minutes=5 * i), p(i), p(i) + .05, p(i) - .05, p(i), 1) for d in days for i in range(78)], \
            [(d.isoformat(), 10.5, 11.2, 9.9, 10.5, 1) for d in days]

    def test_support_below_and_resistance_above(self):
        b, d = self.bars()
        t = [(NOW - dt.timedelta(minutes=10), 10.5, 10.52, 10.48, 10.5, 1)]
        z = L.of(b + t, d, NOW)
        self.assertTrue(z["sup"] and z["res"])
        self.assertTrue(all(x["bot"] <= x["top"] < 10.5 for x in z["sup"]) and all(10.5 < x["bot"] <= x["top"] for x in z["res"]))

    def test_open_bar_is_ignored(self):
        b, d = self.bars()
        live = [(NOW - dt.timedelta(minutes=2), 10.5, 99, 1, 50, 1)]
        self.assertEqual(L.of(b + live, d, NOW), L.of(b, d, NOW))
        self.assertIsNone(L.of([], d, NOW))


class When(unittest.TestCase):
    def test_from_10_15_until_the_final_copy(self):
        at = lambda h, m, d=DAY: dt.datetime.combine(d, dt.time(h, m), ET)
        self.assertFalse(D.due({}, at(10, 0)))
        self.assertTrue(D.due({}, at(10, 15)))
        self.assertFalse(D.due({}, at(12, 0, dt.date(2027, 1, 1))))
        end = build([row("AAA")], now=at(16, 20))
        self.assertTrue(end["final"])
        self.assertFalse(D.due(end, at(17, 0)))


class FirstPublish(unittest.TestCase):
    """قبل أول جلسة مفيش ملف: النشر لازم يعدّي بقايمة «لسه ما نزلتش»، ومن غير ما يمسح قايمة موجودة."""
    def test_closed_day_with_no_file_yet(self):
        import verify_page
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root, ".github", "actions", "prepare-site", "action.yml"), encoding="utf-8") as f:
            line = re.search(r'^ *(D=.*daytrade\.json.*)$', f.read(), re.M).group(1)
        with tempfile.TemporaryDirectory() as site:
            api = os.path.join(site, "data", "api")
            os.makedirs(api)
            with open(os.path.join(site, "index.html"), "w") as f:
                f.write('<script>fetch(dataURL("data/api/daytrade.json"))</script>')
            path = os.path.join(api, "daytrade.json")
            self.assertIn("data/api/daytrade.json", verify_page.page_path_fails(site, "us")[1])
            run = lambda: subprocess.run(["bash", "-euc", line.replace("${{ inputs.site }}", site)], check=True, cwd=root)
            run()
            self.assertEqual(verify_page.page_path_fails(site, "us")[1], [])
            old = json.load(open(path))
            self.assertEqual((old["replay"], S.session_of(old, "US"), old["near"]), (True, "2026-12-31", []))
            mon = NOW + dt.timedelta(days=4)
            self.assertTrue(D.due(old, mon))
            live = build([row("AAA", time=mon.timestamp())], news(), old=old, now=mon, idx=[{**SPY[0], "time": mon.timestamp()}])
            self.assertEqual((S.session_of(live, "US"), live.get("replay"), live["seen"], live["ready"]), ("2027-01-04", None, 1, []))
            with open(path, "w") as f:
                f.write('{"keep": 1, "dataSession": {}}')
            run()
            self.assertEqual(json.load(open(path)), {"keep": 1, "dataSession": {}})


if __name__ == "__main__":
    unittest.main()
