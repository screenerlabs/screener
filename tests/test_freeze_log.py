# -*- coding: utf-8 -*-
"""سجل التجميد: جلسة من توقيت البيانات، ممنوع overwrite، والتخزين بيفضل بين النشرات."""
import datetime as dt
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import freeze_log as F  # noqa: E402


def payload(gen, session="open", tickers=("AAA", "BBB")):
    rows = []
    for i, t in enumerate(tickers):
        rows.append({"ticker": t, "grade": "A" if i == 0 else "C", "fin": 90 - i * 35,
                     "price": 100.0 if i == 0 else 20.0,
                     "plan": {"target": 110.0, "stop": 95.0} if i == 0 else None})
    return {"generated_at": gen, "session": session, "stocks": rows}


OPEN_22 = payload("2026-12-22T15:00:00Z")            # 10:00 نيويورك الثلاثاء 22 ديسمبر
CLOSED_21 = payload("2026-12-21T22:43:00Z", "closed")  # 17:43 نيويورك الاثنين 21 ديسمبر
WHEN_CAIRO_22 = dt.datetime(2026, 12, 22, 0, 43, tzinfo=dt.timezone.utc)   # 02:43 القاهرة


def w(site, pay, build, *a, **kw):
    """الكتابة بتم في مخزن دائم جوه مجلد التيست، وبتتنسخ لمجلد الموقع."""
    return F.write(site, pay, build, *a, store=os.path.join(site, "store"), **kw)


class SessionDate(unittest.TestCase):
    def test_session_date_comes_from_the_data_not_the_cairo_day(self):
        """البيانات بتاعة 21 ديسمبر: الجلسة 2026-12-21 حتى لو الكتابة بعد نص الليل بالقاهرة."""
        self.assertEqual(F.session_date(CLOSED_21), "2026-12-21")
        snap = F.snapshot(CLOSED_21, "abc1234", WHEN_CAIRO_22)
        self.assertEqual(snap["session"], "2026-12-21")
        self.assertEqual(snap["rows"][0]["session"], "2026-12-21")
        self.assertEqual(snap["rows"][0]["at_cairo"][:10], "2026-12-22")   # العرض بس
        self.assertEqual(snap["rows"][0]["at_utc"], "2026-12-22T00:43:00Z")

    def test_session_date_skips_weekends(self):
        self.assertEqual(F.session_date(payload("2026-12-19T15:00:00Z")), "2026-12-18")

    def test_no_generated_at_means_no_session(self):
        self.assertIsNone(F.session_date({"stocks": []}))
        self.assertIsNone(F.session_date({"generated_at": "مش تاريخ"}))


class Write(unittest.TestCase):
    def test_closed_session_is_skipped_not_recorded(self):
        with tempfile.TemporaryDirectory() as d:
            path, why = w(d, CLOSED_21, "abc1234", WHEN_CAIRO_22)
            self.assertIsNone(path)
            self.assertIn("مش جلسة شغالة", why)
            self.assertEqual(F.index_files(os.path.join(d, "store")), [])

    def test_open_session_writes_the_session_file_with_the_row_fields(self):
        with tempfile.TemporaryDirectory() as d:
            path, why = w(d, OPEN_22, "abc1234")
            self.assertIsNone(why)
            self.assertEqual(os.path.basename(path), "2026-12-22.01.json")
            snap = json.load(open(path, encoding="utf-8"))
            self.assertEqual(snap["session"], "2026-12-22")
            self.assertEqual(snap["market"], "US")
            self.assertEqual(snap["state"], "open")
            r = snap["rows"][0]
            for k in ("at_utc", "at_cairo", "t", "market", "session", "grade", "fin", "price", "build", "generated_at"):
                self.assertIn(k, r)
            self.assertEqual(r["build"], "abc1234")
            self.assertEqual(r["generated_at"], "2026-12-22T15:00:00Z")

    def test_same_session_is_not_recorded_twice(self):
        with tempfile.TemporaryDirectory() as d:
            p1, _ = w(d, OPEN_22, "abc1234")
            before = open(p1, encoding="utf-8").read()
            p2, why = w(d, OPEN_22, "abc1234")
            self.assertIsNone(p2)
            self.assertIn("متسجلة خلاص", why)
            self.assertEqual(open(p1, encoding="utf-8").read(), before, "الملف الأول اتغيّر")
            self.assertEqual(len([n for n in os.listdir(os.path.join(d, "data", "freeze")) if n != "index.json"]), 1)

    def test_an_older_session_is_refused_after_a_newer_one(self):
        with tempfile.TemporaryDirectory() as d:
            w(d, OPEN_22, "abc1234")
            old = payload("2026-12-18T15:00:00Z")
            path, why = w(d, old, "abc1234")
            self.assertIsNone(path)
            self.assertIn("أقدم", why)

    def test_existing_file_is_never_truncated(self):
        with tempfile.TemporaryDirectory() as d:
            folder = os.path.join(d, "store")
            os.makedirs(folder)
            first = os.path.join(folder, "2026-12-22.01.json")
            with open(first, "w", encoding="utf-8") as f:
                f.write("محتوى قديم ممنوع يتلمس")
            before = open(first, encoding="utf-8").read()
            path, why = w(d, OPEN_22, "abc1234", market="EG")
            self.assertIsNone(why)
            self.assertTrue(os.path.basename(path).endswith(".02.json"))
            self.assertEqual(open(first, encoding="utf-8").read(), before)
            self.assertEqual(os.path.dirname(path), folder, "الكتابة لازم تكون في المخزن الدائم مش مجلد الموقع")


