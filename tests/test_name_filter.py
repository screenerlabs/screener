"""فلتر الأسماء (is_plain_equity): بيطابق كلمة كاملة، فما يشيلش شركة عشان جزء من اسمها.

  python -m unittest discover -s tests -v
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import us_screener as us  # noqa: E402


def quote(sym, name, **kw):
    return {"symbol": sym, "longName": name, "quoteType": "EQUITY", "exchange": "NYQ", **kw}


class NameFilter(unittest.TestCase):
    def test_part_of_a_word_does_not_exclude(self):
        for sym, name in (("UNH", "UnitedHealth Group Incorporated"), ("UPS", "United Parcel Service, Inc."),
                          ("UAL", "United Airlines Holdings, Inc."), ("U", "Unity Software Inc."),
                          ("NFLX", "Netflix, Inc."), ("BHF", "Brighthouse Financial, Inc."),
                          ("MDGL", "Madrigal Pharmaceuticals, Inc."), ("CTRE", "CareTrust REIT, Inc.")):
            self.assertTrue(us.is_plain_equity(quote(sym, name)), name)

    def test_whole_words_still_exclude(self):
        for name in ("Acme Acquisition Corp. Units", "Acme Corp. Unit", "Acme Corp. Warrants", "Acme Corp. Right",
                     "Defiance 2X ANT Short Daily ETF", "PIMCO Dynamic Income Fund", "Acme 6.5% Notes due 2030",
                     "Acme plc (ADR)", "Meta Platforms, Inc. Depositary Shares, Series A Preferred Stock"):
            self.assertFalse(us.is_plain_equity(quote("ACME", name)), name)

    def test_trust_is_a_company_only_with_an_earnings_forecast(self):
        self.assertTrue(us.is_plain_equity(quote("DLR", "Digital Realty Trust, Inc.", epsForward=2.99)))
        self.assertTrue(us.is_plain_equity(quote("BDN", "Brandywine Realty Trust", epsForward=-0.64)))
        self.assertFalse(us.is_plain_equity(quote("PHYS", "Sprott Physical Gold Trust")))

    def test_other_rules_unchanged(self):
        self.assertFalse(us.is_plain_equity(quote("UNH", "UnitedHealth Group Incorporated", quoteType="ETF")))
        self.assertFalse(us.is_plain_equity(quote("UNH", "UnitedHealth Group Incorporated", exchange="PNK")))
        self.assertFalse(us.is_plain_equity(quote("UNH-P", "UnitedHealth Group Incorporated")))


if __name__ == "__main__":
    unittest.main()
