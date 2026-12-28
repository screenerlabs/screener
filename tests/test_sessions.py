#!/usr/bin/env python3
"""كل رقم من جلسته، والبناء ما يتنشرش غير كامل. كل اختبار هنا بيفشل على كود 22 ديسمبر."""
import datetime as dt
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import bh_session as S  # noqa: E402
import egx_screener  # noqa: E402
import preopen_light as P  # noqa: E402
import us_screener as us  # noqa: E402
from ci import build_info, last_good, seal_build  # noqa: E402

at = lambda s: dt.datetime.fromisoformat(s)
PRE = at("2026-12-22T14:05:00+00:00")
CLOSE = at("2026-12-21T21:00:00+00:00").timestamp()


def board(n=30):
    rows = [{"ticker": "CARS", "price": 16.93, "changePct": 31.96, "volume": 1, "plan": {"stop": 1}, "levels": {}}]
    rows += [{"ticker": "T%02d" % i, "price": 10.0 + i, "changePct": 1.0 + i, "volume": 1} for i in range(n)]
    for r in rows:
        r.update(priceDate="2026-12-21", chgDate="2026-12-21")
    return {"asOf": "2026-12-21 16:00 ET", "session": "closed", "stocks": rows, "picks": [{"t": "CARS"}], "top5": [1],
            "dataSession": S.block("US", "2026-12-21", "closed", "2026-12-21T21:00:00Z", PRE)}


def fake_download(day, price):
    """yf.download وهمي: شموع 5 دقايق في يوم day، ويومية لحد 21 ديسمبر."""
    def dl(tickers, interval, period=None, **kw):
        out = {}
        for t in tickers:
            if interval == "5m":
                idx = pd.DatetimeIndex([day + " 08:55", day + " 09:00", day + " 09:35"], tz="America/New_York")
                c = [price(t) - .01, price(t), 999.0]
            else:
                idx, c = pd.DatetimeIndex(["2026-12-18", "2026-12-21"]), [12.83, 16.93 if t == "CARS" else 10.0]
            out[t] = pd.DataFrame({"High": c, "Low": c, "Close": c}, index=idx)
        return pd.concat(out, axis=1)
    return dl


class YahooSpan(unittest.TestCase):
    """24 ديسمبر: period=1d قبل الفتح رجّع شموع امبارح بس، فملف ما قبل الفتح وقف والنشر الأمريكي وقف معاه."""

    def test_before_the_open_today_is_asked_for_by_time(self):
        k = S.yf_span(dt.datetime(2026, 12, 24, 12, 17, tzinfo=dt.timezone.utc))
        self.assertEqual(k["start"].isoformat(), "2026-12-24T04:00:00-05:00")
        self.assertNotIn("period", k)
        self.assertEqual(S.yf_span(dt.datetime(2026, 12, 24, 12, 17, tzinfo=dt.timezone.utc), 5)["start"].date().isoformat(), "2026-12-18")

    def test_in_the_session_and_on_a_holiday_the_period_is_used(self):
        for t in (dt.datetime(2026, 12, 24, 15, 0, tzinfo=dt.timezone.utc), dt.datetime(2026, 12, 25, 12, 0, tzinfo=dt.timezone.utc)):
            self.assertEqual(S.yf_span(t), {"period": "1d"})


