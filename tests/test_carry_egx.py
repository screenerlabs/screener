#!/usr/bin/env python3
"""شموع المصري ما تتمسحش من الموقع لو تشغيل بدأ من غير النسخة السابقة، وقايمة تشغيلات فاضية بتتسأل تاني."""
import functools
import http.server
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


class CarryCharts(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.live, self.site = os.path.join(t.name, "live"), os.path.join(t.name, "site")
        os.makedirs(self.live)
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=self.live))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        self.url = "http://127.0.0.1:%d/" % srv.server_port
        self.write(self.site, "scan.json", {"stocks": [{"ticker": "ELEC"}, {"ticker": "OIH"}]})
        self.write(self.site, "others.json", {"stocks": [{"ticker": "COMI"}]})

    def write(self, root, rel, obj):
        p = os.path.join(root, "data", "api", "egx", rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as f:
            json.dump(obj, f)

    def tech(self, t):
        with open(os.path.join(self.site, "data", "api", "egx", "tech", t + ".json")) as f:
            return json.load(f)

    def run_it(self):
        env = {**os.environ, "NO_PROXY": "127.0.0.1", "no_proxy": "127.0.0.1"}
        r = subprocess.run([sys.executable, os.path.join(HERE, "ci", "carry_egx_charts.py"), "--site", self.site, "--live", self.url],
                           capture_output=True, text=True, env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def test_a_site_built_from_nothing_gets_its_candles_back(self):
        for t in ("ELEC", "OIH", "COMI"):
            self.write(self.live, "tech/%s.json" % t, {"bars": [[t, 1, 1, 1, 1]]})
        self.run_it()
        for t in ("ELEC", "OIH", "COMI"):
            self.assertEqual(self.tech(t)["bars"][0][0], t)

    def test_this_runs_own_file_is_not_replaced(self):
        self.write(self.site, "tech/ELEC.json", {"bars": [["new"]]})
        self.write(self.live, "tech/ELEC.json", {"bars": [["old"]]})
        self.run_it()
        self.assertEqual(self.tech("ELEC")["bars"], [["new"]])

    def test_nothing_on_live_warns_and_leaves_no_empty_folder(self):
        self.assertIn("::warning::3 ", self.run_it())
        self.assertFalse(os.path.exists(os.path.join(self.site, "data", "api", "egx", "tech")))


class SiteRuns(unittest.TestCase):
    def runs(self, gh, tries="3"):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "gh")
            with open(p, "w") as f:
                f.write("#!/usr/bin/env bash\nN=%s/n; echo x >> $N; C=$(wc -l < $N)\n%s\n" % (d, gh))
            os.chmod(p, 0o755)
            r = subprocess.run(["bash", os.path.join(HERE, "ci", "last_site_runs.sh"), "3"], capture_output=True, text=True,
                               env={**os.environ, "PATH": d + ":" + os.environ["PATH"], "GITHUB_REPOSITORY": "o/r",
                                    "SITE_RUNS_WAIT": "0", "SITE_RUNS_TRIES": tries})
            self.assertEqual(r.returncode, 0, r.stderr)
            return r.stdout.split()

    GOOD = 'case "$2" in *egx.yml*) echo "2026-12-30T12:47:45Z 5";; *) echo "2026-12-30T15:08:35Z 7"; echo "2026-12-30T12:29:32Z 4";; esac'

    def test_newest_first_across_both_markets(self):
        self.assertEqual(self.runs(self.GOOD), ["7", "5", "4"])

    def test_an_empty_answer_is_asked_again(self):
        self.assertEqual(self.runs('[ "$C" -le 2 ] && exit 0\n' + self.GOOD), ["7", "5", "4"])

    def test_one_market_down_still_returns_the_other(self):
        self.assertEqual(self.runs('case "$2" in *egx.yml*) exit 1;; *) echo "2026-12-30T15:08:35Z 7";; esac'), ["7"])

    def test_always_empty_gives_nothing(self):
        self.assertEqual(self.runs("exit 0"), [])


if __name__ == "__main__":
    unittest.main()
