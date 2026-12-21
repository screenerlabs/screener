"""بيمنع الرجوع للخلف: لو النسخة الحية للملف أحدث من اللي جوه الأرتيفاكت، بناخد الأحدث.

السبب: شغلة مصر بتستعيد آخر أرتيفاكت ناجح، ولو ده كان شغلة مصر قديمة، ملفات
السوق الأمريكي بترجع لورا. المقارنة بختم asOf نفسه.
"""
import json, os, shutil, sys

site_dir, live_dir = sys.argv[1], sys.argv[2]
for name in sorted(os.listdir(live_dir)):
    live = os.path.join(live_dir, name)
    mine = os.path.join(site_dir, name)
    if not os.path.isfile(live):
        continue
    try:
        lj = json.load(open(live, encoding="utf-8"))
    except Exception:
        continue
    las = str(lj.get("asOf") or "")
    mas = ""
    if os.path.isfile(mine):
        try:
            mas = str(json.load(open(mine, encoding="utf-8")).get("asOf") or "")
        except Exception:
            mas = ""
    if not os.path.isfile(mine) or (las and las > mas):
        os.makedirs(site_dir, exist_ok=True)
        shutil.copyfile(live, mine)
        print("kept newer live %s: %r over %r" % (name, las, mas))
    else:
        print("kept artifact %s: %r" % (name, mas))
