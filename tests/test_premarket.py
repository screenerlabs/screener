"""مود Pre Market (premarket.py): السيولة من النهارده بس، ومصدر ما ردش عمره ما يبقى B، والصفحة بتختار نفس الأسهم."""
import datetime as dt
import json
import os
import subprocess
import unittest
from unittest import mock

import premarket as P
import premarket_plan as PP

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NOW = dt.datetime(2026, 12, 31, 13, 30, tzinfo=dt.timezone.utc)      # 08:30 نيويورك
OPEN4 = int(dt.datetime(2026, 12, 31, 9, 0, tzinfo=dt.timezone.utc).timestamp())
START = P.since("2026-12-31")


def row(t, px=10.0, vol=1_000_000, avg=5e7, **k):
    return {"name": t, "description": t + " Widgets Inc", "type": "stock", "typespecs": ["common"], "close": px, "premarket_close": px, "premarket_change": 5.123,
            "premarket_volume": vol, "premarket_high": px, "premarket_low": px, "average_volume_10d_calc": avg, "premarket_time": OPEN4, **k}


def item(h, at="2026-12-31T11:00:00+00:00", source="Reuters"):
    return {"headline": h, "at": at, "source": source, "link": "https://x.example/1"}


def g(rec, name="Veea Inc."):
    return P.grade({"t": "VEEA", "name": name}, rec, START)["grade"]


class Select(unittest.TestCase):
    ROWS = [row("BIG", 100, 5_000_000), row("OLD", premarket_time=OPEN4 - 86400), row("THIN", vol=100_000), row("PENNY", 0.9, 9_000_000),
            row("PREF", typespecs=["preferred"]), row("ADR", type="dr", typespecs=[""]), row("NOAVG", avg=None), row("NOCHG", premarket_change=None)] \
        + [row("M%02d" % i, 50, 1_000_000 + i) for i in range(25)] + [row("HOT", 3, 900_000, 100_000)]

    def test_only_todays_liquid_common_stocks(self):
        got = [x["t"] for x in P.select(self.ROWS, "2026-12-31")]
        self.assertEqual(got[0], "BIG")
        self.assertFalse({"OLD", "THIN", "PENNY", "PREF", "NOCHG"} & set(got))
        self.assertEqual(len(got), 21)

    def test_unusual_volume_gets_in_next_to_the_giants(self):
        self.assertEqual(P.select(self.ROWS, "2026-12-31")[-1]["t"], "HOT")

    def test_page_picks_the_same_stocks(self):
        js = "const B=require('./bh-pre.js');console.log(JSON.stringify(B.select(%s,'2026-12-31',%s)))" % (json.dumps(self.ROWS), json.dumps(P.RULES))
        got = json.loads(subprocess.run(["node", "-e", js], cwd=ROOT, capture_output=True, text=True, check=True).stdout)
        self.assertEqual(got, P.select(self.ROWS, "2026-12-31"))


class Pool(unittest.TestCase):
    ROWS = [row("G%02d" % i, 200, 1_000_000 + i) for i in range(30)] + [row("C%02d" % i, 3, 1_000_000 + i) for i in range(30)]

    def test_price_limits_fill_the_list_from_inside(self):
        js = ("const B=require('./bh-pre.js'),R=%s,p=B.pool(%s,'2026-12-31',R),f={min:1,max:Infinity,dollar:0,rel:0,news:'',chg:''};"
              "console.log(JSON.stringify([p,B.list(p,f,R),B.list(p,{...f,max:5},R)]))" % (json.dumps(P.RULES), json.dumps(self.ROWS)))
        every, all_, cheap = json.loads(subprocess.run(["node", "-e", js], cwd=ROOT, capture_output=True, text=True, check=True).stdout)
        self.assertEqual(every, P.pool(self.ROWS, "2026-12-31"))
        self.assertEqual({x["t"][0] for x in all_}, {"G"})
        self.assertEqual([x["t"] for x in cheap], ["C%02d" % i for i in range(29, 9, -1)])

    def test_file_has_the_rest_and_unchecked_news_is_never_b(self):
        seen = []
        d = P.build(self.ROWS, NOW, lambda ps, start: seen.extend(p["t"] for p in ps) or {p["t"]: {"items": []} for p in ps})
        self.assertEqual({x["t"][0] for x in d["stocks"]}, {"C"})                 # الافتراضي 2–20$
        self.assertEqual((len(d["stocks"]), len(d["more"])), (20, 40))
        self.assertEqual(len(seen), len(set(seen)))
        self.assertEqual(len(seen), 40)                                            # 20 في الافتراضي + أعلى 20 من غير حدود سعر
        for x in d["more"]:
            self.assertEqual((x["grade"], x.get("unread", False)), ("B", False) if x["t"] in seen else (None, True))


