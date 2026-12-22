#!/usr/bin/env python3
"""رقم البناء، ومين اكتمل ومين لأ.

رقم البناء = بصمة محتوى الصفحة نفسها، مش رقم الكوميت. قبل كده كل كوميت بيانات (سجل التجميد، الأخبار)
كان بيعمل مسار صفحة جديد، فالصفحة المفتوحة كانت بتتنقل كل كام دقيقة من غير ما يتغير فيها حرف.
الكوميت نفسه لسه مكتوب في version.json (commit) عشان منع الرجوع لنسخة أقدم.

  python3 ci/build_info.py id
  python3 ci/build_info.py keep --live '<version.json>' --build ID     # المسارات القديمة اللي تفضل صفحات كاملة
  python3 ci/build_info.py complete FILE ID                            # exit 0 لو الصفحة كاملة
  python3 ci/build_info.py stamp --site site --label us [--stocks N]   # يكتب version.json
"""
import argparse
import datetime as dt
import hashlib
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE_FILES = ["site_index.html", "site_preview.html", "build_shell.py", "manifest.webmanifest"]
KEEP_BUILDS = 2                     # آخر بنائين بيفضلوا صفحات شغالة: جذر متخزن في المتصفح بيلاقي صفحة، مش تحويلة
ID = re.compile(r"[0-9a-f]{7}")


def marker(build):
    return "<!-- bh-build-complete:%s -->" % build


def build_id(root=ROOT):
    h = hashlib.sha1()
    libs = set()
    for name in PAGE_FILES:
        b = open(os.path.join(root, name), "rb").read()
        h.update(name.encode() + b"\0" + b)
        libs |= set(re.findall(r'src="([\w.-]+\.js)', b.decode("utf-8")))
    for name in sorted(libs):
        p = os.path.join(root, name)
        if os.path.exists(p):
            h.update(name.encode() + b"\0" + open(p, "rb").read())
    return h.hexdigest()[:7]


def is_complete(path, build):
    try:
        t = open(path, encoding="utf-8").read()
    except (OSError, UnicodeDecodeError):
        return False
    if marker(build) in t[-400:]:
        return True
    # بناء من قبل العلامة: صفحة كاملة الحجم ومقفولة
    return "bh-build-complete:" not in t and len(t) > 100000 and t.rstrip().endswith("</html>")


def keep(live, build):
    ids = [live.get("v")] + list(live.get("prev") or [])
    out = []
    for i in ids:
        if isinstance(i, str) and ID.fullmatch(i) and i != build and i not in out:
            out.append(i)
    return out[:KEEP_BUILDS]


def stamp(site, label, stocks):
    """version.json: البناء اللي الصفحة تتنقل عليه، والكوميت، ووقت النشر."""
    try:
        info = json.load(open(os.path.join(site, "data", "build.json"), encoding="utf-8"))
    except (OSError, ValueError):
        info = {}
    commit = os.environ.get("GITHUB_SHA", "")[:7] or "local"
    d = {"v": info.get("build") or commit, "commit": commit, "prev": info.get("prev") or [],
         "at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "stocks": stocks, "build": label}
    with open(os.path.join(site, "version.json"), "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)
    return d


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["id", "keep", "complete", "stamp"])
    ap.add_argument("args", nargs="*")
    ap.add_argument("--live", default="{}")
    ap.add_argument("--build", default="")
    ap.add_argument("--site", default="site")
    ap.add_argument("--label", default="all")
    ap.add_argument("--stocks", type=int)
    a = ap.parse_args(argv)
    if a.cmd == "id":
        print(build_id())
    elif a.cmd == "keep":
        print(" ".join(keep(json.loads(a.live), a.build)))
    elif a.cmd == "complete":
        return 0 if is_complete(*a.args) else 1
    else:
        n = a.stocks
        if n is None:
            n = len(json.load(open(os.path.join(a.site, "data/api/scan.json"), encoding="utf-8")).get("stocks") or [])
        print("stamp", stamp(a.site, a.label, n))
    return 0


if __name__ == "__main__":
    sys.exit(main())
