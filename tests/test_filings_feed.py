# -*- coding: utf-8 -*-
"""إفصاحات SEC المنشورة لخانة «حلّل»."""
import datetime as dt
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import filings_feed as FF  # noqa: E402
import us_screener as U  # noqa: E402

NOW = dt.datetime.now(dt.timezone.utc)
day = lambda k: (NOW.date() - dt.timedelta(days=k)).isoformat()
REC = {"form": ["4", "424B5", "8-K", "S-1"], "filingDate": [day(0), day(1), day(3), day(60)],
       "acceptanceDateTime": [None, "x", None, None], "items": ["", "", "3.02,9.01", ""]}
quiet = lambda *a: None


def seed(d, ages):
    U.write_json(os.path.join(d, FF.FILE), {"stocks": {t: {"at": FF._iso(NOW - dt.timedelta(hours=h)), "rows": []} for t, h in ages.items()}})


class Filings(unittest.TestCase):
    def test_rows_are_the_last_30_days_with_items_and_no_insider_forms(self):
        self.assertEqual([(r["form"], r["items"]) for r in FF.rows_of(REC)], [("424B5", ""), ("8-K", "3.02,9.01")])

    def test_movers_first_then_the_oldest_reading_and_refusals_are_not_written(self):
        with tempfile.TemporaryDirectory() as d:
            seed(d, {"NEW": 1, "OLD": 9, "GONE": 200})
            f, asked = FF.Feed(d), []

            def get(url):
                asked.append(int(url[-15:-5]))
                if asked[-1] == 5:
                    raise OSError("429")
                return {"filings": {"recent": REC}}
            ciks = {"MOV": 1, "NEW": 2, "OLD": 3, "NEVER": 4, "BAD": 5, "ADV": 6}
            f.refresh(["MOV", "BAD", "MOV"], ["NEW", "OLD", "NEVER", "ADV", "NOCIK"], {"ADV"}, ciks.get, get, log=quiet)
            self.assertEqual(asked, [1, 5, 4, 3, 2])
            f.save(U.write_json)
            out = json.load(open(os.path.join(d, FF.FILE)))["stocks"]
            self.assertEqual(sorted(out), ["MOV", "NEVER", "NEW", "OLD"])
            self.assertEqual(len(out["MOV"]["rows"]), 2)

    def test_stops_when_sec_keeps_refusing_and_keeps_the_old_reading(self):
        with tempfile.TemporaryDirectory() as d:
            seed(d, {"T0": 5})
            f, get = FF.Feed(d), mock.Mock(side_effect=OSError("429"))
            f.refresh(["T%d" % i for i in range(20)], [], set(), lambda t: 1, get, log=quiet)
            self.assertEqual(get.call_count, FF.MAX_FAILS)
            self.assertEqual(f.stocks["T0"]["at"], FF._iso(NOW - dt.timedelta(hours=5)))

    def test_advanced_scan_records_what_it_already_fetched(self):
        with tempfile.TemporaryDirectory() as d:
            f = FF.Feed(d)
            with mock.patch.object(U, "_FILINGS", f), mock.patch.object(U, "_sec_get", lambda *a, **k: {"filings": {"recent": dict(REC, form=["8-K"] * 4)}}):
                U._adv_one("ADV", 6)
            self.assertEqual(len(f.stocks["ADV"]["rows"]), 3)


if __name__ == "__main__":
    unittest.main()
