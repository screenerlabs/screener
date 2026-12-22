#!/usr/bin/env python3
"""ترتيب اللوحة مقابل الأداء الحقيقي: أعلى 10% مقابل أقل 10%، على 5 و20 جلسة، والفرق عن SPY.

الملف اللي بيتفحص (tests/fixtures/rank_top_bottom_vs_spy.json) بيتولد من backtest_card_rules.js
على سنتين من الشموع اليومية، بنفس ترتيب الصفحة (newRank) ومن غير أي تغيير في قواعد الترتيب.
الاختبار بيمسك أي رقم مش متسق مع نفسه: الفرق لازم يساوي top - bottom، والفارق عن SPY لازم يساوي top - spy.
"""
import json
import os
import unittest

FIX = os.path.join(os.path.dirname(__file__), "fixtures", "rank_top_bottom_vs_spy.json")


def load():
    with open(FIX, encoding="utf-8") as f:
        return json.load(f)


class RankTopBottomVsSpy(unittest.TestCase):
    def setUp(self):
        self.j = load()
        self.b = self.j["rank_top_bottom_vs_spy"]

    def test_both_horizons_are_measured(self):
        for h in ("5", "20"):
            self.assertIn(h, self.b, "النافذة %s مش مقاسة" % h)
            self.assertGreater(self.b[h]["days"], 100, "أيام قليلة أوي في نافذة %s" % h)
            self.assertGreater(self.b[h]["top"]["n"], 100)
            self.assertGreater(self.b[h]["bottom"]["n"], 100)
            self.assertGreaterEqual(self.b[h]["avg_names_top"], 1)

    def test_the_spread_is_top_minus_bottom(self):
        for h, v in self.b.items():
            want = v["top"]["meanPct"] - v["bottom"]["meanPct"]
            self.assertAlmostEqual(v["spread_top_minus_bottom"]["meanPct"], want, delta=0.01,
                                   msg="الفرق المنشور في %s مش مطابق لـ top - bottom" % h)

    def test_the_excess_is_measured_against_spy(self):
        for h, v in self.b.items():
            self.assertAlmostEqual(v["top_excess_vs_spy"]["meanPct"], v["top"]["meanPct"] - v["spy"]["meanPct"],
                                   delta=0.01, msg="فارق أعلى 10%% عن SPY مش مطابق في %s" % h)
            self.assertAlmostEqual(v["bottom_excess_vs_spy"]["meanPct"], v["bottom"]["meanPct"] - v["spy"]["meanPct"],
                                   delta=0.01, msg="فارق أقل 10%% عن SPY مش مطابق في %s" % h)

    def test_the_numbers_are_in_a_plausible_range(self):
        for h, v in self.b.items():
            for k in ("top", "bottom", "spy"):
                self.assertLess(abs(v[k]["meanPct"]), 50, "%s في %s بره المدى المعقول" % (k, h))
            self.assertLess(abs(v["spread_top_minus_bottom"]["t"]), 100)

    def test_the_file_says_where_it_came_from(self):
        self.assertTrue(self.j.get("from") and self.j.get("to"))
        self.assertGreater(self.j.get("symbols") or 0, 50)


if __name__ == "__main__":
    unittest.main()
