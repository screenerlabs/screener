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

    def test_a_file_without_more_is_completed_once(self):
        a = G.build(ROWS, {}, at(LAST, 17))
        old = {**{k: v for k, v in a.items() if k != "more"}, "stocks": a["stocks"][::-1]}
        b = G.build(ROWS, old, at(LAST, 18))
        self.assertEqual((b["stocks"], b["more"]), (old["stocks"], a["more"]))
        self.assertIsNone(G.build(ROWS, b, at(LAST, 19)))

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


class Early(unittest.TestCase):
    """العلامة من شموع قفلت لحد 7:00 بس، وبتتحسب مرة واحدة."""
    F = {"for": "2027-01-04", "asOf": "2026-12-31 16:40 ET", "stocks": [{"t": "UP", "close": 10.0}, {"t": "FADE", "close": 10.0}, {"t": "THIN", "close": 10.0}], "more": [{"t": "MORE", "close": 5.0}]}

    @staticmethod
    def run_up(px, n=12, top=None, end=420):
        return [(end - 5 * (n - i), top or px, px, px) for i in range(n)]

    def bars(self, **k):
        return {"UP": self.run_up(10.6), "FADE": self.run_up(10.6, top=12), "THIN": self.run_up(11, n=11), "MORE": self.run_up(5.5), **k}

    def test_strong_names(self):
        f = G.mark(self.F, self.bars(), at(NXT, 7, 20))
        self.assertEqual([x["t"] for x in f["early"]["names"]], ["MORE", "UP"])
        self.assertEqual(f["early"]["names"][1], {"t": "UP", "px": 10.6, "gain": 6.0, "hold": 100, "candles": 12})
        self.assertGreater(f["asOf"], self.F["asOf"])               # keep_newest بيقارن بيه
        self.assertFalse(G.mark_due(f, at(NXT, 7, 30)))

    def test_nothing_after_seven_counts(self):
        late = self.run_up(10.0) + [(420, 13, 10, 13), (425, 14, 13, 14)]
        self.assertEqual([x["t"] for x in G.mark(self.F, self.bars(UP=late), at(NXT, 7, 30))["early"]["names"]], ["MORE"])

    def test_waits_for_the_source(self):
        behind = {t: self.run_up(11, end=400) for t in ("UP", "FADE", "THIN", "MORE")}
        self.assertIsNone(G.mark(self.F, behind, at(NXT, 7, 20)))
        self.assertIsNone(G.mark(self.F, {"UP": self.run_up(11)}, at(NXT, 7, 20)))

    def test_when(self):
        for t, want in ((at(NXT, 7, 10), False), (at(NXT, 7, 15), True), (at(NXT, 9, 29), True), (at(NXT, 9, 30), False), (at(dt.date(2027, 1, 3), 8), False)):
            self.assertEqual(G.mark_due(self.F, t), want, t)

    def test_the_mark_is_scored_after_the_close(self):
        old = {"for": "2026-12-31", "stocks": [{"t": "S00", "close": 9.0}], "early": {"names": [{"t": "S01", "px": 8.0}, {"t": "GONE", "px": 3.0}]}}
        self.assertEqual(G.build(ROWS, old, at(LAST, 17))["log"][-1]["strong"], [{"t": "S01", "up": 31.2, "end": 25.0}])


if __name__ == "__main__":
    unittest.main()
