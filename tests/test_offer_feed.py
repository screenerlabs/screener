# -*- coding: utf-8 -*-
"""أخبار طرح الأسهم: إيه اللي يتحسب طرح أسهم جديدة، وإيه اللي لأ."""
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import delist_feed as D  # noqa: E402
import offer_feed as O  # noqa: E402

ev = lambda kind, date, **k: dict({"id": kind + date, "ciks": [7], "kind": kind, "date": date, "form": "424B5", "url": "https://www.sec.gov/x"}, **k)


class Kinds(unittest.TestCase):
    def test_new_shares_sold(self):
        t = "PROSPECTUS SUPPLEMENT 5,000,000 Shares of Common Stock. We are offering 5,000,000 shares of our common stock at a public offering price of $2.50 per share. Our common stock is listed on Nasdaq."
        self.assertEqual(O.classify(t, "424B5"), "priced")
        self.assertEqual(O.figures(t, "priced")["px"], 2.5)

    def test_at_the_market_programme_and_its_size(self):
        t = "PROSPECTUS SUPPLEMENT Common Stock. We have entered into a sales agreement under which we may offer and sell shares of our common stock having an aggregate offering price of up to $75,000,000 from time to time through the sales agent."
        self.assertEqual(O.classify(t, "424B5"), "atm")
        self.assertEqual(O.figures(t, "atm"), {"usd": 75000000})

    def test_not_new_shares(self):
        for t in ("$500,000,000 5.25% Senior Notes due 2034. The notes are not convertible into common stock. We are offering the notes.",
                  "1,000,000 Shares of Common Stock. This prospectus relates to the resale by the selling stockholders named herein. The selling stockholders will receive all of the proceeds.",
                  "10,000,000 Shares Common Stock. This is an initial public offering of shares of common stock. We are offering all of the shares.",
                  "Prospectus Supplement No. 7 (to prospectus dated May 1, 2026). We are offering shares of common stock. This supplement updates the prospectus."):
            self.assertIsNone(O.classify(t, "424B5"), t[:40])

    def test_private_sale_for_cash_but_not_shares_for_a_deal(self):
        head = "Item 3.02 Unregistered Sales of Equity Securities. "
        self.assertEqual(O.classify(head + "The Company entered into a securities purchase agreement for the private placement of 2,000,000 shares of common stock for gross proceeds of $4.0 million.", "8-K"), "private")
        self.assertIsNone(O.classify(head + "The Company issued 2,000,000 shares of common stock as consideration for the acquisition of the business.", "8-K"))
        self.assertIsNone(O.classify("Item 1.01 Entry into a Material Definitive Agreement. The Company consummated its initial public offering of 7,500,000 Class A ordinary shares and a private placement for gross proceeds of $75,000,000. " + head + "See Item 1.01.", "8-K"))

    def test_the_seller_named_on_the_cover_decides(self):
        self.assertIsNone(O.classify("7,000,000 Shares Common Stock. The selling stockholder named in this prospectus is offering 7,000,000 shares of our common stock.", "424B4"))
        self.assertEqual(O.classify("A10 Networks, Inc. is offering 2,857,143 shares of its common stock. SELLING SECURITYHOLDERS 20 PLAN OF DISTRIBUTION 21", "424B5"), "priced")


class Current(unittest.TestCase):
    def test_a_sale_comes_before_a_filing_and_a_withdrawal_clears_only_the_filing(self):
        self.assertEqual(O.resolve([ev("priced", "2026-12-10"), ev("filed", "2026-12-20")])["kind"], "priced")
        self.assertIsNone(O.resolve([ev("filed", "2026-12-10"), ev("withdrawn", "2026-12-12")]))
        self.assertEqual(O.resolve([ev("priced", "2026-12-10"), ev("withdrawn", "2026-12-12")])["kind"], "priced")


class Failure(unittest.TestCase):
    def test_a_source_that_fails_keeps_the_published_warnings_and_their_time(self):
        with tempfile.TemporaryDirectory() as d:
            out, lg = os.path.join(d, "offers.json"), os.path.join(d, "log.json")
            was = {"checked": {"us": "2026-01-01T00:00:00Z"}, "us": {"AAA": {"kind": "atm"}}}
            D.save(out, was)
            with mock.patch.multiple(O, OUT=out, LOG=lg), mock.patch.object(D, "sec_get", side_effect=OSError("503")):
                self.assertEqual(O.main(), 0)
                now = D.load(out)
            self.assertEqual({k: now[k] for k in was}, was)


if __name__ == "__main__":
    unittest.main()
