#!/usr/bin/env python3
"""مراجعة مود Pre Market على المصادر الحية: كل سهم في القايمة، تقديره، والخبر اللي وراه. كود خروج 1 لو SEC مرفوضة أو أكتر من ربع القايمة أخباره ما اتأكدتش."""
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import premarket  # noqa: E402

rows, now = premarket.scan(), dt.datetime.now(dt.timezone.utc)
d = premarket.build(rows, now)
if not d:
    print("no stock is above the liquidity limit for today")
    sys.exit(0)
for s in d["stocks"] + [x for x in d["more"] if not x.get("unread")]:
    print(f"## {s['grade'] or '?'} {s['t']} ${s['dollar'] / 1e6:.1f}M x{s['rel']} {s['chg']}%{' INCOMPLETE' if s['incomplete'] else ''}")
    for i, x in enumerate(s["items"]):
        print("   ", "*" if i < s["fresh"] else " ", str(x["at"])[:16], x["source"], "|", x["headline"][:120])
    for x in s["sec"]:
        print("    * SEC", x["form"], x["at"], x.get("items") or "", x.get("side") or "", x.get("usd") or "")
unsure = [s["t"] for s in d["stocks"] + d["more"] if not s["grade"] and not s.get("unread")]
print(f"{len(d['stocks'])} listed + {len(d['more'])} more in the price bands, unconfirmed: {', '.join(unsure) or 'none'}")
sys.exit(1 if len(unsure) * 4 > len(d["stocks"]) else 0)
