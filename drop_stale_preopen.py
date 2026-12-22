#!/usr/bin/env python3
"""يشيل scan_preopen.json لو مش من شموع ما قبل الفتح (من غير dataSession)، أو نسخة من لوحة جلسة تانية،
أو من غير generated_at. من غير الملف، الصفحة بتقول «مفيش بيانات ما قبل الافتتاح»."""
import json
import os
import sys

import bh_session

API = os.path.join(os.environ.get("SITE_DIR", "site"), "data", "api")
p = os.path.join(API, "scan_preopen.json")


def load(path):
    try:
        return json.load(open(path, encoding="utf-8"))
    except (OSError, ValueError):
        return None


if not os.path.exists(p):
    print("pre-open: none")
    sys.exit(0)
d = load(p)
why = "unreadable" if not isinstance(d, dict) else "no generated_at" if not d.get("generated_at") \
    else bh_session.preopen_problem(d, load(os.path.join(API, "scan.json")))
if why:
    os.remove(p)
    print("::notice::pre-open: dropped (%s)" % why)
else:
    print("pre-open: kept (session %s, %d rows)" % (d["dataSession"]["date"], len(d.get("stocks") or [])))
