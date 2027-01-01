#!/usr/bin/env python3
"""مسار نشر واحد: أي workflow بينشر على GitHub Pages لازم يعدّي من ./.github/actions/prepare-site.

بيفشل لو:
  - workflow فيه deploy-pages أو upload-pages-artifact ومافيهوش prepare-site قبله،
  - خطوة الرفع أو النشر من غير شرط publish == 'true' من خطوة prepare،
  - workflow بينادي verify_page.py أو bh-publish.js أو build_shell.py بنفسه (لازم من جوه الأكشن عشان ما يتكررش)،
  - الأكشن نفسه ناقصه البوابة أو الحاجز بـ--strict أو منع الرجوع.
"""
import glob
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ACTION = os.path.join(ROOT, ".github", "actions", "prepare-site", "action.yml")
OWN = ("verify_page.py", "bh-publish.js", "build_shell.py", "publish_check.py", "inline_libs.py", "drop_stale_preopen.py", "seal_build.py")


def steps(text):
    """يقسم ملف الـworkflow لخطوات بالـ'- ' اللي في أول سطر الخطوة."""
    out, cur = [], None
    for line in text.split("\n"):
        if re.match(r"^\s{6}- ", line):
            if cur is not None:
                out.append(cur)
            cur = line + "\n"
        elif cur is not None:
            if re.match(r"^\s{0,4}\S", line):
                out.append(cur)
                cur = None
            else:
                cur += line + "\n"
    if cur is not None:
        out.append(cur)
    return out


def check_workflow(path):
    errs = []
    text = open(path, encoding="utf-8").read()
    name = os.path.basename(path)
    publishes = "actions/deploy-pages" in text or "actions/upload-pages-artifact" in text
    for f in OWN:
        if re.search(r"(python3?|node|bash)\s+[^\n]*\b%s\b" % re.escape(f), text):
            errs.append("%s: calls %s directly — it belongs to .github/actions/prepare-site only" % (name, f))
    if not publishes:
        return errs
    st = steps(text)
    prep = [i for i, s in enumerate(st) if "uses: ./.github/actions/prepare-site" in s]
    if not prep:
        errs.append("%s: publishes to Pages without ./.github/actions/prepare-site" % name)
        return errs
    pid = re.search(r"id:\s*(\S+)", st[prep[0]])
    pid = pid.group(1) if pid else None
    if not pid:
        errs.append("%s: the prepare-site step needs an id" % name)
        return errs
    for i, s in enumerate(st):
        if "actions/deploy-pages" in s or "actions/upload-pages-artifact" in s:
            if i < prep[0]:
                errs.append("%s: a Pages step runs before prepare-site" % name)
            if "steps.%s.outputs.publish == 'true'" % pid not in s:
                errs.append("%s: a Pages step is not conditioned on steps.%s.outputs.publish == 'true'" % (name, pid))
    return errs


def check_action():
    errs = []
    if not os.path.exists(ACTION):
        return ["prepare-site action is missing"]
    a = open(ACTION, encoding="utf-8").read()
    for need, why in (("verify_page.py", "the correctness gate"),
                      ("bh-publish.js", "the publish guard"),
                      ("--strict", "the publish guard in strict mode"),
                      ("ci/no_rollback.sh", "the no-rollback check"),
                      ("ci/assemble_site.sh", "the single app-files step"),
                      ("ci/seal_build.py", "the completeness seal"),
                      ("ci/carry_egx_charts.py", "the EGX candle files the page draws"),
                      ("publish_check.py", "the publish check")):
        if need not in a:
            errs.append("prepare-site: missing %s (%s)" % (need, why))
    if "continue-on-error" in a:
        errs.append("prepare-site: continue-on-error would let a failed check publish")
    return errs


def main():
    errs = check_action()
    for p in sorted(glob.glob(os.path.join(ROOT, ".github", "workflows", "*.yml"))):
        errs += check_workflow(p)
    for e in errs:
        print("FAIL " + e)
    print("workflows: %s" % ("ok" if not errs else "%d problem(s)" % len(errs)))
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
