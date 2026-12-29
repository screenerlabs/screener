"""مود «تجميع» (accum.py): الجلسة المعروضة لازم تبقى أول إقفال فوق نطاق 40 جلسة، والخطة نفس حساب bh-accum.js."""
import datetime as dt
import json
import os
import subprocess
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import accum  # noqa: E402

END = dt.date(2026, 12, 22)


def bars(last=1.08, vol=4.0, n=250, end=END, px=40.0, wide=0.03):
    """نطاق هادي، وآخر شمعة = last × السعر بحجم vol ضعف المعتاد."""
    days = [d for d in (end - dt.timedelta(days=i) for i in range(n * 2, -1, -1)) if d.weekday() < 5][-n:]
    c = [px * (1 + wide * ((i * 7) % 11 - 5) / 5) for i in range(n - 1)] + [px * last]
    return [[d.isoformat(), v * 0.995, v * 1.012, v * 0.985, v, 1e6 * (vol if i == n - 1 else 1)] for i, (d, v) in enumerate(zip(days, c))]


def names(market, b, fin=95, day=END, **kw):
    rows = [{"t": "X", "bars": b, "fin": fin, **kw}] + [{"t": "F%d" % i, "fin": i} for i in range(20)]
    return [s["t"] for s in accum.build(rows, market, day.isoformat())["stocks"]]


class Pick(unittest.TestCase):
    def test_first_close_above_the_range_is_listed(self):
        self.assertEqual(names("US", bars()), ["X"])
        s = accum.build([{"t": "X", "bars": bars(), "fin": 1}], "EGX", END.isoformat())["stocks"][0]
        self.assertGreater(s["close"], s["top"])
        self.assertAlmostEqual(s["rv"], 4.0)

    def test_still_inside_the_range_is_not(self):
        self.assertEqual(names("US", bars(last=1.02)), [])

    def test_a_wide_range_is_not_a_base(self):
        self.assertEqual(names("US", bars(wide=0.2, last=1.3)), [])

    def test_day_two_of_the_same_move_is_not_a_new_start(self):
        b = bars()
        nxt = [(END + dt.timedelta(days=1)).isoformat()] + [v * 1.03 for v in b[-1][1:5]] + [4e6]
        self.assertEqual(names("US", b + [nxt], day=END + dt.timedelta(days=1)), [])

    def test_a_later_bar_never_changes_an_earlier_session(self):
        b = bars()
        later = [(END + dt.timedelta(days=1)).isoformat(), 1, 1, 1, 1, 1]
        self.assertEqual(names("US", b + [later]), ["X"])

    def test_us_needs_strong_financials_and_no_offering_or_spike(self):
        self.assertEqual(names("US", bars(), fin=10), [])
        self.assertEqual(names("US", bars(), fin=None), [])
        self.assertEqual(names("US", bars(), dilution=True), [])
        self.assertEqual(names("US", bars(last=1.2)), [])

    def test_egypt_needs_three_times_the_volume_and_no_financials(self):
        self.assertEqual(names("EGX", bars(vol=2.5), fin=None), [])
        self.assertEqual(names("EGX", bars(vol=3.5), fin=None), ["X"])

    def test_a_stock_without_the_session_bar_or_its_volume_is_skipped_and_counted(self):
        b = bars()
        self.assertEqual(accum.build([{"t": "X", "bars": b[:-1]}], "EGX", END.isoformat())["checked"], 0)
        b[-1][5] = None
        self.assertEqual(accum.build([{"t": "X", "bars": b}], "EGX", END.isoformat())["checked"], 0)

    def test_recent_lists_earlier_sessions_only(self):
        b = bars()
        nxt = [[(END + dt.timedelta(days=k)).isoformat()] + [v * 1.02 for v in b[-1][1:5]] + [1e6] for k in (1, 2)]
        got = accum.recent([{"t": "X", "bars": b + nxt}], "EGX", nxt[-1][0])
        self.assertEqual(got, [{"t": "X", "session": END.isoformat()}])


