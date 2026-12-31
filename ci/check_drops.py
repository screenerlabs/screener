"""يطبع عيّنة من ناتج drop_reasons.py، عشان الأسباب تتراجع بالعين على أيام حقيقية. مش بيكتب حاجة.
usage: python3 ci/check_drops.py DIR [T1,T2]"""
import collections
import json
import os
import sys

root, pick = sys.argv[1], sys.argv[2].split(",") if len(sys.argv) > 2 else None
for mk in ("us", "egx"):
    d = os.path.join(root, mk)
    docs = [json.load(open(os.path.join(d, f), encoding="utf-8")) for f in sorted(os.listdir(d))] if os.path.isdir(d) else []
    days = [x for s in docs for x in s["days"]]
    kinds = collections.Counter(w["k"] for x in days for w in x["w"])
    print(f"== {mk}: {len(docs)} stocks, {len(days)} days, no reason {sum(not (x['w'] or 'm' in x or 'p' in x) for x in days)}, bad peak {[s['t'] for s in docs if s.get('bad')]}, unread {sum(not s['read'] for s in docs)}, kinds {dict(kinds)}")
    print("   SEC days without a headline:", sum(1 for x in days for w in x["w"] if w.get("s", "").startswith("SEC 8") and not w.get("t")), "with:", sum(1 for x in days for w in x["w"] if w.get("s", "").startswith("SEC 8") and w.get("t")))
    for s in docs if pick is None else [s for s in docs if s["t"] in pick]:
        if pick is None and hash(s["t"]) % 12 and s["t"] not in ("WULF", "TMGH"):
            continue
        print(f"{s['t']} {s['pct']}% from {s['peak']['p']} on {s['peak']['d']} | market {s.get('mkt')} peers {s.get('peers')} offers {s.get('offers')} sum {s.get('sum')}")
        for x in s["days"]:
            print(f"   {x['d']} {x['c']}% m={x.get('m')} p={x.get('p')} " + " | ".join(f"{w['k']}: {w.get('t', '')[:130]} [{w.get('s')}]" for w in x["w"]))
        if pick:
            print("JSON " + mk + "/" + s["t"] + " " + json.dumps(s, ensure_ascii=False))
