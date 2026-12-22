"""مؤشر النسخة وصفحة التحويل: ما ينفعش تلفّ في حلقة ولا تشاور على نسخة مش مكتملة."""
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "ci"))


def run_pointer(site):
    return subprocess.run([sys.executable, os.path.join(ROOT, "ci", "version_pointer.py"), "--site", site],
                          capture_output=True, text=True, cwd=ROOT)


class VersionPointer(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.site = self.d

    def write(self, rel, text):
        p = os.path.join(self.site, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True) if os.path.dirname(p) else None
        with open(p, "w", encoding="utf-8") as f:
            f.write(text)
        return p

    def test_fails_when_the_build_index_is_a_redirect_stub(self):
        self.write("build.txt", "abc1234\n")
        self.write("abc1234/index.html", "<html>النسخة دي قديمة</html>")
        r = run_pointer(self.site)
        self.assertNotEqual(r.returncode, 0, r.stdout)
        self.assertIn("مش صفحة كاملة", r.stdout)

    def test_fails_when_the_build_dir_is_missing(self):
        self.write("build.txt", "abc1234\n")
        r = run_pointer(self.site)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("مفيهوش index.html", r.stdout)

    def test_rewrites_a_pointer_that_names_another_build(self):
        self.write("build.txt", "abc1234\n")
        self.write("abc1234/index.html", "<html>" + "x" * 30000 + "</html>")
        self.write("version.json", json.dumps({"v": "zzz9999", "stocks": 12}))
        r = run_pointer(self.site)
        self.assertEqual(r.returncode, 0, r.stdout)
        v = json.load(open(os.path.join(self.site, "version.json"), encoding="utf-8"))
        self.assertEqual(v["v"], "abc1234")
        self.assertEqual(v["stocks"], 12, "باقي الحقول ما تتلمسش")

    def test_ok_when_pointer_already_matches(self):
        self.write("build.txt", "abc1234\n")
        self.write("abc1234/index.html", "<html>" + "x" * 30000 + "</html>")
        self.write("version.json", json.dumps({"v": "abc1234"}))
        r = run_pointer(self.site)
        self.assertEqual(r.returncode, 0, r.stdout)


class RedirectPageNeverLoops(unittest.TestCase):
    """السلوك نفسه بيتجرب في متصفح (ci/session_smoke.mjs)؛ هنا القواعد اللي مايرجعش عنها."""

    def setUp(self):
        self.src = open(os.path.join(ROOT, "build_shell.py"), encoding="utf-8").read()

    def test_it_checks_the_whole_target_page_arrived_before_redirecting(self):
        self.assertIn('h.indexOf("bh-build-complete:" + v) < 0', self.src)

    def test_meta_refresh_only_without_javascript(self):
        """meta refresh بصفر ثانية كان بيسبق فحص version.json، فالفحص ما كانش بيلحق يمنع اللفة."""
        self.assertEqual(self.src.count('http-equiv="refresh"'), 1)
        self.assertIn('<noscript><meta http-equiv="refresh"', self.src)

    def test_old_builds_never_bounce_to_the_root(self):
        self.assertNotIn("url=../", self.src)


if __name__ == "__main__":
    unittest.main()
