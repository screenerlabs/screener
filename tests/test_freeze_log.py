# -*- coding: utf-8 -*-
"""سجل التجميد: ملف لكل يوم، ممنوع overwrite، وأول تسجيل بس في المقارنة."""
import datetime as dt
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import freeze_log as F  # noqa: E402

PAYLOAD = {"generated_at": "2026-12-22T14:00:00Z", "session": "open", "stocks": [
    {"ticker": "AAA", "grade": "A", "fin": 90, "price": 100.0, "plan": {"target": 110, "stop": 95}},
    {"ticker": "BBB", "grade": "C", "fin": 55, "price": 20.0, "plan": None},
]}
WHEN = dt.datetime(2026, 12, 22, 14, 5, tzinfo=dt.timezone.utc)


class FreezeLog(unittest.TestCase):
    def test_writes_one_file_per_day_with_the_row_fields(self):
        with tempfile.TemporaryDirectory() as d:
            p = F.write(d, PAYLOAD, "abc1234", WHEN)
            self.assertTrue(os.path.basename(p).startswith("2026-12-22."))
            snap = json.load(open(p))
            self.assertEqual(snap["day"], "2026-12-22")
            r = snap["rows"][0]
            for k in ("at_utc", "at_cairo", "session", "t", "grade", "fin", "price", "build", "generated_at"):
                self.assertIn(k, r)
            self.assertEqual(r["build"], "abc1234")
            self.assertEqual(r["generated_at"], "2026-12-22T14:00:00Z")

    def test_same_day_gets_a_new_seq_not_an_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            p1 = F.write(d, PAYLOAD, "abc1234", WHEN)
            before = open(p1).read()
            p2 = F.write(d, PAYLOAD, "abc1234", WHEN)
            self.assertNotEqual(p1, p2)
            self.assertTrue(os.path.basename(p2).endswith(".02.json"))
            self.assertEqual(open(p1).read(), before, "الملف الأول اتغيّر — ده overwrite")

    def test_first_per_day_is_used_once(self):
        with tempfile.TemporaryDirectory() as d:
            F.write(d, PAYLOAD, "abc1234", WHEN)
            F.write(d, PAYLOAD, "abc1234", WHEN)
            rows = F.first_per_day(F.load_all(d))
            self.assertEqual(len(rows), 2, "السهم اتحسب مرتين")

    def test_performance_needs_ten_samples(self):
        with tempfile.TemporaryDirectory() as d:
            F.write(d, PAYLOAD, "abc1234", WHEN)
            snaps = F.load_all(d)
            res = F.performance(snaps, lambda t, day: 105.0, lambda day: 0.01)
            self.assertIsNone(res["A"]["avg"])
            self.assertIn("مش متاح", res["A"]["why"])

    def test_plan_outcome_target_vs_stop(self):
        rows = [{"t": "AAA", "day": "2026-12-22", "plan": {"target": 110, "stop": 95}},
                {"t": "BBB", "day": "2026-12-22", "plan": {"target": 25, "stop": 18}}]
        out = F.plan_outcome(rows, lambda t, day: 112.0 if t == "AAA" else 17.0)
        self.assertEqual(out["target"], 1)
        self.assertEqual(out["stop"], 1)

    def test_existing_file_is_never_truncated(self):
        """الملف بيتفتح بـ"x": لو الملف موجود، الكتابة بترفض والملف القديم بيفضل زي ما هو."""
        with tempfile.TemporaryDirectory() as d:
            folder = os.path.join(d, "data", "freeze")
            os.makedirs(folder)
            first = os.path.join(folder, "2026-12-22.01.json")
            with open(first, "w", encoding="utf-8") as f:
                f.write("محتوى قديم ممنوع يتلمس")
            before = open(first, encoding="utf-8").read()
            p = F.write(d, PAYLOAD, "abc1234", WHEN)
            self.assertNotEqual(p, first, "كتب فوق الملف الموجود")
            self.assertTrue(os.path.basename(p).endswith(".02.json"))
            self.assertEqual(open(first, encoding="utf-8").read(), before)
            self.assertEqual(len(os.listdir(folder)), 2)

    def test_rerun_of_the_same_day_gets_a_new_seq(self):
        with tempfile.TemporaryDirectory() as d:
            paths = [F.write(d, PAYLOAD, "abc1234", WHEN) for _ in range(3)]
            names = [os.path.basename(p) for p in paths]
            self.assertEqual(names, ["2026-12-22.01.json", "2026-12-22.02.json", "2026-12-22.03.json"])
            self.assertEqual(len(set(paths)), 3)
            self.assertEqual(len(os.listdir(os.path.join(d, "data", "freeze"))), 3)



if __name__ == "__main__":
    unittest.main()
