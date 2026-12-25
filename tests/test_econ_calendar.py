"""مواعيد البيانات الاقتصادية: التجميع، وإعادة الاستخدام، والنتيجة، ومصدر واقع."""
import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import econ_calendar as E  # noqa: E402

U = dt.timezone.utc
NAN = float("nan")


def row(event, at, actual=NAN, last=1.0, region="US"):
    return {"event": event, "region": region, "at": at, "period": "Dec", "actual": actual, "last": last}


class Econ(unittest.TestCase):
    T = dt.datetime(2027, 1, 13, 13, 30, tzinfo=U)      # 8:30 نيويورك

    def rows(self, actual=NAN):
        return [row("Core CPI YY, NSA", self.T, last=2.9), row("CPI YY, NSA", self.T, actual, 3.7), row("CPI Index, NSA", self.T),
                row("WSD-Corn Output 26/27", self.T), row("CPI YY, NSA", self.T, region="CA"),
                row("Initial Jobless Clm *", self.T + dt.timedelta(days=1), last=181.0)]

    def test_group_keeps_known_us_releases_in_order(self):
        g = E.group(self.rows())
        self.assertEqual([(e["key"], e["at"]) for e in g], [("cpi", "2027-01-13T13:30:00Z"), ("claims", "2027-01-14T13:30:00Z")])
        self.assertEqual([(v["m"], v["last"], v["actual"]) for v in g[0]["values"]], [("yy", 3.7, None), ("coreYy", 2.9, None)])

    def test_gdp_details_are_not_the_headline(self):
        g = E.group([row("GDP Deflator Final", self.T), row("GDP Cons Spending Final", self.T), row("GDP Sales Final", self.T), row("GDP Final", self.T, 4.3)])
        self.assertEqual([v["actual"] for v in g[0]["values"]], [4.3])

    def test_a_fresh_table_is_reused_then_the_result_is_fetched_once(self):
        calls = []

        def get(a, b, actual=NAN):
            calls.append((a, b))
            return self.rows(3.5 if len(calls) > 1 else NAN)
        first = E.refresh(None, self.T - dt.timedelta(hours=2), get)
        self.assertEqual(E.refresh(first, self.T - dt.timedelta(hours=1), get)["events"], first["events"])
        self.assertEqual(len(calls), 1)
        done = E.refresh(first, self.T + dt.timedelta(minutes=5), get)
        self.assertEqual(calls[1], (dt.date(2027, 1, 13), dt.date(2027, 1, 14)))
        self.assertEqual((done["events"][0]["values"][0]["actual"], len(done["events"])), (3.5, 2))
        E.refresh(done, self.T + dt.timedelta(minutes=10), get)
        self.assertEqual(len(calls), 2)

    def test_a_dead_source_keeps_the_old_table_and_its_time(self):
        def dead(a, b):
            raise RuntimeError("429")
        quiet = lambda *_: None
        self.assertIsNone(E.refresh(None, self.T, dead, quiet))
        old = E.refresh(None, self.T - dt.timedelta(hours=2), lambda a, b: self.rows())
        got = E.refresh(old, self.T + dt.timedelta(hours=20), dead, quiet)
        self.assertEqual((got["at"], [e["key"] for e in got["events"]]), (old["at"], ["claims"]))


    def test_a_rejected_page_is_retried_and_never_published_half(self):
        import pandas as pd
        from unittest import mock
        page = pd.DataFrame([{"Event": "CPI YY, NSA", "Region": "US", "Event Time": pd.Timestamp(self.T), "For": "Dec", "Actual": NAN, "Last": 3.7}]).set_index("Event")
        for answers, ok in (([RuntimeError("429 Too Many Requests"), page], True), ([RuntimeError("429")] * 3, False)):
            cal = mock.Mock()
            cal.get_economic_events_calendar.side_effect = answers
            with mock.patch("yfinance.Calendars", return_value=cal), mock.patch.object(E.bh_yahoo, "yf_new_session", return_value=True) as renew, \
                    mock.patch.object(E.bh_yahoo.time, "sleep"), mock.patch.object(E.bh_yahoo.yf_retry, "__defaults__", (3, 0, "", lambda *_: None, lambda *_: None, None)):
                if ok:
                    self.assertEqual([r["event"] for r in E.fetch(self.T.date(), self.T.date())], ["CPI YY, NSA"])
                else:
                    self.assertRaises(RuntimeError, E.fetch, self.T.date(), self.T.date())
            self.assertTrue(renew.called)


if __name__ == "__main__":
    unittest.main()
