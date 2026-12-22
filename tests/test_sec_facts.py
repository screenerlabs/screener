# -*- coding: utf-8 -*-
"""الأرقام من SEC companyfacts: آخر سنة مالية فعلاً، والبسط والمقام من نفس الفترة."""
import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import us_screener as U  # noqa: E402

TODAY = dt.date(2026, 12, 22)
REV, REV_NEW, NI = "Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "NetIncomeLoss"


def year(y, val, form="10-K", filed=None):
    return {"form": form, "fp": "FY", "start": "%d-01-01" % y, "end": "%d-12-31" % y, "val": val,
            "filed": filed or "%d-02-01" % (y + 1)}


def quarter4(y, val):
    return {"form": "10-K", "fp": "FY", "start": "%d-10-01" % y, "end": "%d-12-31" % y, "val": val, "filed": "%d-02-01" % (y + 1)}


def at(y, val):
    return {"form": "10-K", "fp": "FY", "end": "%d-12-31" % y, "val": val, "filed": "%d-02-01" % (y + 1)}


def read(**tags):
    return U.fundamentals_from_facts({"us-gaap": {k: {"units": {"USD": v}} for k, v in tags.items()}}, TODAY)


class SecFacts(unittest.TestCase):
    def test_meta_uses_the_current_revenue_tag_not_the_2017_one(self):
        """META: ربح 2025 كان بيتقسم على إيرادات 2017 (الهامش طلع 149% بدل 30%)."""
        f = read(**{REV: [year(2016, 27638e6), year(2017, 40653e6)],
                    REV_NEW: [year(2024, 162779e6), year(2025, 198382e6)],
                    NI: [year(2024, 62360e6), year(2025, 60458e6)]})
        self.assertAlmostEqual(f["pm"], 60458 / 198382, places=6)
        self.assertAlmostEqual(f["rg"], 198382 / 162779 - 1, places=6)

    def test_a_bank_does_not_use_contract_revenue_as_its_revenue(self):
        """MTB: 172% بدل 30% — إيراد العقود من غير الفوايد."""
        bank = {REV_NEW: [year(2025, 1600e6)], "Deposits": [at(2025, 160e9)], NI: [year(2025, 2750e6)]}
        self.assertNotIn("pm", read(**bank))
        self.assertAlmostEqual(read(**bank, **{REV: [year(2025, 9300e6)]})["pm"], 2750 / 9300, places=6)

    def test_a_bank_without_total_revenue_adds_interest_and_other_income(self):
        f = read(**{REV_NEW: [year(2025, 1600e6)], "Deposits": [at(2025, 160e9)], NI: [year(2025, 2750e6)],
                    "InterestIncomeExpenseNet": [year(2025, 6900e6)], "NoninterestIncome": [year(2025, 2400e6)]})
        self.assertAlmostEqual(f["pm"], 2750 / 9300, places=6)

    def test_profit_moves_to_the_tag_the_company_uses_now(self):
        """CF وVTR بطّلوا NetIncomeLoss من سنين، ونصيب المساهمين بيتقدّم على الربح الكلي."""
        f = read(**{REV: [year(2025, 1000e6)], NI: [year(2011, 50e6)], "ProfitLoss": [year(2025, 300e6)],
                    "NetIncomeLossAvailableToCommonStockholdersBasic": [year(2025, 200e6)]})
        self.assertAlmostEqual(f["pm"], 0.2, places=6)

    def test_a_quarter_in_the_annual_report_is_not_the_year(self):
        f = read(**{REV: [quarter4(2025, 1260e6), year(2024, 4898e6), year(2025, 5129e6)],
                    NI: [quarter4(2025, 100e6), year(2025, 600e6)]})
        self.assertAlmostEqual(f["pm"], 600 / 5129, places=6)
        self.assertAlmostEqual(f["rg"], 5129 / 4898 - 1, places=6)      # ADT: كان 306.9%

    def test_only_quarters_means_no_number(self):
        self.assertIsNone(read(**{REV: [quarter4(2025, 1260e6)], NI: [quarter4(2025, 100e6)]}))

    def test_no_margin_when_the_periods_differ(self):
        june = {"form": "10-K", "start": "2024-07-01", "end": "2025-06-30", "val": 10e6, "filed": "2025-08-01"}
        f = read(**{REV: [year(2025, 100e6)], NI: [june]})
        self.assertEqual(f["ni"], 10e6)
        self.assertNotIn("pm", f)

    def test_a_missing_year_gives_no_growth(self):
        f = read(**{REV: [year(2023, 50e6), year(2025, 100e6)], NI: [year(2025, 10e6)]})
        self.assertNotIn("rg", f)

    def test_the_latest_filing_of_a_period_wins(self):
        f = read(**{REV: [year(2025, 90e6, "10-K/A", "2026-06-01"), year(2025, 100e6)], NI: [year(2025, 9e6)]})
        self.assertAlmostEqual(f["pm"], 0.1, places=9)

    def test_a_report_older_than_the_limit_is_not_available(self):
        self.assertIsNone(read(**{REV: [year(2023, 100e6)], NI: [year(2023, 10e6)]}))

    def test_current_ratio_needs_both_sides_from_one_date(self):
        f = read(AssetsCurrent=[at(2024, 30.0), at(2025, 40.0)], LiabilitiesCurrent=[at(2024, 10.0)])
        self.assertIsNone(f)
        f = read(AssetsCurrent=[at(2025, 40.0)], LiabilitiesCurrent=[at(2025, 20.0)])
        self.assertEqual(f["cr"], 2.0)


if __name__ == "__main__":
    unittest.main()
