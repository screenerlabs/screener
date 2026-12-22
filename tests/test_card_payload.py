"""أرقام اتقرت غلط على الكروت الحية يوم 2026-12-22."""
import datetime as dt
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import egx_screener as eg  # noqa: E402


class EgxCard(unittest.TestCase):
    def test_roe_is_a_fraction_like_the_us_card(self):
        self.assertAlmostEqual(eg._frac(335.0259), 3.350259)      # الكارت بيضرب في 100: كان بيكتب 33502.6%
        self.assertIsNone(eg._frac(None))

    def test_card_levels_pass_the_publish_gate(self):
        got = eg._card_levels({"price": 10.0, "levels": {"dS": [[9.5, 2], [10.2, 1]], "dR": [[10.02, 1], [11, 3]]}})
        self.assertEqual(got, {"dS": [[9.5, 2]], "dR": [[11, 3]], "wS": [], "wR": []})

    def test_todays_moves_stay_after_the_close(self):
        t = dt.datetime(2026, 12, 22, 10, 0, tzinfo=eg.CAIRO)
        row = {"tv": {"time": t.timestamp(), "sym": "X", "open": 10, "close": 12, "high": 12, "relative_volume_10d_calc": 6}}
        after = eg.day_moves([row], t.replace(hour=17), "closed")
        self.assertFalse(after["stale"])
        self.assertEqual([x["t"] for x in after["gainers"]], ["X"])
        self.assertTrue(eg.day_moves([row], t + dt.timedelta(days=1), "closed")["stale"])


class UsChart(unittest.TestCase):
    def test_deep_names_fall_back_to_the_ranking_bars_of_the_board_row(self):
        src = open(os.path.join(ROOT, "us_screener.py"), encoding="utf-8").read()
        self.assertTrue(re.search(r'r\.get\("bars40"\) or _ranked_bars\.get\(r\["t"\]\)', src))


if __name__ == "__main__":
    unittest.main()
