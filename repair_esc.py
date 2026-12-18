#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""إصلاح ما أفسده فك ترميز HTML في الملف الواصل: خريطة esc كانت اتكسرت."""
import re
import sys

path = sys.argv[1] if len(sys.argv) > 1 else "/home/sandbox/screener/site_index.html"
s = open(path, encoding="utf-8").read()

CORRECT = (
    'const esc = v => String(v ?? "").replace(/[&<>"\']/g, c => ({ "&": "&amp;", "<": "&lt;", '
    '">": "&gt;", \'"\': "&quot;", "\'": "&#39;" }[c]));'
)
new, n = re.subn(r'const esc = v => String\(v \?\? ""\)\.replace\([^\n]*', CORRECT, s, count=1)
if n:
    open(path, "w", encoding="utf-8").write(new)
    print("esc map repaired")
else:
    print("esc map not found")
