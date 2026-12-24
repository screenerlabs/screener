"""جلسة كل رقم: سعر من جلسة مع تغيّر محسوب على إقفال أقدم = البوابة ترفض.

الحالة الحقيقية (CARS 22 ديسمبر): سعر 16.96 (جلسة النهارده) مع +32.2% محسوبة على إقفال
18 ديسمبر بدل إقفال 21 ديسمبر (16.93) — يعني رقمين من جلستين على نفس السطر.
"""
import datetime as dt
import json
import os
import sys
import tempfile
import unittest
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import session_px          # noqa: E402
import verify_page         # noqa: E402

ET = ZoneInfo("America/New_York")
BARS = [["2026-12-17", 12.47, 12.75, 12.33, 12.68, 462500],
        ["2026-12-18", 12.71, 13.0, 12.52, 12.83, 1266100],
        ["2026-12-21", 16.98, 17.12, 16.92, 16.93, 11480600]]
PREMARKET_NOW = dt.datetime(2026, 12, 22, 9, 4, tzinfo=ET)


class Basis(unittest.TestCase):
    def test_live_price_is_measured_against_the_last_completed_session(self):
        b = session_px.basis(16.96, BARS, PREMARKET_NOW)
        self.assertEqual(b["pxSession"], "2026-12-22")
        self.assertEqual(b["chgRef"], "2026-12-21")
        self.assertAlmostEqual(b["chg"], 0.1772, places=3)

    def test_a_price_that_is_the_last_close_belongs_to_that_session(self):
        b = session_px.basis(16.93, BARS, PREMARKET_NOW)
        self.assertEqual(b["pxSession"], "2026-12-21")
        self.assertEqual(b["chgRef"], "2026-12-18")
        self.assertIsNone(b["chg"], "تغيّر جلسة مقفولة ما بيتحسبش في التحليل")

    def test_last_completed_session_before_the_close_is_yesterday(self):
        self.assertEqual(session_px.last_completed_session(PREMARKET_NOW).isoformat(), "2026-12-21")


class Violations(unittest.TestCase):
    def payload(self, **row):
        base = {"ticker": "CARS", "price": 16.96, "changePct": 32.19}
        base.update(row)
        return {"session": "premarket", "preopenUpdated": 1, "stocks": [base]}

    def test_the_cars_case_is_a_violation(self):
        v = session_px.violations(self.payload(pxSession="2026-12-22", chgRef="2026-12-18"), PREMARKET_NOW)
        self.assertEqual(len(v), 1)
        self.assertIn("18", v[0][1])

    def test_a_row_without_sessions_is_caught_by_missing_sessions(self):
        self.assertEqual(session_px.violations(self.payload(), PREMARKET_NOW), [])
        self.assertEqual(len(session_px.missing_sessions(self.payload())), 1)

    def test_the_fixed_row_passes(self):
        v = session_px.violations(self.payload(price=16.96, changePct=0.1772,
                                              pxSession="2026-12-22", chgRef="2026-12-21"), PREMARKET_NOW)
        self.assertEqual(v, [])


class TheGateRefusesIt(unittest.TestCase):
    """البوابة نفسها: الملف المنشور بيتفحص، مش الكود."""

    def check(self, rows, **top):
        j = {"generated_at": "2026-12-22T14:04:09Z", "rulesVersion": 2, "asOf": "x", "session": "premarket"}
        j.update(top)
        j["stocks"] = rows
        fails, warns, stats = verify_page.check_file("data/api/scan_preopen.json", j, expected=True)
        return [f for f in fails if f.get("field") == "session"]

    def test_change_against_an_older_close_blocks_the_publish(self):
        rows = [{"ticker": "CARS", "price": 16.96, "changePct": 32.19,
                 "pxSession": "2026-12-22", "chgRef": "2026-12-18"}]
        f = self.check(rows, preopenUpdated=1)
        self.assertTrue(f, "البوابة لازم ترفض صف سعره من جلسة وتغيّره على إقفال أقدم")
        self.assertEqual(f[0]["card"], "CARS")

    def test_premarket_label_with_no_refreshed_row_blocks_the_publish(self):
        rows = [{"ticker": "CARS", "price": 16.93, "changePct": 31.96,
                 "pxSession": "2026-12-21", "chgRef": "2026-12-18"}]
        f = self.check(rows, preopenUpdated=0)
        self.assertTrue(f, "ملف بيقول ما قبل الافتتاح ومفيش صف اتحدّث = عنوان غلط")

    def test_last_session_label_is_accepted(self):
        rows = [{"ticker": "CARS", "price": 16.93, "changePct": 31.96,
                 "pxSession": "2026-12-21", "chgRef": "2026-12-18"}]
        f = self.check(rows, session="last_session", preopenUpdated=0)
        self.assertEqual(f, [])

class HalfDay(unittest.TestCase):
    """24 ديسمبر 2026 بيقفل 13:00 نيويورك: اللوحة ما تقولش «السوق مفتوح» بعدها"""
    def test_half_day_closes_at_one(self):
        import us_screener
        for day, hm, want in (((2026, 12, 24), (12, 59), "open"), ((2026, 12, 24), (13, 21), "closed"),
                              ((2026, 12, 23), (13, 21), "open"), ((2026, 12, 23), (16, 0), "closed")):
            self.assertEqual(us_screener.session_state(dt.datetime(*day, *hm))[0], want, (day, hm))


if __name__ == "__main__":
    unittest.main()
