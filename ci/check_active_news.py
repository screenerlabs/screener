#!/usr/bin/env python3
"""مراجعة أخبار Most Active على المصادر الحية: كل سهم في القايمة دلوقتي، أخباره وإفصاحات SEC. كود خروج 1 لو مصدر ما ردش أو SEC مرفوضة."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import news_feed  # noqa: E402

acts = {p["t"]: p for p in news_feed.actives(news_feed.board().get("stocks"))}
out = {t: news_feed.one_active(p, 2.1) for t, p in acts.items()}
news_feed.add_sec(out, list(out))
for t, r in out.items():
    print(f"## {t}: {r['count']} news{' FAILED ' + str(r['note']) if r.get('failed') else ''}{' SEC FAILED' if r.get('secFailed') else ''}")
    for x in r["items"]:
        print("   ", str(x["at"])[:16], x["source"], "|", x["headline"][:120])
    for x in r.get("sec") or []:
        print("    SEC", x["form"], x["at"], x.get("items") or "", x.get("side") or "", x.get("usd") or "", x.get("who") or "")
bad = [t for t, r in out.items() if r.get("failed") or r.get("secFailed")]
print(f"{len(out)} stocks, incomplete: {', '.join(bad) or 'none'}")
sys.exit(1 if bad or not out else 0)
