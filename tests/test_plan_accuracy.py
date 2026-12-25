import datetime as dt
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import plan_accuracy as P  # noqa: E402

UTC = dt.timezone.utc
ROW = {"t": "AAA", "grade": "A", "price": 100.0, "plan": {"target": 110.0, "stop": 95.0}, "session": "2026-12-22"}


def snap(*rows, session="2026-12-22"):
    return {"session": session, "market": "US", "state": "open", "written_at": session + "T16:00:00Z", "rows": list(rows)}


def bars(*rows):
    return [["2026-12-22", 99, 101, 98, 100]] + [list(r) for r in rows]


SPY = bars(["2026-12-23", 100, 101, 99, 101], ["2026-12-24", 101, 103, 100, 102])


class Evaluate(unittest.TestCase):
    def test_entry_is_next_open_and_same_window_as_spy(self):
        e = P.evaluate(ROW, bars(["2026-12-23", 102, 104, 101, 103.02]), SPY, "2026-12-23")
        self.assertEqual((e["state"], e["plan"], e["entry"]), ("ok", "open", 102))
        self.assertAlmostEqual(e["r1"], 0.01)
        self.assertAlmostEqual(e["s1"], 0.01)
        self.assertNotIn("r5", e)

    def test_closed_day_of_a_hit_target(self):
        # الدخول 102 والهدف على نفس المسافة = 112، اتلمس تاني جلسة
        e = P.evaluate(ROW, bars(["2026-12-23", 102, 104, 101, 103], ["2026-12-24", 103, 112.5, 102, 111]), SPY, "2026-12-24")
        self.assertEqual((e["plan"], e["days"], e["closed"]), ("target", 2, "2026-12-24"))

    def test_session_not_finished_is_not_counted(self):
        b = bars(["2026-12-23", 102, 104, 50, 60])
        self.assertEqual(P.evaluate(ROW, b, SPY, "2026-12-22")["state"], "waiting")

    def test_gap_in_bars_or_split_is_no_data(self):
        self.assertEqual(P.evaluate(ROW, bars(["2026-12-24", 102, 104, 101, 103]), SPY, "2026-12-24")["state"], "noData")
        split = [["2026-12-22", 9.9, 10.1, 9.8, 10], ["2026-12-23", 10, 10.2, 9.9, 10.1]]
        self.assertEqual(P.evaluate(ROW, split, SPY, "2026-12-23")["state"], "noData")


class Calendar(unittest.TestCase):
    def test_last_closed(self):
        at = lambda *a: P.last_closed(dt.datetime(*a, tzinfo=UTC))
        self.assertEqual(at(2026, 12, 23, 18, 0), "2026-12-22")    # الجلسة شغالة
        self.assertEqual(at(2026, 12, 23, 21, 10), "2026-12-22")   # قفلت من 10 دقايق بس
        self.assertEqual(at(2026, 12, 23, 21, 37), "2026-12-23")
        self.assertEqual(at(2026, 12, 24, 18, 30), "2026-12-24")   # نص يوم
        self.assertEqual(at(2026, 12, 25, 18, 0), "2026-12-24")    # إجازة
        self.assertEqual(P.nth_session("2026-12-22", 5), "2026-12-30")


class Update(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.store = os.path.join(self.dir.name, "freeze")
        os.makedirs(self.store)
        self.out = os.path.join(self.dir.name, "accuracy.json")
        self.save(snap(ROW, dict(ROW, t="CCC", grade="C", plan=None)))
        self.asked = []
        self.legacy = []

    def save(self, s):
        with open(os.path.join(self.store, s["session"] + ".01.json"), "w") as f:
            json.dump(s, f)

    def run_update(self, now, have, got):
        def fetch(ts, start, log=None):
            self.asked.append(set(ts))
            return {t: b for t, b in got.items() if t in ts}
        return P.update(self.out, have, self.store, now, fetch, log=lambda *_: None, legacy=self.legacy)

    def test_uses_scan_bars_fetches_the_rest_and_runs_once_per_close(self):
        now = dt.datetime(2026, 12, 23, 22, 0, tzinfo=UTC)
        b = bars(["2026-12-23", 102, 104, 101, 103])
        self.assertTrue(self.run_update(now, {"AAA": b}, {"SPY": SPY, "CCC": b}))
        self.assertEqual(self.asked, [{"SPY", "CCC"}])
        with open(self.out) as f:
            j = json.load(f)
        self.assertEqual((j["through"], j["total"], j["groups"]["AB"]["n"], j["groups"]["AB"]["open"]), ("2026-12-23", 2, 1, 1))
        self.assertEqual(j["groups"]["C"]["none"], 1)
        self.assertEqual([p["t"] for p in j["plans"]], ["AAA"])
        self.assertFalse(self.run_update(now, {}, {}))                       # مفيش جديد
        self.save(snap(dict(ROW, session="2026-12-24"), session="2026-12-24"))
        self.assertTrue(self.run_update(now, {"AAA": b, "CCC": b}, {"SPY": SPY}))    # جلسة جديدة اتسجلت

    def test_legacy_log_is_reported_apart(self):
        now = dt.datetime(2026, 12, 23, 22, 0, tzinfo=UTC)
        b = bars(["2026-12-23", 100, 104, 99, 103])
        self.legacy = [{"t": "OLD", "session": "2026-12-22", "price": 100, "grade": None}, {"t": "GONE", "session": "2026-12-22", "price": 5, "grade": "C"}]
        self.assertTrue(self.run_update(now, {"AAA": b, "CCC": b}, {"SPY": SPY, "OLD": b}))
        with open(self.out) as f:
            j = json.load(f)
        self.assertEqual((j["total"], j["legacy"]["n"], j["legacy"]["r1"]["n"], j["legacy"]["noData"]), (2, 2, 1, 1))
        self.assertAlmostEqual(j["legacy"]["r1"]["avg"], 0.03)
        self.assertIsNone(j["legacy"]["rows"][1]["last"])

    def test_source_down_keeps_the_old_file(self):
        with open(self.out, "w") as f:
            f.write('{"v": 0}')
        self.assertFalse(self.run_update(dt.datetime(2026, 12, 23, 22, 0, tzinfo=UTC), {}, {}))
        with open(self.out) as f:
            self.assertEqual(f.read(), '{"v": 0}')


if __name__ == "__main__":
    unittest.main()
