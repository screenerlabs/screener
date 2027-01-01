"""مود «استعد» (getready.py): قايمة الجلسة الجاية من آخر جلسة قفلت بس، بتثبت، ونتيجتها بتتسجل."""
import datetime as dt
import unittest

import getready as G
import market_calendar as cal

ET = G.S.TZ["US"]
LAST, NXT = dt.date(2026, 12, 31), dt.date(2027, 1, 4)      # بعدها إجازة وويك إند


def at(d, h, m=0):
    return dt.datetime.combine(d, dt.time(h, m), ET)


def row(t, **k):
    return {"name": t, "description": t, "type": "stock", "typespecs": ["common"], "close": 10.0, "change": 1.0, "high": 10.5, "low": 9.5, "time": at(LAST, 9, 30).timestamp(),
            "Volatility.M": 10.0, "Volatility.W": 10.0, "relative_volume_10d_calc": 1.0, "average_volume_30d_calc": 1e6, "average_volume_60d_calc": 1e6, **k}


ROWS = [row("S%02d" % i, **{"Volatility.M": 10.0 + i}) for i in range(25)]


class When(unittest.TestCase):
    def test_only_after_the_close(self):
        self.assertTrue(cal.us_is_trading_day(LAST) and not cal.us_is_trading_day(dt.date(2027, 1, 1)))
        for t, want in ((at(LAST, 12), None), (at(LAST, 16, 10), None), (at(LAST, 16, 30), (LAST, NXT)), (at(dt.date(2027, 1, 1), 12), (LAST, NXT)),
                        (at(NXT, 8), (LAST, NXT)), (at(NXT, 10), None)):
            self.assertEqual(G.target(t), want, t)

    def test_the_list_is_frozen_for_its_session(self):
        a = G.build(ROWS, {}, at(LAST, 17))
        self.assertEqual((a["for"], len(a["stocks"]), a["stocks"][0]["t"]), ("2027-01-04", 20, "S24"))
        self.assertIsNone(G.build(ROWS[::-1], a, at(NXT, 8)))

    def test_rows_of_an_older_session_make_no_list(self):
        self.assertIsNone(G.build([{**r, "time": at(dt.date(2026, 12, 30), 9, 30).timestamp()} for r in ROWS], {}, at(LAST, 17)))


class Pick(unittest.TestCase):
    def names(self, *extra):
        return [x["t"] for x in G.select(ROWS + list(extra), LAST, NXT)]

    def test_limits(self):
        hot = {"Volatility.M": 90.0}
        bad = [row("LOW", close=1.5, **hot), row("HIGH", close=25, **hot), row("THIN", average_volume_30d_calc=5e4, **hot), row("PREF", typespecs=["preferred"], **hot),
               row("NEW", **{"Volatility.M": None}), row("FEW", average_volume_60d_calc=1e5, **hot)]
        self.assertEqual(self.names(*bad), self.names())
        self.assertEqual(self.names(row("ADR", type="dr", typespecs=[""], **hot))[0], "ADR")

    def test_earnings_before_the_next_open(self):
        e = lambda d, h, when, k="earnings_release_next": G.earnings({k + "_date": at(d, h).timestamp(), k + "_time": when}, LAST, NXT)
        self.assertEqual(e(NXT, 7, -1), "before")
        self.assertEqual(e(NXT, 7, 0), "day")
        self.assertEqual(e(LAST, 16, 1, "earnings_release"), "after")
        self.assertEqual(e(dt.date(2027, 1, 2), 9, 0), "after")
        for no in (e(NXT, 16, 1), e(LAST, 7, -1, "earnings_release"), e(dt.date(2027, 1, 5), 7, -1), G.earnings({}, LAST, NXT)):
            self.assertIsNone(no)
        self.assertEqual(self.names(row("EARN", earnings_release_next_date=at(NXT, 7).timestamp(), earnings_release_next_time=-1))[0], "EARN")


class Log(unittest.TestCase):
    OLD = {"for": "2026-12-31", "stocks": [{"t": "S00", "close": 9.0}, {"t": "S01", "close": 10.0}, {"t": "S02", "close": 11.0}, {"t": "S03", "close": 1.0}, {"t": "GONE", "close": 5.0}],
           "log": [{"d": "2026-12-30", "n": 20, "seen": 20, "big": [], "down": 3}]}

    def test_what_happened_is_recorded(self):
        got = G.build(ROWS, self.OLD, at(LAST, 17))["log"]
        self.assertEqual([x["d"] for x in got], ["2026-12-30", "2026-12-31"])
        self.assertEqual(got[1], {"d": "2026-12-31", "n": 5, "seen": 4, "big": [{"t": "S00", "up": 16.7}], "down": 1})   # S03 طلع 10 أضعاف = تقسيم، مش حركة

    def test_a_list_for_another_session_is_not_scored(self):
        self.assertEqual(len(G.build(ROWS, {**self.OLD, "for": "2026-12-30"}, at(LAST, 17))["log"]), 1)


if __name__ == "__main__":
    unittest.main()
