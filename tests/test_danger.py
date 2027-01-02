"""تحذير «خطر عالي» (danger.py): نفس قواعد الاختبار بالظبط، والملف القديم بيفضل لو المصدر ناقص."""
import datetime as dt
import json
import os
import unittest
from unittest import mock

import danger as G

DAY = dt.date(2026, 12, 31)


def bars(n=300, v=5e6, c=10.0):
    return [[c, c, c, c * (1.01 if i % 2 else 1), v] for i in range(n)]


class Measure(unittest.TestCase):
    def test_short_thin_or_broken_history_is_left_out(self):
        self.assertIsNotNone(G.measure(bars()))
        self.assertIsNone(G.measure(bars(250)))
        self.assertIsNone(G.measure(bars(v=5e5)))
        b = bars()
        b[200][3] = 60.0          # قفزة 5 أضعاف = تقسيم ما اتعدّلش
        self.assertIsNone(G.measure(b))

    def test_last_month_is_not_in_the_year(self):
        b = bars(c=10)
        for x in b[-21:]:
            x[3] = 20.0
        self.assertLess(abs(G.measure(b)["mom"]), .02)


class Points(unittest.TestCase):
    def setUp(self):
        self.st = {f"S{i}": {"vol": i / 100, "mom": i / 100} for i in range(1, 11)}
        self.st["S10"]["mom"] = -.5                                        # الأعنف والأضعف
        self.ciks = {"S10": 10, "S9": 9, "S5": 5}
        self.ni = {10: {"2025-12-31": -2e6, "2024-12-31": 5e6}, 9: {"2025-12-31": 1e6}}
        self.sh = {10: {"2026-09-30": 130, "2025-09-30": 100}, 9: {"2026-09-30": 300, "2025-09-30": 100}}

    def go(self, day=DAY):
        return G.points(self.st, self.ciks, self.ni, self.sh, day)

    def test_four_signs_with_their_numbers(self):
        self.assertEqual(self.go()["S10"], {"f": ["loss", "wild", "shares", "weak"], "net": -2.0, "day": 10.0, "more": 30, "year": -50})

    def test_split_and_profit_and_missing_data_give_no_point(self):
        p = self.go()
        self.assertEqual(p["S9"]["f"], ["wild"])                           # الأسهم زادت 3 أضعاف = تقسيم
        self.assertEqual(p["S5"]["f"], [])                                 # مفيش ملف مالي

    def test_reports_wait_for_their_lag_and_expire(self):
        self.assertEqual(G.latest(self.ni, 10, dt.date(2026, 4, 9), 100, 400)[0], 5e6)
        self.assertEqual(G.latest(self.ni, 10, dt.date(2026, 4, 10), 100, 400)[0], -2e6)
        self.assertIsNone(G.latest(self.ni, 9, dt.date(2027, 6, 1), 100, 400)[0])


class File(unittest.TestCase):
    def test_missing_source_keeps_the_old_file(self):
        with mock.patch.dict(os.environ, {"SEC_UA": "test"}), mock.patch.object(G, "universe", return_value=["A"]), \
             mock.patch.object(G, "bars_all", return_value={"A": bars()}), mock.patch("builtins.open") as o:
            with self.assertRaises(SystemExit):
                G.main()
            o.assert_not_called()

    def test_published_file_holds_only_flagged_stocks(self):
        with open(G.FILE, encoding="utf-8") as f:
            d = json.load(f)
        self.assertEqual(d["test"], G.TEST)
        self.assertTrue(d["us"] and all(len(e["f"]) >= G.POINTS for e in d["us"].values()))


if __name__ == "__main__":
    unittest.main()