class Preopen(unittest.TestCase):
    def make(self, day="2026-12-22", now=PRE):
        b = board()
        q = P.fetch([r["ticker"] for r in b["stocks"]], now, fake_download(day, lambda t: 16.98 if t == "CARS" else 10.1), log=lambda *_: None)
        return b, P.build(b, q, now)

    def test_todays_price_with_todays_percent(self):
        _, (out, why) = self.make()
        c = out["stocks"][0]
        self.assertEqual((c["price"], round(c["changePct"], 2), c["prevClose"], c["prevCloseDate"]), (16.98, 0.30, 16.93, "2026-12-21"))
        self.assertEqual((c["priceDate"], c["chgDate"]), ("2026-12-22", "2026-12-22"))
        self.assertEqual(out["dataSession"]["date"], "2026-12-22")
        self.assertEqual(out["dataSession"]["priceTime"], "2026-12-22T14:00:00Z")   # آخر شمعة قبل الفتح، مش 09:35
        self.assertNotIn("plan", c)
        self.assertEqual((out["picks"], out["top5"]), ([], []))

    def test_yesterdays_bars_never_become_todays_file(self):
        _, (out, why) = self.make(day="2026-12-21")
        self.assertIsNone(out)
        self.assertIn("0 سهم", why)

    def test_name_without_a_premarket_trade_has_no_price(self):
        b = board()
        q = {r["ticker"]: {"price": 11.0, "at": "2026-12-22T14:00:00Z", "pmHigh": 11, "pmLow": 11} for r in b["stocks"][1:]}
        out, _ = P.build(b, q, PRE)
        c = out["stocks"][0]
        self.assertEqual((c["price"], c["changePct"], c["lastClose"], c["lastCloseDate"]), (None, None, 16.93, "2026-12-21"))

    def test_percent_is_refused_when_the_previous_close_is_from_an_older_board(self):
        b = board()
        for r in b["stocks"]:
            r["priceDate"] = "2026-12-18"
        q = {r["ticker"]: {"price": 11.0, "at": "2026-12-22T14:00:00Z", "pmHigh": 11, "pmLow": 11} for r in b["stocks"]}
        out, _ = P.build(b, q, PRE)
        self.assertTrue(all(r["changePct"] is None for r in out["stocks"]))

    def test_holiday_writes_nothing(self):
        self.assertIsNone(P.build(board(), {}, at("2026-12-25T14:05:00+00:00"))[0])

    def test_a_failed_fetch_leaves_the_old_file_alone(self):
        with tempfile.TemporaryDirectory() as d:
            def boom(*a, **k):
                raise RuntimeError("429")
            self.assertFalse(P.write(d, board(), PRE, boom, log=lambda *_: None))
            self.assertFalse(os.path.exists(os.path.join(d, "data/api/scan_preopen.json")))


class GateOnTheRealFiles(unittest.TestCase):
    """البوابة على ملف ما قبل فتح سليم: بتعدّي الصبح وبعد الإقفال، وبترفض الملف اللي اتنشر يوم 22."""

    def gate(self, pre, now=PRE, expect=True):
        import verify_page
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(d + "/data/api")
            json.dump(board(), open(d + "/data/api/scan.json", "w"))
            json.dump(pre, open(d + "/data/api/scan_preopen.json", "w"))
            rel = "data/api/scan_preopen.json"
            return verify_page.gate(d, [rel], {rel} if expect else (), now)[0]

    def good(self):
        b = board()
        q = {r["ticker"]: {"price": 11.0, "at": "2026-12-22T14:00:00Z", "pmHigh": 11, "pmLow": 11, "prevClose": 10.0} for r in b["stocks"][1:]}
        return P.build(b, q, PRE)[0]

    def test_a_good_file_passes(self):
        self.assertEqual(self.gate(self.good()), [])

    def test_and_does_not_block_other_deploys_later(self):
        """السهم اللي ما اتداولش قبل الفتح سعره من أمس؛ بعد 16:00 ده ما يوقفش النشر."""
        self.assertEqual(self.gate(self.good(), at("2026-12-28T22:00:00+00:00"), expect=False), [])

    def test_yesterdays_file_does_not_count_as_todays(self):
        self.assertIn("olddate", str(self.gate(self.good(), PRE + dt.timedelta(days=1))))

    def test_the_22_dec_file_is_refused(self):
        self.assertTrue(self.gate({**board(), "generated_at": "2026-12-22T14:04:09Z", "session": "premarket", "dataSession": None}))


