"""اختبارات انحدار للإصلاحات الجذرية من تقرير الفحص (21 ديسمبر).

  python -m unittest discover -s tests -v

كل اختبار مربوط بسبب جذري: لو حد رجّع السلوك القديم، الاختبار ده بيفشل في الـCI قبل النشر.
"""
import datetime as dt
import glob
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "ci"))

import pandas as pd  # noqa: E402

import bh_yahoo  # noqa: E402
import egx_screener  # noqa: E402
import expect_keys  # noqa: E402
import inline_libs  # noqa: E402
import us_screener as us  # noqa: E402
import verify_page  # noqa: E402


def frame(closes, spread=1.0):
    return pd.DataFrame({"Open": closes, "High": [c + spread for c in closes],
                         "Low": [c - spread for c in closes], "Close": closes})


class PublishedFilesAreStamped(unittest.TestCase):
    """العيب 21: ملف ما قبل الفتح اتنشر من غير generated_at، فحاجز النشر ما قدرش يحكم عليه."""

    def test_write_json_stamps_every_dict(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "a", "x.json")
            us.write_json(p, {"asOf": "2026-12-21 09:27 ET", "stocks": []})
            j = json.load(open(p))
            self.assertRegex(j["generated_at"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")

    def test_write_json_keeps_the_producer_stamp(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "x.json")
            us.write_json(p, {"generated_at": "2026-12-21T14:27:00Z", "stocks": []})
            self.assertEqual(json.load(open(p))["generated_at"], "2026-12-21T14:27:00Z")

    def test_a_premarket_scan_never_writes_the_preopen_file_from_board_prices(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "scan.json")
            json.dump({"asOf": "2026-12-20 16:00 ET — closed", "stocks": [{}] * 300}, open(p, "w"))
            self.assertFalse(us.publish_json(p, {"asOf": "2026-12-21 08:00 ET — ما قبل الافتتاح", "stocks": [{}] * 300}, board=True))
            self.assertEqual(os.listdir(d), ["scan.json"])

    def test_preopen_is_in_the_manifest_but_does_not_block_a_deploy(self):
        man = json.load(open(os.path.join(ROOT, "bh-data-manifest.json")))
        pre = [f for f in man["files"] if f["file"] == "data/api/scan_preopen.json"]
        self.assertEqual(len(pre), 1)
        self.assertIs(pre[0].get("required"), False)


class LevelsFilteredAtTheSource(unittest.TestCase):
    """العيب 13: المقاومة اللي جوه الضوضاء كانت بتتشال وقت العرض بس، والملف المنشور لسه فيه المستويات القريبة."""

    def test_near_resistance_is_not_published(self):
        # قمة عند 100.02 (0.02% فوق السعر) وقمة بعيدة عند 110
        closes = [90 + (i % 7) for i in range(60)]
        closes[20] = 100.02
        closes[40] = 110
        df = frame(closes, spread=0.5)
        sup, res = us.support_resistance(df, 100.0, 3, 0.002, 5)
        self.assertTrue(res, "the far level is still there")
        for p, _c in res:
            self.assertGreaterEqual(p, 100.0 * 1.005, "resistance inside 0.5%% of the price: %s" % p)
            self.assertGreaterEqual(p - 100.0, us.frame_atr(df) - 1e-9, "resistance inside 1 ATR: %s" % p)

    def test_frame_atr_matches_wilder(self):
        df = frame([10, 11, 12, 11, 10, 11, 12, 13, 12, 11, 12, 13, 14, 13, 12, 13], spread=0.5)
        # كل شمعة مداها 1 والإقفال بيتحرك 1، فالـTR = 1.5 في كل شمعة
        self.assertAlmostEqual(us.frame_atr(df), 1.5, places=6)


class OneStopRuleForBothMarkets(unittest.TestCase):
    """العيب «مصر بتتفحص بقواعدها هي»: الستوب المصري كان max(price-2ATR, 0.98·price) = سقف 2%، مش أرضية."""

    def test_floor_not_cap(self):
        # ATR كبير: 2 ATR = 6% أكبر من 2%، فالستوب لازم يبعد 6%، مش 2%
        plan = egx_screener.egx_plan({"price": 100, "tech": {"atr": 3}, "levels": {"dR": [[115, 2]]}})
        self.assertEqual(plan["stop"], 94.0)
        self.assertEqual(plan["rr"], 2.5)

    def test_floor_applies_when_atr_is_small(self):
        plan = egx_screener.egx_plan({"price": 100, "tech": {"atr": 0.5}, "levels": {"dR": [[104.5, 2]]}})
        self.assertEqual(plan["stop"], 98.0)

    def test_egx_shares_are_whole(self):
        plan = egx_screener.egx_plan({"price": 13.67, "tech": {"atr": 0.49}, "levels": {"dR": [[15.77, 2]]}})
        self.assertEqual(plan["size"]["shares"], 1828)
        self.assertLessEqual(plan["size"]["value"], 25000)

    def test_same_function_as_us(self):
        self.assertEqual(us.stop_distance(100, 3), 6)
        self.assertEqual(us.stop_distance(100, 0.5), 2)


class AveragesForEveryRow(unittest.TestCase):
    """المتوسطات كانت منشورة لـ412 من 1200 صف بس (الأسهم بين 1 و20 دولار)."""

    def test_daily_sma_from_any_bars(self):
        bars = [["2026-01-%02d" % (i % 28 + 1), 0, 0, 0, float(i), 0] for i in range(1, 61)]
        s = us.daily_sma(bars)
        self.assertEqual(s["close"], 60.0)
        self.assertEqual(s["sma20"], 50.5)
        self.assertEqual(s["sma50"], 35.5)
        self.assertIsNone(us.daily_sma(bars[:10]))

    def test_rank_pool_sets_sma_for_every_row_not_only_1_to_20(self):
        src = open(os.path.join(ROOT, "us_screener.py"), encoding="utf-8").read()
        i = src.index('r["_sma"] = daily_sma(st.get("bars"))')
        block = src[src.rindex("\n", 0, i - 200):i]
        self.assertNotIn("<= 20:\n        r[\"_sma\"]", block)


def board(rows, **kw):
    return {"generated_at": "2026-12-21T18:00:00Z", "stocks": rows, **kw}


def row(t="X", price=100.0, atr=3.0, stop=94.0, target=115.0, rr=2.5, grade="A", fin=80, dR=None):
    return {"ticker": t, "price": price, "atr": atr, "grade": grade, "fin": fin,
            "plan": {"entry": price, "stop": stop, "target": target, "rr": rr},
            "levels": {"dS": [[90, 2]], "dR": dR if dR is not None else [[target, 2]]}}


class OneGateForBothMarkets(unittest.TestCase):
    def run_gate(self, rel, j, expected=False):
        f, w, _ = verify_page.check_file(rel, j, expected=expected)
        return f, w

    def test_good_plan_passes_on_both(self):
        for rel in ("data/api/scan.json", "data/api/egx/scan.json"):
            f, _w = self.run_gate(rel, board([row()], rulesVersion=2))
            self.assertEqual(f, [], rel)

    def test_egx_capped_stop_blocks_when_the_file_declares_v2(self):
        bad = row(stop=98.0, rr=8.5, target=117)           # ستوب 2% مع إن 2 ATR = 6%
        f, _ = self.run_gate("data/api/egx/scan.json", board([bad], rulesVersion=2))
        self.assertTrue(any(x["field"] == "stop" for x in f))

    def test_old_egx_file_carried_by_a_us_deploy_only_warns(self):
        bad = row(stop=98.0, rr=8.5, target=117)
        f, w = self.run_gate("data/api/egx/scan.json", board([bad]))
        self.assertEqual(f, [])
        self.assertTrue(any(x["field"] == "stop" for x in w))

    def test_us_stop_rule_still_blocks_without_a_version(self):
        f, _ = self.run_gate("data/api/scan.json", board([row(stop=98.0, rr=8.5, target=117)]))
        self.assertTrue(any(x["field"] == "stop" for x in f))

    def test_low_rr_blocks_on_both(self):
        for rel in ("data/api/scan.json", "data/api/egx/scan.json"):
            f, _ = self.run_gate(rel, board([row(target=105, rr=0.83)], rulesVersion=2))
            self.assertTrue(any(x["field"] == "rr" for x in f), rel)

    def test_near_resistance_blocks_on_every_row_not_only_plan_rows(self):
        r = row(dR=[[100.02, 3], [115, 2]])
        r["plan"] = None
        f, _ = self.run_gate("data/api/scan.json", board([r], rulesVersion=2))
        self.assertTrue(any(x["field"] == "levels.dR" for x in f))

    def test_us_grade_a_without_fin_blocks(self):
        f, _ = self.run_gate("data/api/scan.json", board([row(fin=None)], rulesVersion=2))
        self.assertTrue(any(x["field"] == "grade" for x in f))

    def test_missing_stamp_blocks_only_the_file_this_run_wrote(self):
        j = {"stocks": [row()], "rulesVersion": 2}
        f, _ = self.run_gate("data/api/scan_preopen.json", j, expected=True)
        self.assertTrue(any(x["field"] == "generated_at" for x in f))
        f, w = self.run_gate("data/api/scan_preopen.json", j, expected=False)
        self.assertEqual(f, [])
        self.assertTrue(any(x["field"] == "generated_at" for x in w))

    def test_cli_writes_verify_json_and_fails(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "data", "api", "egx"))
            json.dump(board([row(target=105, rr=0.83)], rulesVersion=2), open(os.path.join(d, "data/api/egx/scan.json"), "w"))
            rc = verify_page.main(["--site", d, "--manifest", os.path.join(ROOT, "bh-data-manifest.json")])
            self.assertEqual(rc, 1)
            self.assertFalse(json.load(open(os.path.join(d, "data/api/verify.json")))["ok"])


class ExpectedKeysFromTheManifest(unittest.TestCase):
    """الحاجز بقى --strict، فلازم التوقع يبقى صح: الفحص السريع ما بيكتبش اللوحة، وما قبل الفتح بيكتب الملف الجانبي."""
    man = json.load(open(os.path.join(ROOT, "bh-data-manifest.json")))

    def keys(self, wf, mode, iso):
        return expect_keys.expected(self.man, wf, mode, dt.datetime.fromisoformat(iso))

    def test_full_run_in_session_expects_the_board(self):
        self.assertEqual(self.keys("screener.yml", "full", "2026-12-21T16:00:00+00:00"), ["us_board"])

    def test_quick_run_expects_nothing(self):
        self.assertEqual(self.keys("screener.yml", "quick", "2026-12-21T16:00:00+00:00"), [])

    def test_premarket_full_run_expects_the_preopen_file(self):
        self.assertEqual(self.keys("screener.yml", "full", "2026-12-21T12:30:00+00:00"), ["us_preopen"])

    def test_egx_in_session(self):
        self.assertEqual(self.keys("egx.yml", "full", "2026-12-21T09:00:00+00:00"), ["egx_board"])

    def test_holiday(self):
        self.assertEqual(self.keys("screener.yml", "full", "2026-12-25T16:00:00+00:00"), [])

    def test_watchdog_cron_covers_every_window(self):
        wd = open(os.path.join(ROOT, ".github/workflows/bh-watchdog.yml")).read()
        self.assertIn("'3-59/10 9-21 * * 1-5'", wd)   # 05:10 ET صيفي = 09:10 UTC، 16:30 ET شتوي = 21:30 UTC


class OneRulesLibrary(unittest.TestCase):
    """bh-rules.js وbh-adv.js وbh-day.js كانوا منسوخين جوه site_index.html — وbh-day المنسوخة كانت أقدم من الملف."""

    def test_page_sources_hold_no_hand_copy(self):
        for f in ("site_index.html", "site_preview.html"):
            self.assertEqual(inline_libs.check_source(open(os.path.join(ROOT, f), encoding="utf-8").read()), [], f)

    def test_build_inlines_the_exact_repo_files(self):
        html = open(os.path.join(ROOT, "site_index.html"), encoding="utf-8").read()
        out = inline_libs.inline(html, ROOT)
        self.assertEqual(inline_libs.check(out, ROOT), [])
        for name in ("bh-rules.js", "bh-adv.js", "bh-day.js"):
            self.assertIn(open(os.path.join(ROOT, name), encoding="utf-8").read().rstrip("\n"), out)

    def test_check_catches_a_drifted_copy(self):
        out = inline_libs.inline('<script src="bh-rules.js?v=x" data-inline></script>', ROOT)
        self.assertTrue(inline_libs.check(out.replace("gradeA: 0.9", "gradeA: 0.85"), ROOT))


class OnePublishPath(unittest.TestCase):
    def test_workflows_publish_only_through_prepare_site(self):
        r = subprocess.run([sys.executable, os.path.join(ROOT, "ci", "check_workflows.py")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_no_rollback_really_stops_the_publish(self):
        """النسخة القديمة كانت exit 0 وبس، والخطوات اللي بعدها كانت بتنشر عادي."""
        with tempfile.TemporaryDirectory() as d:
            g = lambda *a: subprocess.run(["git", "-C", d, *a], check=True, capture_output=True, text=True).stdout.strip()
            g("init", "-q")
            g("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "--allow-empty", "-m", "old")
            old = g("rev-parse", "HEAD")
            g("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "--allow-empty", "-m", "new")
            new = g("rev-parse", "HEAD")
            out = os.path.join(d, "out.txt")
            sh = os.path.join(ROOT, "ci", "no_rollback.sh")
            import threading
            from http.server import BaseHTTPRequestHandler, HTTPServer

            state = {"head": new[:7], "status": "ahead"}

            class H(BaseHTTPRequestHandler):
                def do_GET(self):
                    body = ({"sha": state["head"]} if self.path.endswith("/commits/main")
                            else {"status": state["status"], "files": [{"filename": "data/news.json"}]})
                    raw = json.dumps(body).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(raw)))
                    self.end_headers()
                    self.wfile.write(raw)

                def log_message(self, *a):
                    pass

            srv = HTTPServer(("127.0.0.1", 0), H)
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            base = "http://127.0.0.1:%d" % srv.server_port
            try:
                env = dict(os.environ, GITHUB_REPOSITORY="o/r", GITHUB_OUTPUT=out, BH_API_BASE=base)
                subprocess.run(["bash", sh], cwd=d, check=True, capture_output=True,
                               env=dict(env, GITHUB_SHA=old, BH_LIVE_VERSION=new[:7]))
                self.assertIn("publish=false", open(out).read())
                os.remove(out)
                state["status"] = "behind"
                subprocess.run(["bash", sh], cwd=d, check=True, capture_output=True,
                               env=dict(env, GITHUB_SHA=new, BH_LIVE_VERSION=old[:7]))
                self.assertIn("publish=true", open(out).read())
            finally:
                srv.shutdown()


class OneYahooPolicy(unittest.TestCase):
    def test_session_error_renews_before_the_retry(self):
        calls = []

        def fn():
            calls.append("call")
            if len(calls) == 1:
                raise Exception("401 Unauthorized: Invalid Crumb")
            return "ok"
        out = bh_yahoo.yf_retry(fn, tries=3, wait=0, log=lambda *_: None, sleep=lambda *_: None,
                                renew=lambda: calls.append("renew") or True)
        self.assertEqual(out, "ok")
        self.assertEqual(calls, ["call", "renew", "call"])

    def test_no_other_python_file_handles_the_crumb(self):
        for p in glob.glob(os.path.join(ROOT, "*.py")):
            if os.path.basename(p) == "bh_yahoo.py":
                continue
            src = open(p, encoding="utf-8").read()
            self.assertNotIn("_crumb", src, os.path.basename(p))
            self.assertNotIn("YfData", src, os.path.basename(p))


if __name__ == "__main__":
    unittest.main()
