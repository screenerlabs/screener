# -*- coding: utf-8 -*-
"""بوابة النشر: صف A/B من غير حقل مالي بيظهر على الكارت يمنع النشر."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import publish_check as pc  # noqa: E402


def _row(ticker="AAA", grade="A", **over):
    f = {k: 1.0 for k in pc.CARD_FIN_KEYS}
    f.update(over)
    return {"ticker": ticker, "grade": grade, "price": 10.0, "fundamentals": f}


class CardFinGate(unittest.TestCase):
    def test_complete_row_passes(self):
        self.assertEqual(pc.fin_gaps([_row()]), [])

    def test_null_value_is_allowed(self):
        # المصدر ماعندهوش الرقم (بنك من غير current ratio) — الحقل موجود بقيمة null
        self.assertEqual(pc.fin_gaps([_row(pe=None, currentRatio=None)]), [])

    def test_missing_key_blocks(self):
        r = _row()
        del r["fundamentals"]["pe"]
        self.assertEqual(pc.fin_gaps([r]), ["AAA(pe)"])

    def test_missing_several_lists_all(self):
        r = _row()
        del r["fundamentals"]["pb"]
        del r["fundamentals"]["roe"]
        self.assertEqual(pc.fin_gaps([r]), ["AAA(pb,roe)"])

    def test_no_fundamentals_blocks(self):
        r = {"ticker": "BBB", "grade": "B", "price": 5.0}
        self.assertEqual(pc.fin_gaps([r]), ["BBB(كل الحقول المالية مش موجودة)"])

    def test_c_grade_is_not_gated(self):
        r = _row(grade="C"); del r["fundamentals"]
        self.assertEqual(pc.fin_gaps([r]), [])


if __name__ == "__main__":
    unittest.main()
