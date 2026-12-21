#!/usr/bin/env python3
"""يشيل ملف ما قبل الفتح لو اتولد بنسخة قديمة (من غير generated_at، أو فيه A/B من غير درجة مالية).
الملف القديم ما يتنشرش، والبوابة تفضل تمنع أي ملف مولد من نسخة أقدم."""
import json, os, sys

p = os.path.join(os.environ.get("SITE_DIR", "site"), "data", "api", "scan_preopen.json")
if not os.path.exists(p):
    print("pre-open: none")
    sys.exit(0)
try:
    d = json.load(open(p, encoding="utf-8"))
except Exception:
    os.remove(p)
    print("pre-open: unreadable - dropped")
    sys.exit(0)
rows = d.get("stocks") or []
nofin = sum(1 for r in rows if str(r.get("grade") or "").upper() in ("A", "B") and r.get("fin") is None)
if not d.get("generated_at") or nofin:
    os.remove(p)
    print("pre-open: dropped (generated_at=%s, A/B without fin=%d)" % (d.get("generated_at"), nofin))
else:
    print("pre-open: kept (%s, %d rows)" % (d.get("generated_at"), len(rows)))