class Durability(unittest.TestCase):
    """نشرين ورا بعض: التاني بياخد ملفات الأول من الحي ومايعيدش تسجيل نفس الجلسة."""

    def _live_fetch(self, folder, extra=None):
        files = {n: open(os.path.join(folder, n), "rb").read()
                 for n in os.listdir(folder) if n.endswith(".json")}
        if extra:
            files.update(extra)

        def fetch(url):
            name = url.rsplit("/", 1)[-1]
            if name == "index.json":
                return json.dumps({"files": sorted(files)}).encode()
            return files.get(name)
        return fetch

    def test_second_publish_keeps_the_first_record(self):
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            pa, _ = w(a, OPEN_22, "buildA")
            body_a = open(pa, encoding="utf-8").read()
            got, skipped, err = F.carry(os.path.join(b, "data", "freeze"), "https://example.test", fetch=self._live_fetch(os.path.join(a, "data", "freeze")))
            self.assertIsNone(err)
            self.assertEqual(got, 1)
            carried = os.path.join(b, "data", "freeze", "2026-12-22.01.json")
            self.assertEqual(open(carried, encoding="utf-8").read(), body_a)
            pb, why = w(b, OPEN_22, "buildB")
            self.assertIsNone(pb, "النشر التاني سجل نفس الجلسة تاني")
            self.assertIn("متسجلة خلاص", why)
            self.assertEqual(open(carried, encoding="utf-8").read(), body_a)

    def test_carry_skips_a_snapshot_that_is_not_a_live_session(self):
        with tempfile.TemporaryDirectory() as d:
            bad = {"session": "2026-12-22", "state": "closed", "rows": []}
            bad2 = {"session": "2026-12-20", "state": "open", "rows": []}   # اسمه مش تاريخ جلسته
            fetch = self._live_fetch(d, extra={"2026-12-22.01.json": json.dumps(bad).encode(),
                                               "2026-12-21.01.json": json.dumps(bad2).encode()})
            got, skipped, err = F.carry(os.path.join(d, "data", "freeze"), "https://example.test", fetch=fetch)
            self.assertIsNone(err)
            self.assertEqual(got, 0)
            self.assertEqual(sorted(skipped), ["2026-12-21.01.json", "2026-12-22.01.json"])
            self.assertFalse(os.path.exists(os.path.join(d, "data", "freeze", "2026-12-22.01.json")))

    def test_carry_without_a_published_log_is_not_an_error(self):
        with tempfile.TemporaryDirectory() as d:
            got, skipped, err = F.carry(os.path.join(d, "data", "freeze"), "https://example.test", fetch=lambda url: None)
            self.assertEqual((got, skipped, err), (0, [], None))


class Compare(unittest.TestCase):
    def test_first_per_day_keyed_by_market_session_and_ticker(self):
        with tempfile.TemporaryDirectory() as d:
            w(d, OPEN_22, "abc1234")
            w(d, OPEN_22, "abc1234")
            rows = F.first_per_day(F.load_all(d))
            self.assertEqual(len(rows), 2, "السهم اتحسب مرتين")
            self.assertTrue(all(r["session"] == "2026-12-22" for r in rows))

    def test_performance_needs_ten_samples(self):
        with tempfile.TemporaryDirectory() as d:
            w(d, OPEN_22, "abc1234")
            res = F.performance(F.load_all(d), lambda t, s: 105.0, lambda s: 0.01)
            self.assertIsNone(res["A"]["avg"])
            self.assertIn("مش متاح", res["A"]["why"])

    def test_plan_outcome_target_vs_stop(self):
        rows = [{"t": "AAA", "session": "2026-12-22", "plan": {"target": 110, "stop": 95}},
                {"t": "BBB", "session": "2026-12-22", "plan": {"target": 25, "stop": 18}}]
        out = F.plan_outcome(rows, lambda t, s: 112.0 if t == "AAA" else 17.0)
        self.assertEqual(out["target"], 1)
        self.assertEqual(out["stop"], 1)