class Grade(unittest.TestCase):
    def test_company_news_is_a(self):
        self.assertEqual(g({"items": [item("Veea completes NovaGen acquisition")]}), "A")

    def test_news_from_before_the_last_open_counts(self):
        self.assertEqual(g({"items": [item("Veea wins court ruling", "2026-12-30T12:30:00+00:00")]}), "A")

    def test_no_news_is_b(self):
        self.assertEqual(g({"items": []}), "B")
        self.assertEqual(g({"items": [item("Veea completes acquisition", "2026-12-28T12:00:00+00:00")]}), "B")       # قديم
        self.assertEqual(g({"items": [item("Dow futures slip before the open")]}), "B")                               # مش عن الشركة
        self.assertEqual(g({"items": [item("Is Veea a better buy than Cisco?")]}), "B")                              # رأي
        self.assertEqual(g({"items": [item("Veea keeps growing", source="Motley Fool")]}), "B")

    def test_a_source_that_did_not_answer_is_never_b(self):
        self.assertIsNone(g({"items": [], "failed": True}))
        self.assertIsNone(g({"items": [], "secFailed": True}))
        self.assertEqual(g({"items": [item("Veea completes acquisition")], "failed": True}), "A")

    def test_a_headline_naming_two_stocks_counts_for_both(self):
        ps = [{"t": "FCX", "name": "Freeport"}, {"t": "HBM", "name": "Hudbay Minerals"}, {"t": "GOOGL", "name": "Alphabet Inc."}, {"t": "GOOG", "name": "Alphabet Inc."}, {"t": "MSTR", "name": "Strategy Inc"}]
        recs = {p["t"]: {"items": []} for p in ps}
        recs["FCX"]["items"], recs["GOOGL"]["items"] = [item("Copper tariff lifts FCX, HBM")], [item("Alphabet unveils a new cloud strategy")]
        P.share(ps, recs, START)
        self.assertEqual([len(recs[p["t"]]["items"]) for p in ps], [1, 1, 1, 1, 0])

    def test_filings(self):
        f = lambda form, **k: {"items": [], "sec": [{"form": form, "filed": "2026-12-31", "at": "2026-12-31T11:00:00.000Z", "url": "", **k}]}
        self.assertEqual(g(f("424B5")), "A")
        self.assertEqual(g(f("8-K", items=["2.02"])), "A")
        self.assertEqual(g(f("4", side="sell", usd=5e6)), "A")
        self.assertEqual(g(f("4", side="sell", usd=2e5)), "B")
        self.assertEqual(g(f("144")), "B")
        self.assertEqual(g(f("8-K", items=["2.02"], at="2026-12-28T11:00:00.000Z")), "B")


class Merge(unittest.TestCase):
    def test_new_stock_or_old_file_has_no_grade(self):
        f = {"dataSession": {"date": "2026-12-31"}, "stocks": [{"t": "X", "grade": "B", "items": []}, {"t": "Y", "grade": "A", "items": []}]}
        fresh = [{"t": t, "dollar": d} for t, d in (("X", 9), ("Y", 1), ("Z", 5))]
        js = "const B=require('./bh-pre.js');console.log(JSON.stringify(['2026-12-31','2027-01-04'].map(d=>B.merge(%s,%s,d).map(x=>[x.t,x.grade,!!x.unread]))))" % (json.dumps(f), json.dumps(fresh))
        got = json.loads(subprocess.run(["node", "-e", js], cwd=ROOT, capture_output=True, text=True, check=True).stdout)
        self.assertEqual(got[0], [["Y", "A", False], ["Z", None, True], ["X", "B", False]])
        self.assertTrue(all(x[1] is None and x[2] for x in got[1]))


