"""«حلّل» لازم يرد على أي سهم مصري: الأسهم اللي بره اللوحة، واللي من غير شموع (KORA)، واللي شموعها مش متعدّلة بعد تقسيم (ORHD)."""
import argparse
import os
import sys
import unittest
from unittest import mock

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import egx_screener as eg  # noqa: E402

IDX = {"chg": 0.1, "chg1m": 0.3}
ARGS = argparse.Namespace(max_price=50.0, min_value=5e6)


def tv(sym, close=1.66, value=23e6, **kw):
    return {"sym": sym, "description": sym, "close": close, "change": -1.2, "volume": value / close, "Value.Traded": value,
            "high": close * 1.02, "low": close, "time": 1798358400, "ATR": 0.0735, "RSI": 37.5, "SMA50": 1.8658,
            "High.1M": 1.93, "Low.1M": 1.64, "High.3M": 4.06, "Low.3M": 1.51,
            "price_52_week_high": 4.31, "price_52_week_low": 1.51, "average_volume_30d_calc": 51e6, **kw}


def frame(close, freq="B"):
    c = np.asarray(close, float)
    i = pd.date_range(end="2026-12-24", periods=len(c), freq=freq, tz="UTC")
    return pd.DataFrame({"Open": c, "High": c * 1.01, "Low": c * 0.99, "Close": c, "Volume": 1e6}, index=i)


def wave(n, base):
    return base * (1 + 0.08 * np.sin(np.arange(n) / 6))


class OffBoard(unittest.TestCase):
    def test_stock_without_candles_still_has_levels_but_no_plan(self):
        with mock.patch.object(eg, "bars", return_value=pd.DataFrame()):
            r = eg.egx_row(tv("KORA"), dict(eg.CONFIG), IDX)
        self.assertEqual([v for v, _ in r["levels"]["dS"]], [1.64, 1.51])
        self.assertEqual([v for v, _ in r["levels"]["dR"]], [1.93, 4.06, 4.31])
        self.assertEqual((r["h52"], r["l52"], r["tech"]["atr"]), (4.31, 1.51, 0.07))
        self.assertIsNone(eg.egx_plan(r))
        self.assertEqual(eg.egx_plan_why(r), eg.NO_BARS_WHY)

    def test_every_stock_off_the_board_is_analyzed_without_a_grade(self):
        raw = [tv("BRD"), tv("RNK"), tv("DEAR", close=127.0), tv("THIN", value=1e5), tv("NOPX", close=1.0) | {"close": None}]
        with mock.patch.object(eg, "bars", side_effect=lambda s, p, i: frame(wave(240, 1.7))):
            rows = eg.off_board(raw, [{"t": "BRD"}], ARGS, dict(eg.CONFIG), IDX)
        self.assertEqual({r["t"]: r["off"]["why"] for r in rows}, {"RNK": "rank", "DEAR": "price", "THIN": "value"})
        self.assertEqual({r["grade"] for r in rows}, {None})
        self.assertIsNone(next(r for r in rows if r["t"] == "THIN")["egxPlan"])

    def test_one_failing_stock_does_not_stop_the_rest(self):
        def bars(sym, period, interval):
            if sym == "BAD":
                raise RuntimeError("boom")
            return frame(wave(240, 1.7))
        with mock.patch.object(eg, "bars", side_effect=bars):
            rows = eg.off_board([tv("BAD"), tv("GOOD")], [], ARGS, dict(eg.CONFIG), IDX)
        self.assertEqual([r["t"] for r in rows], ["GOOD"])

    def test_prices_from_before_a_split_are_dropped(self):
        year = frame(np.concatenate([wave(150, 40), wave(90, 10)]))
        week = frame(np.concatenate([wave(100, 40), wave(18, 10)]), "W")
        y, w = eg.after_split(year, week, 11.0)
        self.assertEqual(len(y), 90)
        self.assertLess(w["High"].max(), 12)
        with mock.patch.object(eg, "bars", side_effect=lambda s, p, i: week if i == "1wk" else year):
            r = eg.egx_row(tv("ORHD", close=10.2, price_52_week_high=11.0, price_52_week_low=9.0), dict(eg.CONFIG), IDX)
        self.assertEqual(r["h52"], 11.0)
        self.assertTrue(all(v < 12 for v, _ in r["levels"]["dR"] + r["levels"]["wR"]))

    def test_history_that_agrees_with_tradingview_is_untouched(self):
        year = frame(np.concatenate([wave(150, 40), wave(90, 10)]))
        self.assertEqual(len(eg.after_split(year, year, 43.7)[0]), 240)


if __name__ == "__main__":
    unittest.main()
