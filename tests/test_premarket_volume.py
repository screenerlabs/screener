"""سجل السيولة قبل الفتح: الأوقات، واللي بيتسجل، واللي ما كانش في القراية."""
import datetime as dt
import unittest

import premarket_volume as V

ET = V.S.TZ["US"]
DAY = dt.date(2027, 1, 4)


def at(h, m=0, d=DAY):
    return dt.datetime.combine(d, dt.time(h, m), ET)


def row(t, v, px, chg, d=DAY):
    return {"name": t, "close": 5.0, "premarket_close": px, "premarket_change": chg, "premarket_volume": v, "premarket_time": at(6, d=d).timestamp()}


class Log(unittest.TestCase):
    def test_when(self):
        for t, want in ((at(4, 40), None), (at(5, 0), 75), (at(6, 30), 0), (at(8, 20), None), (at(6, 0, dt.date(2027, 1, 1)), None)):
            self.assertEqual(V.wait_min(t, t.date()), want, t)

    def test_what_is_kept(self):
        reads = []
        V.add(reads, [row("RUN", 1e4, 5.1, 2), row("FLAT", 9e5, 5, 0), row("LIST", 100, 5, 0), row("OLD", 9e5, 9, 80, dt.date(2026, 12, 31))], 360, DAY.isoformat())
        V.add(reads, [row("RUN", 5e4, 5.5, 10)], 365, DAY.isoformat())
        V.add(reads, [], 370, DAY.isoformat())                  # قراية فاضية ما بتتحسبش
        f = V.pack(reads, {"LIST"}, DAY.isoformat(), at(8, 20))
        self.assertEqual(f["at"], ["06:00", "06:05"])
        self.assertEqual(f["stocks"], {"LIST": {"close": 5.0, "ready": True, "v": [100, None], "p": [5, None]}, "RUN": {"close": 5.0, "ready": False, "v": [10000, 50000], "p": [5.1, 5.5]}})


if __name__ == "__main__":
    unittest.main()
