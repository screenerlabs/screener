# -*- coding: utf-8 -*-
"""أخبار الشطب: نوع الإفصاح، إيه اللي بيلغي التحذير، ومطابقة أسماء الشركات المصرية."""
import datetime as dt
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import delist_feed as D  # noqa: E402

HEAD = "Item 3.01 Notice of Delisting or Failure to Satisfy a Continued Listing Rule or Standard; Transfer of Listing. "
K = lambda body: D.classify(HEAD + body + " Item 9.01 Exhibits.", "8-K")
ev = lambda kind, date, **k: dict({"id": kind + date, "ciks": [7], "kind": kind, "date": date, "form": "8-K", "url": "https://www.sec.gov/x"}, **k)


class Kinds(unittest.TestCase):
    def test_bid_price_notice_with_its_deadline(self):
        kind, why, by = K("On May 1, 2026, the Company received a notice from Nasdaq that it is not in compliance with the minimum bid price requirement of $1.00 per share. The Company has 180 calendar days, or until October 28, 2026, to regain compliance.")
        self.assertEqual((kind, why, by), ("notice", ["bid"], "2026-10-28"))

    def test_decision_merger_transfer_and_regained_are_told_apart(self):
        self.assertEqual(K("The Company received a delisting determination from the Nasdaq Staff; trading of the common stock will be suspended.")[0], "delist")
        self.assertEqual(K("In connection with the consummation of the Merger, the Company requested that Nasdaq suspend trading and file a Form 25 to delist the shares at the effective time.")[0], "merger")
        self.assertEqual(K("The Company notified NYSE of its intention to voluntarily transfer its stock exchange listing and expects to begin trading on The Nasdaq Global Select Market.")[0], "transfer")
        self.assertEqual(K("Nasdaq notified the Company that it has regained compliance with the bid price requirement and the matter is now closed.")[0], "regained")

    def test_other_items_do_not_leak_in(self):
        self.assertIsNone(D.classify("Item 8.01 Other. We could be delisted by Nasdaq if we fail to maintain compliance.", "8-K")[0])

    def test_a_mention_of_another_item_does_not_cut_the_text(self):
        self.assertEqual(K("As described in Item 5.02 below, a director resigned. As a result the Company is not in compliance with the Nasdaq audit committee rule.")[:2], ("notice", ["board"]))
        self.assertIsNone(D.classify(HEAD + "The information in Item 2.01 is incorporated by reference.", "8-K")[0])

    def test_form25_is_for_the_stock_itself(self):
        x = "<descriptionClassSecurity>%s</descriptionClassSecurity>"
        self.assertTrue(D.common_class(x % "Common Stock, par value $0.01"))
        for other in ("Warrants, each exercisable for one share of common stock", "5.00% Notes due 2026", "Units, each consisting of one Class A ordinary share"):
            self.assertFalse(D.common_class(x % other), other)


class Current(unittest.TestCase):
    def test_regained_clears_only_its_own_reason(self):
        a = [ev("notice", "2026-08-01", why=["bid"]), ev("notice", "2026-09-01", why=["late"]), ev("regained", "2026-10-01", why=["bid"])]
        self.assertEqual(D.resolve(a)["why"], ["late"])
        self.assertIsNone(D.resolve(a[:1] + a[2:]))

    def test_a_move_to_another_exchange_is_not_a_delisting(self):
        self.assertIsNone(D.resolve([ev("transfer", "2026-10-01"), ev("form25", "2026-10-12")]))
        self.assertEqual(D.resolve([ev("notice", "2026-09-01"), ev("form25", "2026-10-12")])["level"], "final")

    def test_an_old_form25_on_a_stock_that_still_trades_is_dropped(self):
        day = dt.date(2026, 12, 30)
        cur = lambda date, exch: D.us_current([ev("form25", date)], {7: [("AAA", exch)]}, day)
        self.assertEqual(cur("2026-09-08", "NYSE"), {})
        self.assertIn("AAA", cur("2026-12-28", "NYSE"))
        self.assertIn("AAA", cur("2026-09-08", "OTC"))

    def test_a_new_notice_after_regaining_is_shown(self):
        self.assertEqual(D.resolve([ev("regained", "2026-08-01"), ev("notice", "2026-11-01")])["date"], "2026-11-01")


class Egypt(unittest.TestCase):
    NAMES = {t: [D.norm(x) for x in v] for t, v in {"MISR": ["ايجى ستون"], "DGTZ": ["ديجيتايز"], "ELNA": ["النصر لتصنيع الحاصلات الزراعية"], "NCCW": ["النصر للأعمال المدنية"],
                                                    "ELKA": ["القاهرة للاسكان"], "POUL": ["القاهرة للدواجن"], "ETRS": ["إيجيترانس", "إيجيترانس نوسكو"]}.items()}

    def test_real_headlines(self):
        for title, t, kind in (("عمومية “إيجي ستون” توافق على الشطب الاختياري من البورصة", "MISR", "voluntary"),
                               ("البورصة تعتمد الشطب الإجباري لأسهم “ديجيتايز” لعدم تصحيح المخالفات", "DGTZ", "mandatory"),
                               ("البورصة تعتمد شطب “النصر لتصنيع الحاصلات” من السوق الرئيسي", "ELNA", "delist"),
                               ("“إيجيترانس نوسكو” تدرس الشطب الاختياري من البورصة بعد نجاح الاستحواذ", "ETRS", "study"),
                               ("“إيجيترانس” ترجئ عمومية الشطب الاختياري لبحث مستجدات عرض الاستحواذ", "ETRS", "study")):
            self.assertEqual((D.egx_match(title, self.NAMES), D.egx_kind(title)), (t, kind), title)

    def test_not_a_share_delisting_and_ambiguous_names(self):
        self.assertIsNone(D.egx_kind("الرقابة المالية تعدل ضوابط قيد وشطب مراقبي الحسابات"))
        self.assertIsNone(D.egx_kind("“راية” تعلن شطب أسهم خزينة"))
        self.assertIsNone(D.egx_match("البورصة تقرر شطب “القاهرة”", self.NAMES))
        self.assertIsNone(D.egx_match("البورصة تقرر شطب “النصر”", self.NAMES))


class Failure(unittest.TestCase):
    def test_a_source_that_fails_keeps_the_published_warnings_and_their_time(self):
        with tempfile.TemporaryDirectory() as d:
            out, lg = os.path.join(d, "delist.json"), os.path.join(d, "log.json")
            was = {"checked": {"us": "2026-01-01T00:00:00Z", "egx": "2026-01-01T00:00:00Z"}, "us": {"AAA": {"kind": "notice"}}, "egx": {"BBB": {"kind": "study"}}}
            D.save(out, was)
            with mock.patch.multiple(D, OUT=out, LOG=lg, sec_get=mock.Mock(side_effect=OSError("503")), egx_events=mock.Mock(side_effect=OSError("503"))):
                self.assertEqual(D.main(), 0)
                now = D.load(out)
            self.assertEqual({k: now[k] for k in was}, was)


if __name__ == "__main__":
    unittest.main()
