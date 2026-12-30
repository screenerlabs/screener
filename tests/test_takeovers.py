# -*- coding: utf-8 -*-
"""علامة الاستحواذ وسعر العرض (takeovers.py). الجمل من إفصاحات حقيقية."""
import datetime as dt
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import filings_feed as FF  # noqa: E402
import takeovers as T  # noqa: E402

NOW = dt.datetime(2026, 12, 30, 12, tzinfo=dt.timezone.utc)
quiet = lambda *a: None
MA = "Agreement and Plan of Merger. "
BILL = MA + "If the Merger is completed, you will be entitled to receive $63.25 in cash, without interest and less any applicable withholding taxes, " \
    "for each share of Company Common Stock you own. The closing price of our common stock was $49.10 per share in cash markets. " \
    "The Company will pay a termination fee of $180.5 million in cash."
LIND = MA + "Merger Sub will merge with and into the Company. Stockholders will receive $41.00 per share in cash."
QGEN = "EQT announces a tender offer. Shareholders will receive EUR 46.50 per QIAGEN share in cash."


def rec(*rows):
    """(form, filed, items, acc)"""
    return {"form": [r[0] for r in rows], "filingDate": [r[1] for r in rows], "items": [r[2] for r in rows],
            "accessionNumber": [r[3] for r in rows], "primaryDocument": [r[3] + ".htm" for r in rows]}


def run(rows, texts, d=None, prices=None, index=()):
    """يرجّع (المكتوب، الروابط اللي اتطلبت)."""
    d, asked = d or tempfile.mkdtemp(), []

    def text(u):
        asked.append(u.rsplit("/", 1)[1])
        v = texts[asked[-1].replace(".htm", "")]
        if isinstance(v, Exception):
            raise v
        return "<html><style>$9.99 in cash per share</style><p>%s</p></html>" % v
    k = T.Takeovers(d, NOW)
    k.note("X", rec(*rows), 7)
    k.resolve(text, lambda u: {"directory": {"item": [{"name": n} for n in index]}}, prices=prices, log=quiet)
    out = {}

    def write(p, j):
        out.update(json.loads(json.dumps(j)))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as f:
            json.dump(j, f)
    k.save(write)
    return out, asked, d


class Offer(unittest.TestCase):
    def test_real_wordings(self):
        for text, want in ((BILL, (63.25, "USD")), (LIND, (41.0, "USD")), (QGEN, (46.5, "EUR"))):
            self.assertEqual(T.offer(text)[:2], want)

    def test_raised_offer_is_the_new_price(self):
        t = MA + "Holders have the right to receive $27.00 per share in cash. The amendment increases the consideration from $27.00 to $30.00 per share in cash."
        self.assertEqual(T.offer(t)[0], 30.0)

    def test_cash_and_stock_and_two_equal_prices_have_no_price(self):
        self.assertIsNone(T.offer("each share will be converted into the right to receive $20.00 in cash and 0.4521 shares of Parent stock")[0])
        self.assertIsNone(T.offer("holders will receive $20.00 per share in cash. " + "x " * 200 + "holders will receive $24.00 per share in cash.")[0])

    def test_the_contingent_amount_is_not_the_offer(self):
        t = MA + "holders have the right to receive (i) $128.00 in cash per share and (ii) one contingent value right per Share, " \
            "representing the right to receive a contingent payment in cash equal to $14.00 per share."
        self.assertEqual(T.offer(t)[::2], (128.0, True))

    def test_old_proposals_in_the_background_do_not_win(self):
        old = "Party B submitted a proposal to acquire all shares at a purchase price of $7.55 per share in cash. " + "x " * 200
        final = MA + "each share of Company Common Stock will be converted into the right to receive $7.75 per share in cash. " + "x " * 200
        self.assertEqual(T.offer(final + old * 5)[0], 7.75)
        self.assertIsNone(T.offer(final + old.replace("to acquire", "under which holders have the right to receive for") .replace("at a purchase price of ", "") * 5)[0])

    def test_contingent_right_is_flagged(self):
        self.assertEqual(T.offer("the right to receive $12.00 per share in cash, plus one contingent value right")[::2], (12.0, True))


