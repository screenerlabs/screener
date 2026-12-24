"""Yahoo بيسيب شمعة آخر جلسة مقفولة فاضية وقت الجلسة وقبل الفتح: لازم تتبني من شموع الـ5 دقايق."""
import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pandas as pd  # noqa: E402
import us_screener as us  # noqa: E402

COLS = ["Open", "High", "Low", "Close", "Volume"]


def daily(days, last_close=None):
    ix = pd.DatetimeIndex(days).tz_localize("America/New_York")
    df = pd.DataFrame([[2.0, 2.5, 1.9, 2.3, 100.0]] * len(days), index=ix, columns=COLS)
    if last_close is not None:
        df.iloc[-1, 3] = last_close
    return df


class T:
    calls = 0

    def history(self, **kw):
        self.calls += 1
        ix = pd.date_range("2026-12-22 09:30", periods=78, freq="5min", tz="America/New_York")
        df = pd.DataFrame([[2.4, 2.45, 2.35, 2.5, 10.0]] * 78, index=ix, columns=COLS)
        df.iloc[5, 1] = 2.8
        return df


def at(h, m):
    return dt.datetime(2026, 12, 23, h, m, tzinfo=us.ET)


class LastSessionBar(unittest.TestCase):
    def test_open_session_rebuilds_yesterday_with_official_close(self):
        d = daily(["2026-12-18", "2026-12-21", "2026-12-23"])
        info = {"regularMarketPreviousClose": 2.52, "regularMarketTime": at(10, 0).timestamp()}
        (out,) = us.fill_last_session(T(), info, d, now=at(10, 0))
        self.assertEqual([i.strftime("%m-%d") for i in out.index], ["12-18", "12-21", "12-22", "12-23"])
        self.assertEqual(out.iloc[2].tolist(), [2.4, 2.8, 2.35, 2.52, 780.0])

    def test_premarket_replaces_empty_close_and_ignores_stale_reference(self):
        d = daily(["2026-12-21", "2026-12-22"], last_close=float("nan"))
        info = {"regularMarketPreviousClose": 2.3, "regularMarketTime": dt.datetime(2026, 12, 22, 16, 0, tzinfo=us.ET).timestamp()}
        (out,) = us.fill_last_session(T(), info, d, now=at(7, 0))
        self.assertEqual(len(out), 2)
        self.assertEqual(out["Close"].iloc[-1], 2.5)

    def test_complete_table_is_untouched_without_a_request(self):
        t, d = T(), daily(["2026-12-21", "2026-12-22", "2026-12-23"])
        (out,) = us.fill_last_session(t, {}, d, now=at(10, 0))
        self.assertIs(out, d)
        self.assertEqual(t.calls, 0)

    def test_after_the_close_nothing_changes(self):
        t, d = T(), daily(["2026-12-21", "2026-12-23"])
        (out,) = us.fill_last_session(t, {}, d, now=at(17, 0))
        self.assertIs(out, d)


if __name__ == "__main__":
    unittest.main()
