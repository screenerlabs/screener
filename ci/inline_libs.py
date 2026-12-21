#!/usr/bin/env python3
"""مكتبة قواعد واحدة: الصفحة مابتحملش نسخة منسوخة من bh-rules.js / bh-adv.js / bh-day.js.

في المصدر (site_index.html / site_preview.html) كل مكتبة مكتوبة كوسم واحد:
    <script src="bh-rules.js?v=__BUILD__" data-inline></script>
وقت البناء السكربت ده بيبدّل الوسم بمحتوى الملف نفسه من الريبو، فالصفحة المنشورة
(وأي نسخة مستقلة زي نسخة Claude) فيها نفس البايتات اللي السيرفر بيشغّلها بالظبط.

  python ci/inline_libs.py site/index.html [--root .]          # يحقن
  python ci/inline_libs.py --check site/index.html [--root .]  # يتأكد إن كل نسخة محقونة = الملف، ومفيش وسم متساب
  python ci/inline_libs.py --check-source site_index.html     # المصدر مافيهوش أي نسخة محقونة باليد
"""
import argparse
import os
import re
import sys

TAG = re.compile(r'<script src="(?P<name>[\w.-]+\.js)(?:\?v=[^"]*)?" data-inline></script>')
BEGIN = "/* ===== inlined at build from %s — do not edit here ===== */"
END = "/* ===== end %s ===== */"
BLOCK = re.compile(r"<script>\n/\* ===== inlined at build from (?P<name>[\w.-]+\.js) — do not edit here ===== \*/\n"
                   r"(?P<body>.*?)\n/\* ===== end (?P=name) ===== \*/\n</script>", re.S)
HAND_COPY = re.compile(r"/\* ===== (bh-rules|bh-adv|bh-day)\.js")


def read(p):
    return open(p, encoding="utf-8").read()


def inline(html, root):
    def rep(m):
        name = m.group("name")
        body = read(os.path.join(root, name)).rstrip("\n")
        if "</script" in body.lower():
            raise SystemExit("%s contains </script — can not be inlined safely" % name)
        return "<script>\n%s\n%s\n%s\n</script>" % (BEGIN % name, body, END % name)
    return TAG.sub(rep, html)


def check(html, root):
    errs = []
    for m in TAG.finditer(html):
        errs.append("%s: still a data-inline tag (the build did not inline it)" % m.group("name"))
    for m in BLOCK.finditer(html):
        name = m.group("name")
        want = read(os.path.join(root, name)).rstrip("\n")
        if m.group("body") != want:
            errs.append("%s: the inlined copy differs from the file in the repo" % name)
    return errs


def check_source(html):
    return ["hand-made copy of %s.js in the page source — use a data-inline tag instead" % m.group(1)
            for m in HAND_COPY.finditer(html)] + \
           ["%s: inlined block committed to the source — keep the data-inline tag" % m.group("name")
            for m in BLOCK.finditer(html)]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="+")
    ap.add_argument("--root", default=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--check-source", action="store_true")
    a = ap.parse_args(argv)
    bad = []
    for f in a.files:
        html = read(f)
        if a.check_source:
            bad += ["%s: %s" % (f, e) for e in check_source(html)]
        elif a.check:
            bad += ["%s: %s" % (f, e) for e in check(html, a.root)]
        else:
            out = inline(html, a.root)
            open(f, "w", encoding="utf-8").write(out)
            n = len(BLOCK.findall(out))
            print("inlined %d libraries into %s" % (n, f))
            bad += ["%s: %s" % (f, e) for e in check(out, a.root)]
    for e in bad:
        print("FAIL " + e)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
