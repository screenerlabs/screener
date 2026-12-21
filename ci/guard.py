#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""قرار النشر: هل التشغيل ده ينشر ولا لأ.

القواعد:
1) لو main اتقدّم بعد كوميت الرن: مسموح بس لو كل الملفات اللي اتغيرت بينهم جوه data/.
   أي ملف تاني (كود، workflows، إعدادات) = وقوف. القايمة السوداء دي مقصودة: أي ملف
   جديد مش معروف بيتوقف، مش بيعدي.
2) ما ينزلش كوميت أقدم من النسخة اللي بتتخدم فعلاً (version.json)، والمقارنة بترتيب
   الكوميتات من GitHub (compare API) مش من git المحلي (checkout بيجي shallow).
3) أي حالة مش متأكد منها (مفيش files، قايمة فاضية، رد ناقص) = وقوف.
"""

DATA_PREFIX = "data/"
MAX_FILES = 300   # compare API بيرجّع 300 ملف كحد أقصى — لو وصلناها يبقى الرد مقطوع


def decide(sha, live, head, cmp_status, files=None):
    """(publish, reason). files = مسارات الملفات اللي اتغيرت بين sha وhead، أو None لو مش معروفة."""
    if head and sha and sha != head:
        if not files:
            return False, "main اتقدّم لـ%s والملفات اللي اتغيرت مش معروفة — مش بننشر وأنا مش متأكد" % head
        if len(files) >= MAX_FILES:
            return False, ("main اتقدّم لـ%s وقايمة الملفات المتغيرة وصلت %d (حد compare API) — "
                           "القايمة ناقصة ومحتاجة رن جديد على آخر main" % (head, len(files)))
        outside = [f for f in files if not str(f).startswith(DATA_PREFIX)]
        if outside:
            return False, ("main اتقدّم لـ%s واتغيرت ملفات بره data/: %s — لازم رن جديد على آخر main"
                           % (head, ", ".join(outside[:6])))
    if live == "__unreadable__":
        return False, "مش قادر أقرا النسخة الحية (version.json) — مش بننشر وأنا مش متأكد"
    if live and live != sha:
        if cmp_status in ("ahead", "identical", "diverged"):
            return False, "النسخة الحية %s مش قبل %s (compare=%s) — ممنوع ننزل نسخة أقدم" % (live, sha, cmp_status)
        if cmp_status is None:
            return False, "ماقدرتش أتأكد إن %s بعد النسخة الحية %s — مش بننشر وأنا مش متأكد" % (sha, live)
    return True, ""
