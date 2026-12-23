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

    def test_whole_market_offering_forms_and_the_time_only_moves_when_complete(self):
        d0, d1 = day(2), day(1)
        idx = "Form Type   Company Name      CIK   Date Filed  File Name\n---\n" \
              "424B5            ACME MINING CORP                 1234567     %s    edgar/data/1234567/0001.txt\n" \
              "10-Q             OTHER 8 INC                      7654321     %s    edgar/data/7654321/0002.txt\n" % ((d0.replace("-", ""),) * 2)
        entry = '<entry><title>8-K - Beta (Holdings) Inc (0000000042) (Filer)</title><summary type="html"> &lt;b&gt;Filed:&lt;/b&gt; %s &lt;b&gt;AccNo:&lt;/b&gt; 1 &lt;br&gt;Item 3.02: Unregistered Sales&lt;br&gt;Item 9.01: x</summary><category scheme="s" label="form type" term="8-K"/></entry>' % d1
        asked = []

        def js(u):
            return {"directory": {"item": [{"name": "form.%s.idx" % d0.replace("-", "")}, {"name": "company.idx"}]}} if FF._parse(d0) else {}

        def txt(u):
            asked.append(u)
            return idx if u.endswith(".idx") else "<feed>%s</feed>" % (entry if "type=8-K" in u else "")
        with tempfile.TemporaryDirectory() as d:
            f = FF.Feed(d)
            self.assertTrue(f.read_market(js, txt, log=quiet))
            self.assertEqual(f.market["byCik"], {"1234567": [["424B5", d0, ""]], "42": [["8-K", d1, "3.02,9.01"]]})
            at = f.market["at"]
            f.save(U.write_json)
            g, n = FF.Feed(d), len(asked)
            self.assertFalse(g.read_market(js, mock.Mock(side_effect=OSError("403")), log=quiet))
            self.assertEqual((g.market["at"], g.market["byCik"]), (at, f.market["byCik"]))
            g.read_market(js, txt, log=quiet)
            self.assertFalse([u for u in asked[n:] if u.endswith(".idx")])      # يوم اتقرا ما بيتقريش تاني

    def test_the_live_list_stops_at_the_last_indexed_day(self):
        page = "".join('<entry><title>424B2 - Bank (0000000009) (Filer)</title><summary>Filed: %s</summary><category term="424B2"/></entry>' % d for d in [day(0)] * 60 + [day(1)] * 40)
        name = "form.%s.idx" % day(1).replace("-", "")
        asked = []

        def txt(u):
            asked.append(u)
            return "" if u.endswith(".idx") else page if "type=424B" in u else ""
        with tempfile.TemporaryDirectory() as d:
            f = FF.Feed(d)
            self.assertTrue(f.read_market(lambda u: {"directory": {"item": [{"name": name}]}}, txt, log=quiet))
            self.assertEqual(len([u for u in asked if "type=424B" in u]), 1)

    def test_advanced_scan_records_what_it_already_fetched(self):
        with tempfile.TemporaryDirectory() as d:
            f = FF.Feed(d)
            with mock.patch.object(U, "_FILINGS", f), mock.patch.object(U, "_sec_get", lambda *a, **k: {"filings": {"recent": dict(REC, form=["8-K"] * 4)}}):
                U._adv_one("ADV", 6)
            self.assertEqual(len(f.stocks["ADV"]["rows"]), 3)


if __name__ == "__main__":
    unittest.main()
