#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""قرار النشر: هل التشغيل ده ينشر ولا لأ.

قاعدتين:
1) الرن لازم يكون على آخر كوميت في main — لو main اتقدّم بعده، ما ينشرش.
2) ما ينزلش كوميت أقدم من النسخة اللي بتتخدم فعلاً (version.json) — المقارنة
   بترتيب الكوميتات من GitHub نفسه (compare API)، مش من git المحلي، لأن
   actions/checkout بيجيب نسخة shallow وgit fetch --depth بيفشل فيها.
"""


def decide(sha, live, head, cmp_status):
    """(publish, reason). cmp_status من compare API: ahead/behind/identical/diverged أو None لو فشل."""
    if head and sha and sha != head:
        return False, "الكوميت بتاع الرن %s مش آخر كوميت على main (%s)" % (sha, head)
    if live == "__unreadable__":
        return False, "مش قادر أقرا النسخة الحية (version.json) — مش بننشر وأنا مش متأكد"
    if live and live != sha:
        if cmp_status in ("ahead", "identical", "diverged"):
            return False, "النسخة الحية %s مش قبل %s (compare=%s) — ممنوع ننزل نسخة أقدم" % (live, sha, cmp_status)
        if cmp_status is None:
            return False, "ماقدرتش أتأكد إن %s بعد النسخة الحية %s — مش بننشر وأنا مش متأكد" % (sha, live)
    return True, ""
