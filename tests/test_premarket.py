"""مود Pre Market (premarket.py): السيولة من النهارده بس، ومصدر ما ردش عمره ما يبقى B، والصفحة بتختار نفس الأسهم."""
import datetime as dt
import json
import os
import subprocess
import unittest
from unittest import mock

import premarket as P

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
