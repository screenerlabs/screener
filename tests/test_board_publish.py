# -*- coding: utf-8 -*-
"""اللوحة بعد الفتح على طول، وسجل التجميد، وبداية فترة القياس."""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import freeze_log as F  # noqa: E402
import us_screener as U  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def board(n, day="2026-12-23"):
    return {"generated_at": day + "T14:35:00Z", "asOf": day + " 09:35 ET", "session": "open",
            "stocks": [{"ticker": "T%d" % i, "grade": "C", "fin": 50, "price": 10.0} for i in range(n)]}


class FreezeAfterPublish(unittest.TestCase):
    def run_publish(self, n_new):
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()):
            store = os.path.join(d, "store")
            os.makedirs(store)
            open(os.path.join(store, "2026-12-21.01.json"), "w").write('{"session": "2026-12-21", "rows": []}')
            U.write_json(os.path.join(d, "data", "api", "scan.json"), board(1200, "2026-12-22"))
            scan = board(n_new)
            with mock.patch.object(F, "default_store", lambda: store):
                ok = U.publish_board(d, scan, scan["stocks"])
            live = json.load(open(os.path.join(d, "data", "api", "scan.json")))
            return ok, len(live["stocks"]), F.index_files(store)

    def test_a_refused_board_is_not_recorded(self):
        """22 ديسمبر: 429 سهم اترفضوا كلوحة واتسجلوا في سجل التجميد."""
        ok, live, files = self.run_publish(429)
        self.assertFalse(ok)
        self.assertEqual(live, 1200)
        self.assertEqual(files, ["2026-12-21.01.json"])

    def test_a_published_board_is_recorded(self):
        ok, live, files = self.run_publish(1100)
        self.assertTrue(ok)
        self.assertEqual(live, 1100)
        self.assertIn("2026-12-23.01.json", files)


class ExcludedRecord(unittest.TestCase):
    def test_the_429_name_record_is_kept_but_not_measured(self):
        snap = json.load(open(os.path.join(ROOT, "data", "freeze", "2026-12-22.01.json"), encoding="utf-8"))
        self.assertEqual(len(snap["rows"]), 429)
        self.assertTrue(F.is_excluded(snap))
        self.assertEqual(F.first_per_day([snap]), [])

    def test_the_session_can_still_be_recorded_once(self):
        with tempfile.TemporaryDirectory() as d:
            store = os.path.join(d, "store")
            os.makedirs(store)
            with open(os.path.join(store, "2026-12-22.01.json"), "w") as f:
                json.dump({"session": "2026-12-22", "market": "US", "written_at": "2026-12-22T14:34:58Z", "rows": []}, f)
            pay = board(300, "2026-12-22")
            path, _ = F.write(d, pay, "x", store=store)
            self.assertEqual(os.path.basename(path), "2026-12-22.02.json")
            self.assertIsNone(F.write(d, pay, "x", store=store)[0])


class Universe(unittest.TestCase):
    def test_the_query_does_not_depend_on_todays_volume(self):
        seen = []

        def call(q, size, **kw):
            seen.append((str(q.to_dict()), kw.get("sortField")))
            return {"quotes": [{"symbol": "S%d" % i} for i in range(size)]} if len(seen) == 1 else {"quotes": []}
        with mock.patch.object(U, "_screen_call", call), contextlib.redirect_stdout(io.StringIO()):
            U.fetch_universe(dict(U.CONFIG))
        self.assertIn("avgdailyvol3m", seen[0][0])
        self.assertNotIn("dayvolume", seen[0][0])
        self.assertEqual(seen[0][1], "avgdailyvol3m")

    def test_a_name_that_has_not_traded_yet_today_stays(self):
        q = {"symbol": "AAA", "quoteType": "EQUITY", "exchange": "NYQ", "longName": "Aaa Co", "regularMarketPrice": 50.0,
             "regularMarketVolume": None, "averageDailyVolume3Month": 1_000_000}
        df = U.build_table([q], dict(U.CONFIG), {"AAA": 1_000_000})
        self.assertEqual(list(df.t), ["AAA"])
        self.assertEqual((int(df.vol[0]), df.rel[0]), (0, 0.0))


class PaperBook(unittest.TestCase):
    def test_the_start_date_is_written_once_and_an_old_baseline_is_archived(self):
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()):
            p = os.path.join(d, "data", "api", "paper_top5.json")
            U.write_json(p, {"baseline": "sec", "freeze": {"start": "2026-12-22"}, "days": [{"date": "2026-12-21"}]})
            log = U._book_open(d, p, "2026-12-23")
            self.assertEqual(log["days"], [])
            hist = json.load(open(os.path.join(d, "data", "api", "paper_history.json"), encoding="utf-8"))
            self.assertEqual(hist["archives"][0]["log"]["days"], [{"date": "2026-12-21"}])
            log["days"] = [{"date": "2026-12-23"}]
            log["freeze"]["start"] = "2026-12-23"
            U.write_json(p, log)
            self.assertEqual(U._book_open(d, p, "2026-12-24")["freeze"]["start"], "2026-12-23")


if __name__ == "__main__":
    unittest.main()