class BoardSession(unittest.TestCase):
    ROW = dict(name="", vol=1, avg=1, rel=1, mcap=1)

    def scan(self, now, times):
        class Clock(dt.datetime):
            @classmethod
            def now(cls, tz=None):
                return now.astimezone(tz)
        rows = [dict(self.ROW, t="T%d" % i, price=5.0, chg=0.5, priceAt=t) for i, t in enumerate(times)]
        real, us.dt.datetime = us.dt.datetime, Clock
        try:
            return us.api_scan(rows, None)
        finally:
            us.dt.datetime = real

    def test_prices_fetched_before_the_open_stay_on_yesterdays_session(self):
        """فحص جاب أسعاره قبل الفتح وكتب الملف 09:40: لسه جلسة أمس."""
        j = self.scan(at("2026-12-22T14:40:00+00:00"), [CLOSE] * 5)
        self.assertEqual((j["dataSession"]["date"], j["dataSession"]["phase"], j["session"]), ("2026-12-21", "closed", "closed"))
        self.assertTrue(j["asOf"].startswith("2026-12-21 16:00"))

    def test_halted_name_loses_its_old_percent(self):
        t = at("2026-12-22T16:00:00+00:00").timestamp()
        j = self.scan(at("2026-12-22T16:00:00+00:00"), [t, t, t, CLOSE])
        self.assertEqual(j["dataSession"]["date"], "2026-12-22")
        self.assertEqual([r["changePct"] for r in j["stocks"]], [0.5, 0.5, 0.5, None])
        self.assertEqual(j["stocks"][3]["priceDate"], "2026-12-21")

    def test_name_that_stopped_trading_leaves_the_board(self):
        """VRNS اتشترت وآخر تداول ليها 24 ديسمبر، وكانت لسه على لوحة 28 ديسمبر بدرجة A."""
        today, old = at("2026-12-28T14:31:00+00:00").timestamp(), at("2026-12-24T18:00:00+00:00").timestamp()
        older = at("2026-12-23T21:00:00+00:00").timestamp()
        rows = [{"t": "T%d" % i, "priceAt": today} for i in range(100)] + [{"t": "VRNS", "priceAt": old}, {"t": "BEPC", "priceAt": older}, {"t": "NOTIME"}]
        left = lambda now, rs=rows: {r["t"] for r in us.drop_not_trading(rs, at(now))} - {"T%d" % i for i in range(100)}
        self.assertEqual(left("2026-12-28T16:10:00+00:00"), {"NOTIME"})
        self.assertEqual(left("2026-12-28T14:40:00+00:00"), {"VRNS", "NOTIME"})          # أول نص ساعة: ممكن يكون لسه ما فتحش
        self.assertEqual(left("2026-12-29T13:00:00+00:00"), {"NOTIME"})                  # قبل فتح اليوم اللي بعده
        stale = [{"t": "S%d" % i, "priceAt": old} for i in range(50)]
        self.assertEqual(len(us.drop_not_trading(rows + stale, at("2026-12-28T16:10:00+00:00"))), 153)   # عطل مصدر: مفيش حد يتشال

    def test_every_written_file_carries_its_session(self):
        with tempfile.TemporaryDirectory() as d:
            for rel, mk in (("data/api/x.json", "US"), ("data/api/egx/x.json", "EGX")):
                p = os.path.join(d, rel)
                us.write_json(p, {"a": 1})
                s = json.load(open(p))["dataSession"]
                self.assertEqual(s["market"], mk)
                self.assertRegex(s["date"] + s["fetchedAt"], r"^\d{4}-\d\d-\d\d\d{4}-")
                self.assertFalse(os.path.exists(p + ".part"))

    def test_egx_board_uses_the_data_time(self):
        now = at("2026-12-22T11:00:00+02:00")
        sun = at("2026-12-20T10:00:00+02:00").timestamp()
        j = egx_screener.api_scan([dict(self.ROW, t="A", price=1, chg=2.0, dollar=1, priceAt=sun)], {}, now)
        self.assertEqual((j["dataSession"]["date"], j["dataSession"]["phase"]), ("2026-12-20", "closed"))


class PythonAndJsAgree(unittest.TestCase):
    def test_same_answers(self):
        t, end, cases = at("2026-12-17T00:10:00+00:00"), at("2027-01-05T00:00:00+00:00"), []
        while t < end:
            cases.append(t)
            t += dt.timedelta(minutes=47)
        cases += [t.replace(month=7) for t in cases if t.year == 2026]        # التوقيت الصيفي
        js = subprocess.run(["node", "-e", """
          const S=require('./bh-session.js'),c=JSON.parse(require('fs').readFileSync(0));
          console.log(JSON.stringify({cur:c.map(t=>['US','EGX'].map(m=>{const x=S.current(m,t);return [x.date,x.phase]})),
            hol:[S.HOLIDAYS.US,S.HOLIDAYS.EGX,S.US_HALF]}))"""], input=json.dumps([int(t.timestamp() * 1000) for t in cases]),
                            capture_output=True, text=True, cwd=ROOT, check=True)
        got = json.loads(js.stdout)
        self.assertEqual(got["cur"], [[[d.isoformat(), p] for d, p in (S.current("US", t), S.current("EGX", t))] for t in cases])
        iso = lambda s: sorted(d.isoformat() for d in s)
        self.assertEqual(got["hol"], [iso(S.cal.US_HOLIDAYS), iso(S.cal.EGX_HOLIDAYS), iso(S.cal.US_HALF_DAYS)])


