"""علامة الماليات (fins.py): حالة لكل شرط، والناقص بيطلع «مش متاحة» من غير تخمين."""
import datetime as dt
import unittest

import fins as F

NOW = dt.datetime(2027, 1, 2, tzinfo=dt.timezone.utc).timestamp()
SEP, DEC25 = (dt.datetime(y, m, 30, tzinfo=dt.timezone.utc).timestamp() for y, m in ((2026, 9), (2025, 12)))


def row(**kw):
    r = dict.fromkeys(F.COLS)
    r.update(name="X", sector="Retail Trade", industry="Apparel", fiscal_period_end_fq=SEP, fiscal_period_end_current=DEC25, net_income_ttm=50e6, net_income_fy=40e6,
             total_revenue_ttm=900e6, total_revenue_yoy_growth_ttm=12.0, cash_f_operating_activities_ttm=70e6, cash_n_short_term_invest_fq=100e6,
             total_debt_fq=250e6, total_equity_fq=300e6)
    r.update(kw)
    return F.mark(r, NOW)


class Mark(unittest.TestCase):
    def test_strong_needs_every_rule(self):
        self.assertEqual(row()["m"], "g")
        for bad in ({"net_income_ttm": -1e6}, {"net_income_fy": -1e6}, {"total_revenue_yoy_growth_ttm": -2.0}, {"cash_f_operating_activities_ttm": -1e6}, {"total_debt_fq": 400e6}):
            self.assertEqual(row(**bad)["m"], "y", bad)

    def test_weak_is_a_loss_that_burns_cash(self):
        self.assertEqual(row(net_income_ttm=-5e6, cash_f_operating_activities_ttm=-5e6)["m"], "r")
        e = row(net_income_fy=-510e6, cash_f_operating_activities_ttm=-645e6)      # IONQ: كسب محاسبي والشغل بيصرف كاش
        self.assertEqual((e["m"], e["fy"]), ("r", -510.0))

    def test_no_sales_yet_is_weak_and_never_strong(self):
        e = row(total_revenue_ttm=None, total_revenue_yoy_growth_ttm=None, net_income_ttm=-9e6, cash_f_operating_activities_ttm=-9e6, total_debt_fq=None)
        self.assertEqual((e["m"], e["nr"]), ("r", 1))
        self.assertEqual(row(total_revenue_ttm=0, total_revenue_yoy_growth_ttm=900.0)["m"], "y")

    def test_bank_is_read_by_profit_not_debt(self):
        b = dict(sector="Finance", industry="Regional Banks", total_debt_fq=9e9, cash_f_operating_activities_ttm=None, total_revenue_yoy_growth_ttm=-5.0, net_income_yoy_growth_ttm=8.0)
        self.assertEqual(row(**b)["m"], "g")
        self.assertNotIn("debt", row(**b))
        self.assertEqual(row(**b, total_equity_fq=900e6)["m"] if "total_equity_fq" not in b else None, "y")
        self.assertEqual(row(**{**b, "net_income_ttm": -1e6})["m"], "r")

    def test_reit_debt_is_compared_with_equity(self):
        r = dict(sector="Finance", industry=F.REIT)
        self.assertEqual(row(**r, total_debt_fq=290e6)["m"], "g")
        self.assertEqual(row(**r, total_debt_fq=310e6)["m"], "y")

    def test_missing_or_old_is_not_rated(self):
        self.assertIsNone(row(total_debt_fq=None)["m"])
        self.assertIsNone(row(total_revenue_yoy_growth_ttm=None)["m"])
        self.assertIsNone(row(net_income_ttm=None, net_income_fy=None)["m"])
        self.assertIsNone(row(net_income_ttm=None, fiscal_period_end_current=NOW - 600 * 86400)["m"])
        self.assertIsNone(row(sector="Finance", industry=F.SHELL, total_revenue_ttm=0)["m"])

    def test_full_year_is_used_when_twelve_months_are_missing(self):
        e = row(cash_f_operating_activities_ttm=None, cash_f_operating_activities_fy=30e6, total_revenue_fy=5e8, total_revenue_yoy_growth_fy=3.0, total_debt_fq=150e6)
        self.assertEqual((e["m"], e["p"], e["end"], e["ni"]), ("g", "fy", "2025-12", 40.0))

    def test_a_thin_answer_does_not_replace_the_file(self):
        with self.assertRaises(RuntimeError):
            F.build([dict.fromkeys(F.COLS, None) | {"name": str(i)} for i in range(5000)], NOW)


if __name__ == "__main__":
    unittest.main()