class Deals(unittest.TestCase):
    def test_price_link_and_the_filing_is_read_once(self):
        rows = [("DEFM14A", "2026-12-29", "", "a-1")]
        out, asked, d = run(rows, {"a-1": BILL}, prices={"X": 61.69})
        s = out["stocks"]["X"]
        self.assertEqual((s["price"], s["currency"], s["target"], s["form"], s["url"]),
                         (63.25, "USD", True, "DEFM14A", "https://www.sec.gov/Archives/edgar/data/7/a1/a-1.htm"))
        out, asked, _ = run(rows, {}, d)
        self.assertEqual((asked, out["stocks"]["X"]["price"]), ([], 63.25))

    def test_announcement_day_needs_the_company_to_be_the_target(self):
        rows = [("DEFA14A", "2026-12-01", "", "p-1"), ("8-K", "2026-11-30", "1.01,9.01", "k-1")]
        self.assertEqual(run(rows, {"k-1": LIND})[0]["stocks"]["X"]["price"], 41.0)
        buyer = LIND.replace("into the Company", "into Target")
        self.assertEqual(run(rows, {"k-1": buyer})[0]["stocks"], {})
        self.assertEqual(run(rows[1:], {})[0]["stocks"], {})          # 8-K من غير DEFA14A: مش بيتقرا أصلاً

    def test_announced_cash_and_stock_deal_is_marked_without_a_price(self):
        t = MA + "Merger Sub will merge with and into the Company. Each share will be converted into the right to receive $17.25 in cash and 0.0856 of a share of Parent."
        s = run([("DEFA14A", "2026-12-01", "", "p-1"), ("8-K", "2026-12-01", "1.01", "k-1")], {"k-1": t})[0]["stocks"]["X"]
        self.assertEqual((s["price"], s["target"]), (None, True))

    def test_price_in_the_exhibit(self):
        out, asked, _ = run([("SC14D9C", "2026-10-22", "", "c-1")], {"c-1": "cover page", "x_ex9902": QGEN}, index=["c-1.htm", "x_ex9902.htm", "logo.jpg"])
        self.assertEqual((out["stocks"]["X"]["currency"], asked), ("EUR", ["c-1.htm", "x_ex9902.htm"]))

    def test_buyer_gets_no_price_and_a_neutral_mark_until_it_closes(self):
        t = BILL + " Proposal to approve the issuance of shares of common stock."
        s = run([("DEFM14A", "2026-10-01", "", "b-1")], {"b-1": t})[0]["stocks"]["X"]
        self.assertEqual((s["price"], s["target"]), (None, False))
        self.assertEqual(run([("8-K", "2026-11-01", "2.01", "z"), ("DEFM14A", "2026-10-01", "", "b-1")], {"b-1": t})[0]["stocks"], {})
        self.assertEqual(run([("8-K", "2026-11-01", "1.02,2.01", "z"), ("DEFM14A", "2026-10-01", "", "b-1")], {"b-1": t, "z": "loan repaid"})[0]["stocks"], {})

    def test_a_tender_silent_for_months_is_over(self):
        self.assertEqual(run([("SC 14D9/A", "2026-06-15", "", "f-1")], {})[0]["stocks"], {})

    def test_terminated_deal_is_dropped_but_a_closed_loan_is_not_a_termination(self):
        rows = [("8-K", "2026-12-01", "1.02", "e-1"), ("DEFM14A", "2026-10-01", "", "b-1")]
        self.assertEqual(run(rows, {"e-1": "The parties agreed to terminate the Merger Agreement.", "b-1": BILL})[0]["stocks"], {})
        self.assertIn("X", run(rows, {"e-1": "The Credit Agreement was repaid and terminated.", "b-1": BILL})[0]["stocks"])

    def test_unread_filing_is_not_no_deal_and_keeps_the_old_reading(self):
        out, _, d = run([("DEFM14A", "2026-12-01", "", "a-1")], {"a-1": OSError("403")})
        self.assertEqual((out["stocks"], list(out["unread"])), ({}, ["X"]))
        run([("PREM14A", "2026-12-01", "", "a-1")], {"a-1": BILL}, d)
        out, _, _ = run([("DEFM14A", "2026-12-20", "", "a-2"), ("PREM14A", "2026-12-01", "", "a-1")], {"a-2": OSError("403")}, d)
        self.assertEqual((out["stocks"]["X"]["price"], list(out["unread"])), (63.25, ["X"]))

    def test_a_price_far_from_the_market_is_not_published(self):
        s = run([("DEFM14A", "2026-12-29", "", "a-1")], {"a-1": BILL}, prices={"X": 6.3})[0]["stocks"]["X"]
        self.assertEqual((s["price"], s["target"]), (None, False))

    def test_no_deal_forms_and_the_feed_passes_the_same_response(self):
        with tempfile.TemporaryDirectory() as d:
            deals = T.Takeovers(d, NOW)
            f, asked = FF.Feed(d, NOW, deals), []
            f.refresh(["A"], [], set(), lambda t: 5, lambda u: asked.append(u) or {"filings": {"recent": rec(("DEFM14A", "2026-12-29", "", "a"))}}, log=quiet)
            self.assertEqual((len(asked), deals.seen["A"][0], len(deals.seen["A"][1])), (1, 5, 1))
        self.assertEqual(run([("10-Q", "2026-11-01", "", "q"), ("SC TO-T", "2026-11-01", "", "t")], {})[0]["stocks"], {})


if __name__ == "__main__":
    unittest.main()
