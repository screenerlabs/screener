#!/usr/bin/env python3
"""آخر نسخة سليمة: بتتحفظ، وبتكمّل الملف الناقص، وما بتستبدلش ملف جديد سليم."""
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class LastGood(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.site = os.path.join(self.tmp, "site")
        os.makedirs(os.path.join(self.site, "data", "api", "egx"), exist_ok=True)
        self._cwd = os.getcwd()

    def tearDown(self):
        os.chdir(self._cwd)

    def run_script(self, mode):
        return subprocess.run([sys.executable, os.path.join(HERE, "ci", "last_good.py"), mode, "--site", self.site],
                              cwd=self.tmp, capture_output=True, text=True)

    def write(self, rel, obj):
        p = os.path.join(self.site, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        json.dump(obj, open(p, "w"))

    def test_save_then_restore_a_missing_file(self):
        self.write("data/api/scan.json", {"asOf": "2026-12-22 12:10", "stocks": [1, 2]})
        self.write("data/api/egx/scan.json", {"asOf": "2026-12-22 12:10", "stocks": [1]})
        self.assertEqual(self.run_script("--save").returncode, 0)
        os.remove(os.path.join(self.site, "data/api/scan.json"))
        os.remove(os.path.join(self.site, "data/api/egx/scan.json"))
        r = self.run_script("--restore")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(os.path.exists(os.path.join(self.site, "data/api/scan.json")))
        self.assertTrue(os.path.exists(os.path.join(self.site, "data/api/egx/scan.json")))
        self.assertEqual(json.load(open(os.path.join(self.site, "data/api/scan.json")))["stocks"], [1, 2])

    def test_a_fresh_valid_file_is_not_replaced(self):
        self.write("data/api/scan.json", {"asOf": "old", "stocks": [1]})
        self.run_script("--save")
        self.write("data/api/scan.json", {"asOf": "new", "stocks": [9]})
        self.run_script("--restore")
        self.assertEqual(json.load(open(os.path.join(self.site, "data/api/scan.json")))["asOf"], "new")

    def test_a_corrupt_file_is_replaced_by_the_last_good_one(self):
        self.write("data/api/news.json", {"items": ["a"]})
        self.run_script("--save")
        open(os.path.join(self.site, "data/api/news.json"), "w").write("{not json")
        self.run_script("--restore")
        self.assertEqual(json.load(open(os.path.join(self.site, "data/api/news.json")))["items"], ["a"])

    def test_save_skips_a_file_that_is_not_valid_json(self):
        open(os.path.join(self.site, "data/api/scan.json"), "w").write("{broken")
        r = self.run_script("--save")
        self.assertEqual(r.returncode, 0)
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "data", "last-good", "scan.json")))


if __name__ == "__main__":
    unittest.main()