class FinCoverage(unittest.TestCase):
    """مصدر المالية وعدد الوقائع: بيتكتبوا في الصفوف الجديدة، والقارئ بيفهم الغياب."""

    def test_snapshot_carries_the_two_fields(self):
        pay = payload("2026-12-22T15:00:00Z")
        pay["stocks"][0]["finSource"] = "sec"
        pay["stocks"][0]["finFacts"] = 6
        pay["stocks"][1]["finSource"] = "yahoo"
        pay["stocks"][1]["finFacts"] = 4
        snap = F.snapshot(pay, "abc1234")
        self.assertEqual(snap["rows"][0]["finSource"], "sec")
        self.assertEqual(snap["rows"][0]["finFacts"], 6)
        self.assertEqual(snap["rows"][1]["finSource"], "yahoo")
        self.assertEqual(snap["rows"][1]["finFacts"], 4)

    def test_a_row_without_the_fields_does_not_break_the_reader(self):
        old = {"session": "2026-12-21", "market": "US", "rows": [
            {"t": "AAA", "grade": "A", "price": 100.0, "session": "2026-12-21"},
            {"t": "BBB", "grade": "C", "price": 20.0, "session": "2026-12-21"}]}
        rows = F.first_per_day([old])
        self.assertEqual(len(rows), 2)
        self.assertEqual(F.row_fin(rows[0]), (None, None))
        self.assertEqual(F.stable_sec_tickers(rows), set(), "صف من غير الحقلين مايدخلش شريحة SEC")
        res = F.performance([old], lambda t, s: 110.0, lambda s: 0.01, min_samples=1)
        self.assertIsNotNone(res["A"]["avg"])
        self.assertIsNone(res["stable_sec"]["A"]["avg"])
        self.assertEqual(res["stable_sec"]["tickers"], 0)

    def test_unknown_source_value_is_treated_as_not_available(self):
        self.assertEqual(F.row_fin({"finSource": "bloomberg", "finFacts": 3}), (None, 3))  # المصدر مجهول، العدد مقروء
        self.assertEqual(F.row_fin({"finSource": "sec", "finFacts": "6"}), ("sec", None))

    def test_sec_and_yahoo_rows_land_in_the_right_slices(self):
        rows = []
        for i in range(6):                       # SEC ثابت التغطية
            rows.append({"t": "S%d" % i, "grade": "A", "price": 100.0, "session": "2026-12-22",
                         "finSource": "sec", "finFacts": 6})
        for i in range(6):                       # ياهو
            rows.append({"t": "Y%d" % i, "grade": "A", "price": 100.0, "session": "2026-12-22",
                         "finSource": "yahoo", "finFacts": 4})
        snaps = [{"session": "2026-12-22", "market": "US", "rows": rows}]
        res = F.performance(snaps, lambda t, s: 110.0, lambda s: 0.01, min_samples=5)
        self.assertEqual(res["A"]["n"], 12)
        self.assertEqual(res["stable_sec"]["A"]["n"], 6)
        self.assertEqual(res["stable_sec"]["tickers"], 6)

    def test_a_changed_facts_count_drops_the_ticker_from_the_stable_slice(self):
        snaps = [
            {"session": "2026-12-22", "market": "US", "rows": [
                {"t": "S1", "grade": "A", "price": 100.0, "session": "2026-12-22", "finSource": "sec", "finFacts": 6},
                {"t": "S2", "grade": "A", "price": 100.0, "session": "2026-12-22", "finSource": "sec", "finFacts": 6}]},
            {"session": "2026-12-23", "market": "US", "rows": [
                {"t": "S1", "grade": "A", "price": 101.0, "session": "2026-12-23", "finSource": "sec", "finFacts": 6},
                {"t": "S2", "grade": "A", "price": 101.0, "session": "2026-12-23", "finSource": "sec", "finFacts": 5}]}]
        self.assertEqual(F.stable_sec_tickers(F.first_per_day(snaps)), {"S1"})

    def test_the_restored_artifact_is_untouched(self):
        """ملف 21 ديسمبر المسترجع ما بيتعدلش — immutable."""
        import hashlib
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            "data", "freeze", "2026-12-21.01.json")
        self.assertTrue(os.path.exists(path), "الملف المسترجع مش موجود")
        h = hashlib.sha256(open(path, "rb").read()).hexdigest()
        self.assertEqual(h, "cd7901fc7d2a6f3a33ab739aa9dcf58bcd1bdd57de39f4ac7074a249dcd97e67")



if __name__ == "__main__":
    unittest.main()
