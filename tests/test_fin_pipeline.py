# -*- coding: utf-8 -*-
"""المسار الكامل: rank_pool → api_scan بنفس دوال الكود الحقيقية.

بيغطي الغلطة اللي عدّت الـ47 تيست ووصلت main: NameError على finm جوه api_scan.
كل الـI/O الخارجي (ياهو/SEC/bh-rules) متبدّل بدائل ثابتة، لكن الحساب والنشر
بيمشوا في الدوال الحقيقية.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import us_screener as U  # noqa: E402

CFG = {"DEEP_N": 1, "STOP_FLOOR_PCT": 0.02, "RISK_PER_NAME": 25.0, "BOOK_CAPITAL": 500.0,
       "MAX_POS_PCT": 0.25, "LEVELS_PER_SIDE": 3}


def _bars(n=40, start=100.0):
    out = []
    for i in range(n):
        c = start + i * 0.5
        out.append(["2026-11-%02d" % ((i % 28) + 1), c - 0.2, c + 0.6, c - 0.8, c, 1_000_000 + i])
    return out


def _sec_full():
    return {"pm": 0.14, "rg": 0.08, "eg": 0.11, "cr": 1.6, "fcf": 8.4e8, "ocf": 9.9e8,
            "ni": 4.2e9, "eq": 2.0e10, "liab": 8.4e9, "cash": 2.1e9, "shares": 1.5e9}


class FinPipeline(unittest.TestCase):
    def setUp(self):
        self._saved = {k: getattr(U, k) for k in
                       ("one_year_stats", "light_score", "sec_fundamentals", "rules_bridge", "_spy20")}

        def stats(sym):
            return {"high52": 120.0, "atr": 3.0, "above": 2, "bars": _bars()}

        def light(sym, above=None):
            if sym == "AAA":
                return 80.0, {"pm": 0.14, "rg": 0.08, "eg": 0.11, "de": 0.4, "cr": 1.6,
                              "fcf": 8.4e8, "ocf": 9.9e8, "pe": 22.0, "pb": 3.1, "roe": 0.21,
                              "cash": 2.1e9, "above": above, "rsSpy": None}
            return None

        def sec(sym):
            return _sec_full() if sym == "AAA" else None

        def bridge(payload, spy20d, top_n=12):
            rows = []
            for s in payload:
                g = "A" if s["t"] == "AAA" else "C"
                rows.append({"t": s["t"], "newScore": 0.9 if g == "A" else 0.2,
                             "newRank": 0.95 if g == "A" else 0.5, "grade": g, "gradeWhy": [],
                             "plan": {"stop": 94.0, "target": 115.0, "rr": 2.5, "riskPerShare": 6.0,
                                      "maxDays": 20, "capital": 500.0, "targetFrame": "1d"},
                             "fin": 80 if g == "A" else None,
                             "x": {"fin": 80 if g == "A" else None, "finParts": {}}})
            return {"stocks": rows, "top": ["AAA"]}

        U.one_year_stats = stats
        U.light_score = light
        U.sec_fundamentals = sec
        U.rules_bridge = bridge
        U._spy20 = lambda: 1.1

    def tearDown(self):
        for k, v in self._saved.items():
            setattr(U, k, v)

    def _rows(self):
        base = {"name": "Fixture Co", "vol": 2_000_000, "avg": 1_500_000, "rel": 1.3,
                "mcap": 5e9, "dollar": 3e7, "session": "open", "levels": {},
                "pmH": None, "pmL": None, "split": None, "newsChecked": True,
                "dilution": False, "newsNegative": False}
        return [dict(base, t="AAA", price=100.0, chg=1.2),
                dict(base, t="BBB", price=20.0, chg=-0.5, vol=500_000, rel=0.6, mcap=1e9, dollar=1e7)]

    def test_full_path_publishes_fundamentals(self):
        rows = self._rows()
        U.rank_pool(rows, dict(CFG))
        scan = U.api_scan(rows, 1.1)
        stocks = {s["ticker"]: s for s in scan["stocks"]}

        for t, s in stocks.items():
            self.assertIn("fundamentals", s, "الصف %s مش فيه fundamentals" % t)
            self.assertIsInstance(s["fundamentals"], dict)

        a = stocks["AAA"]
        self.assertEqual(a["grade"], "A")
        for k in ("pe", "pb", "roe"):
            self.assertIsNotNone(a["fundamentals"][k], "صف A من غير %s" % k)
        self.assertGreater(a["fundamentals"]["pe"], 0)

        b = stocks["BBB"]
        for k in U.CARD_FIN:
            self.assertIn(k[0], b["fundamentals"], "المفتاح %s لازم يبقى موجود ولو null" % k[0])
            self.assertIsNone(b["fundamentals"][k[0]])

    def test_day_and_year_range_are_on_every_row(self):
        """كارت WM كان بشرط: المدى كان في ملف التحليل العميق (12 سهم) مش في صف اللوحة."""
        stats = U.one_year_stats
        U.one_year_stats = lambda t: dict(stats(t) or {}, high52=120.0, low52=80.0)
        rows = [dict(r, hi=101.0, lo=99.0) for r in self._rows()]
        U.rank_pool(rows, dict(CFG))
        for s in U.api_scan(rows, 1.1)["stocks"]:
            self.assertEqual([s[k] for k in ("dayHigh", "dayLow", "week52High", "week52Low")], [101.0, 99.0, 120.0, 80.0])

    def test_premarket_range_comes_from_todays_bars_only(self):
        import pandas as pd
        idx = pd.DatetimeIndex(["2026-12-21 09:00", "2026-12-22 08:00", "2026-12-22 09:25", "2026-12-22 09:30"], tz="America/New_York")
        bars = pd.DataFrame({"High": [90.0, 101.0, 102.0, 110.0], "Low": [80.0, 100.0, 99.0, 95.0], "Close": [85.0, 100.5, 101.5, 105.0]}, index=idx)
        rows = [{"t": "AAA", "grade": "A"}, {"t": "BBB", "grade": "B"}, {"t": "CCC", "grade": "C"}]
        saved, U._frame_panel = U._frame_panel, lambda tk, kw: {"AAA": bars}
        try:
            n = U.add_premarket_range(rows, U.dt.datetime(2026, 12, 22, 16, 0, tzinfo=U.dt.timezone.utc))
        finally:
            U._frame_panel = saved
        self.assertEqual(n, 1)
        self.assertEqual((rows[0]["pmH"], rows[0]["pmL"]), (102.0, 99.0))
        self.assertNotIn("pmH", rows[1])

    def _scan_with_resistance(self, level):
        """AAA بسعر 100 وATR 3: الستوب على بعد 6 (2 ATR)، مش 2."""
        saved = U.support_resistance, U.target_from_frames
        with_plan = U.rules_bridge

        def bridge_without_target(*a, **k):       # زي bh-rules الحقيقي: مفيش هدف من السيرفر = plan فاضية
            out = with_plan(*a, **k)
            for z in out["stocks"]:
                z.update(plan=None, atr=3.0)
            return out
        U.rules_bridge = bridge_without_target
        U.support_resistance = lambda *a, **k: ([], [[level, 1]])
        U.target_from_frames = lambda p, stop, fr: (
            {"target": level, "rr": (level - p) / (p - stop), "frame": "1d"}
            if (level - p) / (p - stop) >= 2 else None)
        try:
            rows = self._rows()
            U.rank_pool(rows, dict(U.CONFIG, **CFG))
            return {s["ticker"]: s for s in U.api_scan(rows, 1.1)["stocks"]}["AAA"]
        finally:
            U.support_resistance, U.target_from_frames = saved
            U.rules_bridge = with_plan

    def test_no_plan_reason_uses_the_real_stop(self):
        a = self._scan_with_resistance(106.0)
        self.assertIsNone(a["plan"])
        self.assertIn("1:1.00 ", a["planWhy"], "الستوب 2 ATR = 6، والمقاومة على بعد 6")

    def test_a_row_with_a_plan_has_no_no_plan_reason(self):
        a = self._scan_with_resistance(115.0)
        self.assertEqual(a["plan"]["target"], 115.0)
        self.assertFalse(a["planWhy"])
        self.assertFalse(a.get("noTarget"))

    def test_next_earnings_is_published(self):
        """تاريخ النتايج الجاية بيتنشر مع كل صف — الكروت التلاتة بتقراه من البايلود."""
        U.EARN_DATES.clear()
        U.EARN_DATES["AAA"] = "2027-02-03"
        try:
            rows = self._rows()
            U.rank_pool(rows, dict(CFG))
            scan = U.api_scan(rows, 1.1)
            stocks = {s["ticker"]: s for s in scan["stocks"]}
            self.assertIn("nextEarnings", stocks["AAA"])
            self.assertEqual(stocks["AAA"]["nextEarnings"], "2027-02-03")
            self.assertIsNone(stocks["BBB"]["nextEarnings"], "اللي مالهوش تاريخ بيبقى null مش مخفي")
        finally:
            U.EARN_DATES.clear()

    def test_next_earnings_date_from_info(self):
        import datetime as _dt
        fut = _dt.datetime.now(_dt.timezone.utc) + _dt.timedelta(days=12)
        self.assertEqual(U.next_earnings_date({"earningsTimestampStart": fut.timestamp()}),
                         fut.astimezone(U.ET).date().isoformat())
        old = _dt.datetime.now(_dt.timezone.utc) - _dt.timedelta(days=40)
        self.assertIsNone(U.next_earnings_date({"earningsTimestamp": old.timestamp()}),
                          "تاريخ فات مش نتايج جاية")
        self.assertIsNone(U.next_earnings_date({}))


    def test_most_active_plan_stops_at_the_first_daily_support(self):
        cfg = dict(U.CONFIG, **CFG)
        plan = lambda px, dS, dR=(): U.ma_plan(px, {"dS": [(v, 1) for v in dS], "dR": [(v, 1) for v in dR]}, cfg)
        # ستوب 5%: 5 أسهم، خسارة 25$، والهدف مكسب 50$ = 110
        p, why = plan(100.0, [90.0, 95.0], [110.0, 125.0])
        self.assertIsNone(why)
        self.assertEqual((p["entry"], p["stop"], p["target"], p["rr"]), (100.0, 95.0, 110.0, 2.0))
        self.assertEqual((p["size"]["shares"], p["size"]["capital"], p["size"]["risk"], p["riskBudget"]), (5, 500.0, 25.0, 25.0))
        # مقاومة مكسبها بين 50$ و100$ هي الهدف، وأبعد من 100$ الهدف يرجع 50$
        self.assertEqual([plan(100.0, [95.0], [r])[0]["target"] for r in (114.0, 120.0, 120.5)], [114.0, 120.0, 110.0])
        # ستوب قريب: المكسب لسه 50$
        self.assertEqual(plan(100.0, [99.0])[0]["target"], 110.0)
        # ستوب 10%: 2.5 بتبقى 3 أسهم وخسارة 30$، فالهدف ضعف الخسارة
        w = plan(100.0, [90.0])[0]
        self.assertEqual((w["size"]["shares"], w["size"]["risk"], w["size"]["by"], w["target"]), (3, 30.0, "risk", 120.0))
        for args, word in (((100.0, [95.0], [109.0]), "مقاومة قبل الهدف: 109.00"), ((100.0, [74.0]), "الستوب بعيد"),
                           ((900.0, [840.0]), "السهم غالي"), ((100.0, []), "دعم")):
            none, why = plan(*args)
            self.assertIsNone(none)
            self.assertIn(word, why)

    def test_gainers_gain_rule_matches_most_active(self):
        """Gainers بياخد الهدف وعدد الأسهم من BHMA.gainPlan: لازم يطلع نفس خطة ma_plan على نفس الدخول والستوب والمقاومات."""
        import json
        import subprocess
        cases = [(9.0, 8.4, [10.8]), (9.0, 8.4, []), (9.0, 8.4, [12.0]), (9.0, 8.4, [9.8, 10.8]), (3.17, 2.8, [4.1]), (18.4, 18.1, [20.31]), (1.52, 1.31, [])]
        js = "const M=require('./bh-ma.js');console.log(JSON.stringify(%s.map(a=>M.gainPlan(...a))))" % json.dumps(cases)
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        page = json.loads(subprocess.check_output(["node", "-e", js], cwd=root))
        for (e, s, res), got in zip(cases, page):
            p, _ = U.ma_plan(e, {"dS": [(s, 1)], "dR": [(r, 1) for r in res]}, dict(U.CONFIG, **CFG))
            self.assertEqual((p["target"], p["size"]["shares"]) if p else None, (got["target"], got["shares"]) if "target" in got else None, (e, s, res))

    def test_most_active_size_matches_the_page(self):
        """السيرفر والصفحة لازم يطلعوا نفس الحجم والخسارة والتكلفة."""
        import json
        import subprocess
        pairs = [(65.9, 51.65), (41.56, 39.79), (6.09, 6.01), (10.78, 9.573), (612.4, 580.0), (2.31, 1.75)]
        js = ("const M=require('./bh-ma.js');console.log(JSON.stringify([M.RULES,%s.map(([e,s])=>{const p=M.plan({maPlan:{entry:e,stop:s,target:e*9}});"
              "return [p.shares,p.loss,p.capital,p.cost]})]))" % json.dumps(pairs))
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        rules, page = json.loads(subprocess.check_output(["node", "-e", js], cwd=root))
        for k in ("maxLoss", "size", "minPos", "hardLoss", "hardSize", "gain", "gainMax"):
            self.assertEqual(rules[k], U.MA_RULE[k], k)
        for (e, s), got in zip(pairs, page):
            z = U._plan_size(e, e - s, U.CONFIG, U.MA_RULE["maxLoss"])
            for a, b in zip((z["shares"], z["risk"], z["capital"], z["est_round_trip_cost"]), got):
                self.assertAlmostEqual(a, b, delta=0.011, msg=str((e, s)))
            self.assertEqual(z["shares"], int(z["shares"]))

    def test_the_gate_checks_the_most_active_stop(self):
        import verify_page as V
        row = {"ticker": "AAA", "price": 100.0, "atr": 4.0, "levels": {"dS": [[95.0, 2]], "dR": []},
               "maPlan": {"entry": 100.0, "stop": 95.0, "target": 112.0, "rr": 2.4}}
        bad = dict(row, maPlan=dict(row["maPlan"], stop=94.0, target=113.0, rr=2.17))
        stop = lambda r: [f for f in V.check_file("data/api/scan.json", {"rulesVersion": 2, "stocks": [r]})[0] if f["field"] in ("maPlan.stop", "stop", "rr", "target")]
        self.assertEqual(stop(row), [])
        self.assertEqual([f["field"] for f in stop(bad)], ["maPlan.stop"])
        size = lambda budget, sh: [f["field"] for f in V.check_file("data/api/scan.json", {"rulesVersion": 2, "stocks": [
            dict(row, maPlan=dict(row["maPlan"], riskBudget=budget, size={"shares": sh}))]})[0] if f["field"] == "maPlan.size"]
        tgt = lambda target, dR: [f["field"] for f in V.check_file("data/api/scan.json", {"rulesVersion": 2, "stocks": [dict(
            row, levels={"dS": [[95.0, 2]], "dR": dR}, maPlan=dict(row["maPlan"], target=target, rr=(target - 100) / 5, targetRule="gain50-100", size={"shares": 5}))]})[0] if f["field"] == "maPlan.target"]
        self.assertEqual((tgt(110.0, [[110.0, 1]]), tgt(110.0, [[108.0, 1]]), tgt(109.0, [])), ([], ["maPlan.target"], ["maPlan.target"]))
        self.assertEqual((size(25.0, 5), size(25.0, 7), size(25.0, 4.5), size(50.0, 7)), ([], ["maPlan.size"], ["maPlan.size"], []))

    def test_levels_for_most_active_change_no_grade_plan_or_score(self):
        """المستويات اللي بتنشر لمرشحي الأكثر نشاطاً عرض بس: مفيش تقدير ولا خطة ولا درجة اتغيّرت."""
        def rows():
            r = self._rows()
            for x in r:                      # الاتنين مرشحين لقاعدة النشاط
                x["dollar"] = 3e8
                x["rel"] = 2.0
                x["chg"] = 5.0
            return r
        a, b = rows(), rows()
        U.rank_pool(a, dict(CFG))
        real = U._ma_candidate
        U._ma_candidate = lambda r: False        # من غير المستويات بتاعة الأكثر نشاطاً
        try:
            U.rank_pool(b, dict(CFG))
        finally:
            U._ma_candidate = real
        for x, y in zip(a, b):
            for k in ("grade", "gradeWhy", "plan", "score", "rulesFin", "newScore", "newRank", "atrPct", "hi52"):
                self.assertEqual(x.get(k), y.get(k), "%s اتغيّر في %s" % (k, x["t"]))
        # والفرق الوحيد المسموح: المستويات نفسها
        self.assertTrue(all(r.get("levels") for r in a), "المستويات مش اتنشرت للمرشحين")
        ctrl = {r["t"]: bool(r.get("levels")) for r in b}
        self.assertTrue(ctrl["AAA"], "صف A لازم يفضل له مستويات زي الأول")
        self.assertFalse(ctrl["BBB"], "المستويات ظهرت لسهم C في المجموعة الضابطة")

    def test_ma_candidate_matches_the_page_rule(self):
        row = {"price": 10.0, "dollar": 2e8, "rel": 1.5, "chg": 5.0}
        self.assertTrue(U._ma_candidate(row))
        self.assertFalse(U._ma_candidate(dict(row, price=1.9)))
        self.assertFalse(U._ma_candidate(dict(row, dollar=1e8)))
        self.assertTrue(U._ma_candidate(dict(row, dollar=4e7, dollarToday=3e8)), "فلوس دخلت النهارده على سهم متوسطه قليل")
        self.assertFalse(U._ma_candidate(dict(row, dollar=4e7, dollarToday=1e8)))
        self.assertFalse(U._ma_candidate(dict(row, rel=0.9)))
        self.assertFalse(U._ma_candidate(dict(row, chg=-2.9)))
        self.assertTrue(U._ma_candidate(dict(row, chg=-4.0)))



if __name__ == "__main__":
    unittest.main()
