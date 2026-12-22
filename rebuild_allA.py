#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""يعيد بناء سجل كل أسهم A لجلسة مغلقة من نفس البيانات المنشورة للموقع.

مش بيفبرك سجل: بيقرأ data/full.json (نتيجة الفحص نفسه) و data/api/scan.json
(الجلسة المنشورة) و data/api/paper_top5.json (نفس قواعد رأس المال والتكلفة)،
وبيكتب data/api/paper_allA.json بنفس شكل top5_log.
"""
import json
import os
import sys
from datetime import datetime, timezone

import bh_session

ET_OFFSET = "-05:00"


def load(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def main(site):
    full = load(os.path.join(site, "data", "full.json"))
    scan = load(os.path.join(site, "data", "api", "scan.json"))
    top5 = load(os.path.join(site, "data", "api", "paper_top5.json"))
    rows = full.get("rows") or []
    day = str(scan.get("asOf") or "")[:10]
    if not day or not rows:
        print("no session or no rows - nothing to build")
        return 1
    top_day = (top5.get("days") or [{}])[-1]
    if top_day.get("date") != day:
        print("the top-5 book is on %s but the board is %s - refusing to build a record for a session the books never saw" % (top_day.get("date"), day))
        return 1
    allA = sorted([r for r in rows if r.get("grade") == "A"],
                  key=lambda x: (-(x.get("newRank") or 0), -(x.get("newScore") or 0)))
    if not allA:
        print("no A names in the published session - nothing to build")
        return 1
    ranked = sum(1 for r in rows if r.get("newScore") is not None)
    rec = {"date": day, "ranked": ranked, "a_names": len(allA),
           "basis": "every published A name at the close of this session, entry at the next open, same per-name risk as the top-5 plan",
           "capital_rule": top_day.get("capital_rule"),
           "costs": top_day.get("costs"),
           "cost_caveat": top_day.get("cost_caveat", ""),
           "caveats": ["364 of 1409 ranked names have no financial data, so the A list is biased toward names with complete data",
                       "entries are the signal close; the executable fill is the next open plus slippage"],
           "picks": [{"t": r["t"], "name": r.get("name") or "", "grade": r.get("grade"),
                      "newScore": r.get("newScore"), "newRank": r.get("newRank"),
                      "price": r.get("price"), "stop": (r.get("plan") or {}).get("stop"),
                      "target": (r.get("plan") or {}).get("target"), "atr": r.get("atr"),
                      "size": (r.get("plan") or {}).get("size"),
                      "newsChecked": bool(r.get("newsChecked"))} for r in allA]}
    out = {"generated_at": bh_session.iso(datetime.now(timezone.utc)), "dataSession": bh_session.block("US", *bh_session.current("US")),
           "days": [rec], "baseline": top5.get("baseline", "sec"),
           "freeze": top5.get("freeze"), "updated": datetime.now().astimezone().isoformat()}
    path = os.path.join(site, "data", "api", "paper_allA.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False)
    print("paper_allA rebuilt for %s: %d A names, %d ranked" % (day, len(allA), ranked))
    print("names: " + ", ".join(p["t"] for p in rec["picks"]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "site"))
