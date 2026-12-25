"""حالة السوق: الأمريكي كان بيطلب ملف محدش بينشره، فالمربع كان دايماً «مش معروفة»."""
import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import bh_regime as R  # noqa: E402
import us_screener as us  # noqa: E402


class Regime(unittest.TestCase):
    def test_state_rules(self):
        self.assertEqual(R.state(110, 100, 90, 1.2, 2.0), "up")
        self.assertEqual(R.state(80, 100, 90, -1.2, -2.0), "down")
        self.assertEqual(R.state(110, 100, 90, -0.82, 0.4), "side")
        self.assertEqual(R.state(110, 100, 90, 1.2, 2.0, vix=27), "side")
        self.assertEqual(R.state(110, 100, 90, 1.2, 2.0, vix=31), "down")
        self.assertIsNone(R.state(110, None, None, None, None))

    def test_from_closes(self):
        g = R.from_closes([100.0] * 199 + [102.0, float("nan")], vix=18.1)
        self.assertEqual((g["level"], g["chg1"], g["chg5"], g["chg20"], g["ma200"]), (102.0, 2.0, 2.0, 2.0, 100.01))
        self.assertEqual(g["state"], "up")
        self.assertIsNone(R.from_closes([100.0] * 10))

    def test_index_tiles(self):
        t = R.tile("NASDAQ", [100.0] * 40 + [101.0, float("nan")])
        self.assertEqual((t["name"], t["close"], t["chg"], len(t["spark"]), t["spark"][-1]), ("NASDAQ", 101.0, 1.0, 30, 101.0))
        self.assertEqual((t["state"], t["ma50"], t["chg5"]), ("side", None, 1.0))
        self.assertIsNone(R.tile("DOW", [100.0, 101.0])["state"])
        self.assertIsNone(R.tile("DOW", [100.0]))

    def test_a_missing_index_does_not_hide_the_market_state(self):
        class T:
            def __init__(self, s): self.s = s
            def history(self, **k):
                import pandas as pd
                if self.s in ("^IXIC", "^VIX"):
                    raise RuntimeError("down")
                return pd.DataFrame({"Close": [100.0] * 220 + [102.0]})
        with mock.patch.object(us.yf, "Ticker", T):
            g = us.us_regime()
        self.assertEqual([t["name"] for t in g["indices"]], ["S&P 500", "DOW"])
        self.assertEqual(g["state"], "up")

    def test_us_scan_carries_it(self):
        g = R.from_closes([100.0] * 220)
        with mock.patch.object(us, "us_regime", return_value=g):
            self.assertEqual(us.api_scan([], None)["regime"], g)


if __name__ == "__main__":
    unittest.main()
