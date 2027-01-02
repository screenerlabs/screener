"""يجرّب offer_feed.py على SEC الحقيقية من الرنر ويطبع النتيجة في اللوج. مش بيكتب في الموقع.
usage: SEC_UA=... python3 ci/check_offers.py [DAYS] [--dump]    --dump: نصوص الإفصاحات مضغوطة، عشان قواعد التصنيف تتراجع عليها"""
import base64
import gzip
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import offer_feed as O  # noqa: E402

args = [a for a in sys.argv[1:] if a.isdigit()]
O.DAYS["us"] = int(args[0]) if args else 7
if "--dump" in sys.argv:
    O.DUMP = {}
O.main()
for name, doc in (("PUB", O.D.load(O.OUT)), ("LOG", O.D.load(O.LOG)), ("TXT", O.DUMP or {})):
    b = base64.b64encode(gzip.compress(json.dumps(doc, ensure_ascii=False).encode(), 9)).decode()
    for i in range(0, len(b), 8000):
        print(f"{name}|{b[i:i + 8000]}")
