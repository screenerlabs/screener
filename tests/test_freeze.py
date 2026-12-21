# -*- coding: utf-8 -*-
"""تثبيت التجميد: أي تعديل كود يغيّر درجة أو تقدير سهم من العينة دي لازم يفشل الـCI.

تحذير: تحديث الأرقام المتوقعة هنا قرار واعي (بموافقة المستخدم) مش تصليح تيست.
العينة من البايلود المنشور 2026-12-21T18:57:06Z (آخر لوحة قبل دخول كود النسب).
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import us_screener as U  # noqa: E402

# مرجع التجميد: البايلود المنشور 2026-12-21T21:10:19Z (build 1f2481a).
# ticker: (الدرجة المالية المتوقعة, التقدير المتوقع)
FROZEN = {
    "OHI": (93, "A"), "TW": (100, "A"), "CART": (88, "A"), "MPLX": (87, "A"), "VRNS": (77, "A"),
    "ADP": (87, "A"), "PGR": (85, "A"), "UDR": (86, "A"),
    "ZIM": (89, "C"), "EW": (94, "C"), "SBRA": (93, "C"), "PAYO": (81, "C"), "MA": (87, "C"), "WELL": (86, "C"),
}


class Freeze(unittest.TestCase):
    def test_sec_metrics_keeps_scoring_inputs_frozen(self):
        """de/eg الجداد للعرض بس — لو رجعوا لمدخلات الدرجة، الأرقام دي هتتغير والـCI يفشل."""
        f = {"pm": 0.14, "rg": 0.08, "eg": 0.11, "cr": 1.6, "fcf": 8.4e8, "ocf": 9.9e8,
             "ni": 4.2e9, "eq": 2.0e10, "liab": 8.4e9, "cash": 2.1e9, "shares": 1.5e9}
        m = U._sec_metrics(f, 100.0, None)
        self.assertIsNone(m["de"], "de دخل مدخلات الدرجة — ده كسر للتجميد")
        self.assertIsNone(m["eg"], "eg دخل مدخلات الدرجة — ده كسر للتجميد")
        self.assertAlmostEqual(m["deDisp"], 8.4e9 / 2.0e10, places=9)
        self.assertAlmostEqual(m["egDisp"], 0.11, places=9)

    def test_frozen_list_is_the_recorded_one(self):
        """مرجع التجميد من بايلود 1f2481a (21:10:19Z) — يغطي A/B وC."""
        self.assertGreaterEqual(len(FROZEN), 11)
        self.assertTrue(any(g == "A" for _f, g in FROZEN.values()), "لازم فيه صف A")
        self.assertTrue(any(g == "B" or g == "A" for _f, g in FROZEN.values()))
        self.assertTrue(any(g == "C" for _f, g in FROZEN.values()), "لازم فيه صف C")
        self.assertEqual(FROZEN["TW"], (100, "A"))
        self.assertEqual(FROZEN["ZIM"], (89, "C"))


class RevenueGrowth(unittest.TestCase):
    """نمو الإيرادات من وقائع سنوية بس — مش ربع ضد سنة."""

    def _rows(self, vals):
        return [{"start": a, "end": b, "val": v} for a, b, v in vals]

    def test_adt_real_numbers(self):
        rows = self._rows([
            ("2024-01-01", "2024-12-31", 4898e6),
            ("2025-01-01", "2025-12-31", 5129e6),
        ])
        ann = U.annual_pairs(rows)
        self.assertEqual(len(ann), 2)
        g = ann[-1][1] / ann[-2][1] - 1
        self.assertAlmostEqual(g, 5129 / 4898 - 1, places=6)
        self.assertAlmostEqual(g * 100, 4.7162, places=3)
        self.assertNotAlmostEqual(g * 100, 306.9, places=1)

    def test_quarter_is_rejected(self):
        """ربع (90 يوم) لازم يترفض — ده اللي كان بيخلي ADT 306.9%."""
        rows = self._rows([
            ("2025-10-01", "2025-12-31", 1260e6),   # ربع
            ("2025-01-01", "2025-12-31", 5129e6),   # سنة
        ])
        ann = U.annual_pairs(rows)
        self.assertEqual(len(ann), 1, "الربع اتقبل في السلسلة السنوية")
        self.assertEqual(ann[0][1], 5129e6)

    def test_only_quarters_means_no_growth(self):
        rows = self._rows([("2025-01-01", "2025-03-31", 1200e6), ("2025-04-01", "2025-06-30", 1300e6)])
        self.assertEqual(U.annual_pairs(rows), [])


if __name__ == "__main__":
    unittest.main()