class Filter(unittest.TestCase):
    def test_pass(self):
        rows = [{"t": "A1", "price": 5, "dollar": 9e6, "rel": .3, "chg": 12, "grade": "A"}, {"t": "B1", "price": 50, "dollar": 3e6, "rel": .05, "chg": -5, "grade": "B"},
                {"t": "Q1", "price": 9, "dollar": 4e6, "rel": None, "chg": 0, "grade": None}]
        cases = [({}, "A1 B1 Q1"), ({"news": "A"}, "A1"), ({"news": "B"}, "B1"), ({"news": "?"}, "Q1"), ({"chg": "up"}, "A1"), ({"chg": "down"}, "B1"), ({"chg": "up5"}, "A1"),
                 ({"chg": "down5"}, "B1"), ({"chg": "abs10"}, "A1"), ({"rel": .05}, "A1 B1"), ({"rel": .2}, "A1"), ({"min": 9}, "B1 Q1"), ({"max": 9}, "A1 Q1"), ({"dollar": 4e6}, "A1 Q1"),
                 ({"news": "A", "chg": "down"}, "")]
        js = "const B=require('./bh-pre.js'),r=%s;console.log(JSON.stringify(%s.map(f=>r.filter(s=>B.pass(s,Object.assign({min:1,max:Infinity,dollar:0,rel:0,news:'',chg:''},f))).map(s=>s.t).join(' '))))" % (json.dumps(rows), json.dumps([c[0] for c in cases]))
        got = json.loads(subprocess.run(["node", "-e", js], cwd=ROOT, capture_output=True, text=True, check=True).stdout)
        self.assertEqual(got, [c[1] for c in cases])


class Plan(unittest.TestCase):
    """خطة قبل الفتح في bh-pre.js: شراء عند الدعم، ستوب تحته، هدف ضعف المخاطرة، ومفيش خطة من غير أخبار مؤكدة."""
    BASE = {"t": "AA", "price": 11, "high": 12, "chg": 10, "grade": "A", "sup": {"top": 10, "bot": 9.8, "tf": ["5m", "D"]}}

    def run_js(self, *cases):
        js = "const B=require('./bh-pre.js'),D=require('./bh-day.js');console.log(JSON.stringify(%s.map(c=>B.plan(c[0],c[1],c[2],D))))" % json.dumps(cases)
        return json.loads(subprocess.run(["node", "-e", js], cwd=ROOT, capture_output=True, text=True, check=True).stdout)

    def test_numbers(self):
        p = self.run_js([self.BASE, 500, False])[0]["plan"]
        self.assertEqual((p["entry"], p["stop"], p["target"], p["shares"], p["away"]), (10, 9.75, 10.5, 50, 9.1))
        self.assertLessEqual(p["shares"] * (p["entry"] - p["stop"]), 25)
        self.assertLessEqual(p["value"], 500)

    def test_when_there_is_no_plan(self):
        b, sup = self.BASE, self.BASE["sup"]
        got = self.run_js([b, 239, False], [b, 240, False], [b, 420, False], [b, 550, False], [{**b, "sup": None}, 551, False], [b, 500, True],
                          [{**b, "grade": None}, 500, False], [{**b, "chg": 4.9}, 500, False], [{**b, "price": 1.9}, 500, False], [{**b, "price": 21}, 500, False],
                          [{**b, "sup": None}, 500, False], [{**b, "price": 9.7}, 500, False], [{**b, "sup": {**sup, "bot": 8.9}}, 500, False])
        self.assertEqual([x.get("why", "plan") for x in got], ["closed", "plan", "plan", "plan", "late", "news", "unsure", "chg", "price", "price", "nosup", "broken", "wide"])

    def test_plans_before_seven_are_marked_early(self):
        self.assertEqual([x["early"] for x in self.run_js([self.BASE, 419, False], [self.BASE, 420, False])], [True, False])

    def test_after_the_entry_time_the_numbers_stay_for_an_open_trade(self):
        late, at = self.run_js([{**self.BASE, "price": 9}, 700, True], [{**self.BASE, "price": 9.9}, 500, False])
        self.assertEqual((late["late"], late["plan"]["stop"]), (True, 9.75))
        self.assertTrue(at["at"])


