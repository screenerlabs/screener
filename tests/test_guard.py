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

    def test_data_only_commit_since_run_publishes(self):
        ok, _ = decide("abc1234", "old1234", "new9999", "behind", ["data/news.json"])
        self.assertTrue(ok)

    def test_data_folder_nested_publishes(self):
        self.assertTrue(decide("abc1234", "abc1234", "new9999", None, ["data/api/scan.json"])[0])

    def test_code_file_blocks(self):
        for f in ("us_screener.py", "site_index.html", "ci/guard.py", ".github/workflows/screener.yml", "publish_check.py"):
            ok, why = decide("abc1234", "abc1234", "new9999", None, [f])
            self.assertFalse(ok, f)
            self.assertIn(f, why)

    def test_truncated_file_list_blocks(self):
        files = ["data/f%d.json" % i for i in range(300)]
        ok, why = decide("abc1234", "abc1234", "new9999", None, files)
        self.assertFalse(ok, "قايمة 300 ملف لازم توقف النشر حتى لو كلها في data/")
        self.assertIn("ناقصة", why)

    def test_unknown_files_block(self):
        self.assertFalse(decide("abc1234", "abc1234", "new9999", None, None)[0])
        self.assertFalse(decide("abc1234", "abc1234", "new9999", None, [])[0])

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


class PublishGuardApiFailure(unittest.TestCase):
    """لو GitHub API وقع، النشر يقف والخطأ يبان — مش يعدّي."""

    def _run(self, base):
        import subprocess
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "out.txt")
            env = dict(os.environ, GITHUB_REPOSITORY="screenerlabs/screener", GITHUB_OUTPUT=out,
                       GITHUB_SHA="abc1234", BH_API_BASE=base, BH_LIVE_VERSION="old1234")
            r = subprocess.run(["bash", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "ci", "no_rollback.sh")],
                               cwd=d, capture_output=True, text=True, env=env)
            return r, open(out).read() if os.path.exists(out) else ""

    def test_unreachable_api_blocks_with_message(self):
        r, out = self._run("http://127.0.0.1:9")
        self.assertEqual(r.returncode, 0)
        self.assertIn("publish=false", out)
        self.assertIn("::error::", r.stdout + r.stderr)

    def test_http_error_blocks_with_message(self):
        r, out = self._run("http://127.0.0.1:9/../")   # نفس الفشل: مفيش رد صالح
        self.assertIn("publish=false", out)
