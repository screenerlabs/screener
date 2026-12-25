"""حالة السوق: الأمريكي كان بيطلب ملف محدش بينشره، فالمربع كان دايماً «مش معروفة»."""
import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import bh_regime as R  # noqa: E402
import us_screener as us  # noqa: E402
import egx_screener as egx  # noqa: E402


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

    def test_egx_tiles_collect_one_close_per_session(self):
        now = {"EGX 30": {"close": 110.0, "chg": 1.2, "chg5": 2.0, "chg1m": 3.0, "ma50": 100.0, "ma200": 90.0},
               "EGX 100": {"close": 50.0, "chg": -0.1}}
        prev = [{"name": "EGX 30", "hist": [["2026-12-23", 100.0], ["2026-12-24", 105.0]]}]
        a, b = egx.index_tiles(now, prev, "2026-12-24")
        self.assertEqual((a["name"], a["state"], a["spark"]), ("EGX 30", "up", [100.0, 110.0]))
        self.assertEqual((b["name"], b["close"], b["chg"], b["state"]), ("EGX 100", 50.0, -0.1, None))
        self.assertEqual([t["name"] for t in egx.index_tiles({"EGX 30": now["EGX 30"]}, [], "2026-12-24")], ["EGX 30"])
        self.assertEqual(egx.index_tiles({}, prev, "2026-12-24"), [])
        long = [{"name": "EGX 30", "hist": [[f"2026-10-{d:02d}", d] for d in range(1, 32)]}]
        self.assertEqual(len(egx.index_tiles(now, long, "2026-12-24")[0]["hist"]), egx.HIST_DAYS)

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