class Starts(unittest.TestCase):
    """حركات لسه بادئة: كل خطوة = (دقيقة، صفوف)."""
    def run_js(self, *steps):
        js = ("const B=require('./bh-pre.js');let S=null;for(const [m,r,d] of %s)S=B.starts(S,r,d||'2026-12-31',m*60e3);const at=S.snaps[S.snaps.length-1].at;"
              "console.log(JSON.stringify({ready:S.ready,list:B.startList(S,at,{min:2,max:20})}))" % json.dumps(steps))
        return json.loads(subprocess.run(["node", "-e", js], cwd=ROOT, capture_output=True, text=True, check=True).stdout)

    def mv(self, px, vol=100_000, chg=None, t="MOV"):
        return row(t, px, vol, close=10.0, premarket_change=(px / 10 - 1) * 100 if chg is None else chg)

    def test_a_jump_is_caught_below_the_list_liquidity(self):
        got = self.run_js([100, [self.mv(10.1, 20_000)]], [106, [self.mv(10.8, 60_000)]])
        x = got["list"][0]
        self.assertEqual((x["from"], x["price"], x["mins"], x["st"]), (10.1, 10.8, 6, "on"))
        self.assertLess(60_000 * 10.8, P.RULES["minDollar"])

    def test_first_reading_says_nothing(self):
        got = self.run_js([100, [self.mv(15)]])
        self.assertEqual((got["ready"], got["list"]), (False, []))

    def test_not_a_start(self):
        for a, b in ((self.mv(13), self.mv(13.2, 200_000)),          # طالع من بدري ومش بيتحرك دلوقتي
                     (self.mv(10.1, 20_000), self.mv(11, 21_000)),   # نط من غير تداول
                     (self.mv(8), self.mv(9, 200_000))):             # لسه تحت إقفال أمس
            self.assertEqual(self.run_js([100, [a]], [106, [b]])["list"], [])

    def test_new_name_is_measured_from_the_last_close(self):
        got = self.run_js([100, [self.mv(5, t="ELSE")]], [106, [self.mv(11, 50_000)]])
        self.assertEqual([(x["t"], x["from"]) for x in got["list"]], [("MOV", 10.0)])

    def test_late_faded_and_expired(self):
        first = [100, [self.mv(10, 20_000)]], [106, [self.mv(11, 60_000)]]
        for px, st in ((12.5, "late"), (11.2, "on"), (10.5, "faded")):
            self.assertEqual(self.run_js(*first, [110, [self.mv(px, 90_000)]])["list"][0]["st"], st)
        self.assertEqual(self.run_js(*first, [170, [self.mv(11, 90_000)]])["list"], [])

    def test_a_gap_in_watching_or_another_day_starts_over(self):
        self.assertFalse(self.run_js([100, [self.mv(10)]], [160, [self.mv(12, 300_000)]])["ready"])
        got = self.run_js([100, [self.mv(10)]], [106, [self.mv(12, 300_000)], "2027-01-04"])
        self.assertEqual((got["ready"], got["list"]), (False, []))