class Session(unittest.TestCase):
    def at(self, m, s):
        return accum.last_done(m, dt.datetime.fromisoformat(s))[0]

    def test_a_running_session_is_never_used(self):
        self.assertEqual(self.at("US", "2026-12-22T17:00:00+00:00"), "2026-12-21")
        self.assertEqual(self.at("US", "2026-12-22T22:00:00+00:00"), "2026-12-22")
        self.assertEqual(self.at("US", "2026-12-23T10:00:00+00:00"), "2026-12-22")
        self.assertEqual(self.at("EGX", "2026-12-22T10:00:00+00:00"), "2026-12-21")
        self.assertEqual(self.at("EGX", "2026-12-22T12:46:00+00:00"), "2026-12-22")

    def test_the_fuller_copy_of_a_session_stays(self):
        old = {"session": "2026-12-22", "checked": 200, "stocks": [1]}
        self.assertIs(accum.keep({"session": "2026-12-22", "checked": 90}, old), old)
        for new in ({"session": "2026-12-22", "checked": 210}, {"session": "2026-12-23", "checked": 90}):
            self.assertIs(accum.keep(new, old), new)
        self.assertEqual(accum.keep({"session": "a", "checked": 1}, None)["session"], "a")


class Plan(unittest.TestCase):
    def test_limits(self):
        for px in (3, 9.5, 47, 220, 480, 727):
            p = accum.plan("US", px, px * 0.02)
            self.assertLessEqual(p["loss"], 50)
            self.assertLessEqual(p["value"], 1000)
            self.assertTrue(49.99 <= p["profit"] <= 100.01)
            self.assertGreaterEqual(p["profit"], 2 * p["loss"] - 1e-6)
        e = accum.plan("EGX", 56.63, 2.14)
        self.assertEqual(e["shares"], 441)
        self.assertLessEqual(e["value"], 25000)
        self.assertLessEqual(e["loss"], 2500)
        self.assertAlmostEqual(e["stop"], 56.63 * 0.9)
        self.assertAlmostEqual(e["target"], 56.63 * 1.15)
        self.assertEqual((e["maxDays"], accum.plan("US", 47, 1)["maxDays"]), (40, 20))
        self.assertEqual(accum.plan("US", 5, 0.9)["why"], "far")
        self.assertEqual(accum.plan("US", 1500, 30)["why"], "big")

    def test_page_computes_the_same_plan(self):
        cases = [(m, e, a) for m in ("US", "EGX") for e in (0.8, 3.3, 47.05, 499, 501, 728.27, 1500, 30000) for a in (0.001, 0.0173, 0.04, 0.2, 0.6)]
        args = [[m, e, 0.1 * e if m == "EGX" else max(2 * e * a, 0.02 * e)] for m, e, a in cases]
        js = "const A=require('./bh-accum.js');console.log(JSON.stringify(%s.map(a=>A.planAt(...a))))" % json.dumps(args)
        got = json.loads(subprocess.run(["node", "-e", js], cwd=ROOT, capture_output=True, text=True, check=True).stdout)
        for (m, e, a), g in zip(cases, got):
            want = accum.plan(m, e, e * a)
            self.assertEqual(set(want), set(g), (m, e, a))
            for k, v in want.items():
                (self.assertEqual if isinstance(v, str) else self.assertAlmostEqual)(v, g[k], msg=str((m, e, a, k)))


class Feeds(unittest.TestCase):
    def test_egypt_takes_the_closed_session_from_tradingview(self):
        import egx_screener as eg
        b, last = bars()[:-1], bars(vol=5)[-1]
        t = dt.datetime(2026, 12, 22, 8, tzinfo=dt.timezone.utc).timestamp()
        raw = [{"sym": "X", "time": t, "open": last[1], "high": last[2], "low": last[3], "close": last[4], "volume": last[5]}]
        with mock.patch.object(accum, "last_done", return_value=("2026-12-22", "closed")):
            out = eg.accum_list(raw, [{"t": "X", "name": "x", "_year": b}], "/nope")
        self.assertEqual([s["t"] for s in out["stocks"]], ["X"])
        # الجلسة شغالة: سعر النهارده ما يتحسبش على إقفال امبارح
        with mock.patch.object(accum, "last_done", return_value=("2026-12-21", "open")):
            self.assertEqual(eg.accum_list(raw, [{"t": "X", "name": "x", "_year": b}], "/nope")["stocks"], [])

    def test_us_drops_a_stock_with_offering_news(self):
        import us_screener as us
        rows = [{"t": "X", "name": "x", "_year": bars(), "rulesFin": 95}] + [{"t": "F%d" % i, "rulesFin": i} for i in range(20)]
        for dil, want in ((False, ["X"]), (True, [])):
            r = [dict(x) for x in rows]
            with mock.patch.object(accum, "last_done", return_value=("2026-12-22", "closed")), \
                    mock.patch.object(us, "check_picks", side_effect=lambda a, c, cand: [x.update(dilution=dil) for x in cand]):
                self.assertEqual([s["t"] for s in us.accum_list(r, {})["stocks"]], want)


if __name__ == "__main__":
    unittest.main()
