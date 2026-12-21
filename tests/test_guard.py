# -*- coding: utf-8 -*-
"""قرار النشر: آخر main + ممنوع النزول لنسخة أقدم من الحية."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from ci.guard import decide  # noqa: E402


class PublishGuard(unittest.TestCase):
    def test_latest_commit_publishes(self):
        self.assertEqual(decide("abc1234", "abc1234", "abc1234", None), (True, ""))

    def test_newer_than_live_publishes(self):
        self.assertEqual(decide("abc1234", "old1234", "abc1234", "behind"), (True, ""))

    def test_older_than_live_blocked(self):
        ok, why = decide("old1234", "abc1234", "old1234", "ahead")
        self.assertFalse(ok)
        self.assertIn("أقدم", why)

    def test_not_latest_main_blocked(self):
        ok, why = decide("old1234", "old1234", "new9999", None)
        self.assertFalse(ok)
        self.assertIn("main", why)

    def test_unknown_compare_fails_closed(self):
        ok, _why = decide("abc1234", "old1234", "abc1234", None)
        self.assertFalse(ok)

    def test_diverged_blocked(self):
        self.assertFalse(decide("abc1234", "old1234", "abc1234", "diverged")[0])


if __name__ == "__main__":
    unittest.main()
