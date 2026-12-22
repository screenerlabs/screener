#!/usr/bin/env python3
"""بوابة الحقول المالية في مصر: تفرّق بين تلات حالات، مش اتنين.

1) المصدر رد فعلًا والحقل نفسه null  → الصف مقبول (المصدر بيقول مفيش بيانات).
2) المصدر رد بس الرد فاضي خالص      → ممنوع (ده اللي حصل النهارده وشكله طبيعي).
3) الطلب فشل / اتخنق / timeout      → ممنوع.
والأمريكي زي ما هو: أي صف A/B من غير حقول مالية ممنوع.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import publish_check  # noqa: E402


def row(fetch, ticker="CCAP", grade="A", fundamentals=None):
    r = {"ticker": ticker, "grade": grade, "price": 5.0, "finFetch": fetch}
    if fundamentals is not None:
        r["fundamentals"] = fundamentals
    return r


class EgyptianFinancialGate(unittest.TestCase):
    def test_source_answered_with_null_is_accepted(self):
        gaps = publish_check.fin_gaps([row("ok-null")], "EGX")
        self.assertEqual(gaps, [], "المصدر رد وقال مفيش — المفروض يتقبل في مصر")

    def test_source_answered_with_nulls_and_keys_present_is_accepted(self):
        gaps = publish_check.fin_gaps([row("ok-null", fundamentals={k: None for k in publish_check.CARD_FIN_KEYS})], "EGX")
        self.assertEqual(gaps, [])

    def test_empty_response_is_blocked(self):
        gaps = publish_check.fin_gaps([row("empty")], "EGX")
        self.assertEqual(len(gaps), 1)
        self.assertIn("المصدر رد فاضي", gaps[0])

    def test_failed_request_is_blocked(self):
        gaps = publish_check.fin_gaps([row("error")], "EGX")
        self.assertEqual(len(gaps), 1)
        self.assertIn("الطلب فشل", gaps[0])

    def test_missing_fetch_status_is_blocked(self):
        gaps = publish_check.fin_gaps([row(None)], "EGX")
        self.assertEqual(len(gaps), 1, "صف من غير حالة جلب مش معروف — ممنوع")

    def test_ungraded_row_publishes(self):
        """سهم من غير حقول مالية: يتنشر بالسعر والشموع، وتقديره null — مش يوقف النشر كله."""
        gaps = publish_check.fin_gaps([row("empty", grade=None)], "EGX")
        self.assertEqual(gaps, [], "صف من غير تقدير المفروض يتنشر مش يمنع النشر")

    def test_us_is_unchanged(self):
        gaps = publish_check.fin_gaps([row("ok-null", ticker="AAPL")], "US")
        self.assertEqual(len(gaps), 1, "الأمريكي: صف A من غير حقول مالية يفضل ممنوع")
        gaps2 = publish_check.fin_gaps([row("ok", ticker="AAPL", fundamentals={k: 1 for k in publish_check.CARD_FIN_KEYS})], "US")
        self.assertEqual(gaps2, [])


if __name__ == "__main__":
    unittest.main()