class Support(unittest.TestCase):
    """premarket_plan.py: أقوى دعم من الشموع اللي قفلت بس."""
    DAY = dt.date(2026, 12, 31)

    def bars(self, d, start, lows):
        t0 = dt.datetime.combine(d, dt.time(0), P.ET) + dt.timedelta(minutes=start)
        return [(t0 + dt.timedelta(minutes=5 * i), x + 0.1, x + 0.2, x, x + 0.1) for i, x in enumerate(lows)]

    def setUp(self):
        dip = [14, 13, 12, 11, 10, 11, 12, 13, 14, 14.1] * 7 + [14.1] * 8       # قاع عند 10 كل شوية في الجلسات اللي فاتت
        self.hist = [b for d in (28, 29, 30) for b in self.bars(dt.date(2026, 12, d), 570, dip)]
        self.pre = self.bars(self.DAY, 240, [11 + 0.01 * i for i in range(50)])
        self.now = dt.datetime.combine(self.DAY, dt.time(7, 30), P.ET)

    def test_finds_the_shared_level_under_the_price(self):
        z = PP.level(self.hist + self.pre, [], self.now)
        self.assertEqual(z["bot"], 10)
        self.assertGreaterEqual(len(z["tf"]), 2)
        self.assertLess(z["top"], 12)

    def test_bars_that_have_not_closed_are_not_used(self):
        late = self.bars(self.DAY, 450, [1.0])          # شمعة 7:30 لسه مفتوحة
        self.assertEqual(PP.level(self.hist + self.pre + late, [], self.now), PP.level(self.hist + self.pre, [], self.now))
        self.assertIsNone(PP.level(self.hist + self.pre[:19], [], self.now))
        early = self.now.replace(hour=6, minute=0)      # قبل 7:00 تكفي 5 شموع
        self.assertTrue(PP.level(self.hist + self.pre[:5], [], early))
        self.assertIsNone(PP.level(self.hist + self.pre[:4], [], early))

    def test_kept_when_the_source_fails_and_after_the_entry_time(self):
        sup, old = {"top": 10}, {"dataSession": {"date": "2026-12-31"}, "stocks": [{"t": "AA", "sup": {"top": 10}}], "more": []}
        new = lambda: [{"t": "AA", "price": 11.5, "chg": 9}]
        down = lambda ts: (_ for _ in ()).throw(OSError("down"))
        for now, get in ((self.now, down), (self.now + dt.timedelta(hours=3), None)):
            s = new()
            PP.add(s, old, now, get)
            self.assertEqual(s[0]["sup"], sup)
        s = new()
        PP.add(s, {**old, "dataSession": {"date": "2026-12-30"}}, self.now, down)
        self.assertNotIn("sup", s[0])
        s = new()
        PP.add(s, old, self.now, lambda ts: {"AA": (self.hist + self.pre, [])})
        self.assertEqual(s[0]["sup"]["bot"], 10)


class File(unittest.TestCase):
    def news(self, ps, start):
        return {p["t"]: {"items": [item(p["name"] + " wins contract")] if p["t"] == "BB" else []} for p in ps}

    def test_build(self):
        d = P.build([row("AA", vol=9_000_000), row("BB")], NOW, self.news)
        self.assertEqual([(x["t"], x["grade"]) for x in d["stocks"]], [("BB", "A"), ("AA", "B")])
        self.assertEqual((d["dataSession"]["date"], d["final"]), ("2026-12-31", False))
        self.assertTrue(P.build([row("AA")], NOW + dt.timedelta(minutes=90), self.news)["final"])
        self.assertIsNone(P.build([row("AA", premarket_time=OPEN4 - 86400)], NOW, self.news))

    def test_when_it_runs(self):
        h = lambda x: NOW + dt.timedelta(hours=x)
        final = {"final": True, "dataSession": {"date": "2026-12-31"}}
        self.assertTrue(P.due({}, NOW))
        self.assertTrue(P.due({**final, "dataSession": {"date": "2026-12-30"}}, NOW))
        self.assertFalse(P.due(final, h(2)))
        self.assertFalse(P.due({}, h(-5)))              # 03:30
        self.assertFalse(P.due({}, h(8)))               # بعد القفل
        self.assertFalse(P.due({}, h(24)))              # 1 يناير إجازة

    def test_yahoo_down_and_instnews_empty_is_failed(self):
        p = {"t": "VEEA", "name": "Veea Inc."}
        with mock.patch.object(P.N, "one_gainer", return_value={"items": [], "failed": True}), mock.patch.object(P.N, "one", return_value={"items": []}), mock.patch.object(P.N, "add_sec"):
            self.assertIsNone(P.grade(p, P.news_of([p], START)["VEEA"], START)["grade"])


if __name__ == "__main__":
    unittest.main()