class LastGoodStore(unittest.TestCase):
    def f(self, gen, date, phase="open"):
        return {"generated_at": gen, "dataSession": {"date": date, "phase": phase}, "stocks": [1]}

    def test_saved_once_per_session_and_at_the_close(self):
        w, old = last_good.worth_saving, self.f("2026-12-22T15:00:00Z", "2026-12-22")
        self.assertFalse(w(self.f("2026-12-22T15:10:00Z", "2026-12-22"), old))
        self.assertTrue(w(self.f("2026-12-22T21:05:00Z", "2026-12-22", "closed"), old))
        self.assertTrue(w(self.f("2026-12-23T15:00:00Z", "2026-12-23"), old))
        self.assertFalse(w(self.f("2026-12-21T15:00:00Z", "2026-12-21"), old))
        self.assertFalse(w({**self.f("2026-12-24T15:00:00Z", "2026-12-24"), "lastGood": {}}, old))

    def test_restored_file_says_stale_since(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(d + "/data/last-good")
            json.dump(self.f("2026-12-21T21:05:00Z", "2026-12-21"), open(d + "/data/last-good/scan.json", "w"))
            subprocess.run([sys.executable, os.path.join(ROOT, "ci/last_good.py"), "--restore", "--site", "site"], cwd=d, check=True, capture_output=True)
            self.assertEqual(json.load(open(d + "/site/data/api/scan.json"))["lastGood"]["staleSince"], "2026-12-21T21:05:00Z")

    def test_no_pre_market_copy_is_kept(self):
        self.assertFalse(any("preopen" in f for f in last_good.BOARD_FILES))


class CompleteBuildsOnly(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d)
        os.makedirs(self.d + "/data/api")
        os.makedirs(self.d + "/bbbbbbb")
        os.makedirs(self.d + "/0ld0ld0".replace("l", "1"))
        json.dump(board(), open(self.d + "/data/api/scan.json", "w"))
        for p in ("index.html", "bbbbbbb/index.html"):
            open(os.path.join(self.d, p), "w").write("<html><head></head>" + "x" * 100001 + "</html>")
        subprocess.run([sys.executable, "build_shell.py", self.d, "aaaaaaa", "/screener", "bbbbbbb"], cwd=ROOT, check=True, capture_output=True, env=dict(os.environ, PYTHONPATH=ROOT))
        json.dump({"build": "aaaaaaa", "prev": ["bbbbbbb"]}, open(self.d + "/data/build.json", "w"))
        build_info.stamp(self.d, "us", 1)

    def errs(self):
        return seal_build.seal(self.d)[0]

    def test_a_whole_site_is_sealed_with_file_sessions(self):
        errs, out = seal_build.seal(self.d)
        self.assertEqual(errs, [])
        self.assertTrue(out["complete"])
        self.assertEqual(out["files"]["data/api/scan.json"]["sessionDate"], "2026-12-21")

    def test_a_cut_page_blocks(self):
        p = self.d + "/aaaaaaa/index.html"
        t = open(p).read()
        open(p, "w").write(t[: len(t) // 2])
        self.assertIn("مش كاملة", " ".join(self.errs()))

    def test_version_pointing_elsewhere_blocks(self):
        v = json.load(open(self.d + "/version.json"))
        json.dump({**v, "v": "ccccccc"}, open(self.d + "/version.json", "w"))
        self.assertTrue(self.errs())

    def test_half_written_or_broken_json_blocks(self):
        open(self.d + "/data/api/news.json", "w").write('{"a": ')
        open(self.d + "/data/api/x.json.part", "w").write("")
        self.assertEqual(len(self.errs()), 2)

    def test_a_copied_preopen_file_blocks(self):
        json.dump({**board(), "session": "premarket"}, open(self.d + "/data/api/scan_preopen.json", "w"))
        self.assertIn("nosession", " ".join(self.errs()))

    def test_no_page_bounces_to_the_cached_root(self):
        for p in ("index.html", "01d01d0/index.html"):
            t = open(os.path.join(self.d, p)).read()
            self.assertNotIn('url=../"', t)
            self.assertIn("bh-build-complete", t)

    def test_data_commits_do_not_change_the_page_path(self):
        a = build_info.build_id()
        os.environ["GITHUB_SHA"], old = "f" * 40, os.environ.get("GITHUB_SHA")
        try:
            self.assertEqual(build_info.build_id(), a)
        finally:
            os.environ.pop("GITHUB_SHA") if old is None else os.environ.update(GITHUB_SHA=old)
        self.assertEqual(build_info.keep({"v": "1111111", "prev": ["2222222", "3333333"]}, a), ["1111111", "2222222"])
        self.assertEqual(build_info.keep({"v": a, "prev": ["2222222"]}, a), ["2222222"])


if __name__ == "__main__":
    unittest.main()
