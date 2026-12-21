#!/usr/bin/env bash
# مفيش رجوع لكوميت أقدم: لو النسخة الحية هي الكوميت ده أو سليل ليه، التشغيل ده ما ينشرش.
# بيكتب publish=true|false في GITHUB_OUTPUT. (النسخة القديمة كانت بتعمل exit 0 وبس —
# والـexit 0 بينهي الخطوة بنجاح والخطوات اللي بعدها بتكمل وبتنشر، يعني الحماية ما كانتش بتمنع حاجة.)
set -euo pipefail
OUT="${GITHUB_OUTPUT:-/dev/stdout}"
OWNER_LC=$(echo "${GITHUB_REPOSITORY%%/*}" | tr 'A-Z' 'a-z')
REPONAME="${GITHUB_REPOSITORY#*/}"
if [ "$(echo "$REPONAME" | tr 'A-Z' 'a-z')" = "$OWNER_LC.github.io" ]; then BASEPATH=""; else BASEPATH="/$REPONAME"; fi
LIVE="${BH_LIVE_VERSION:-}"
if [ -z "$LIVE" ]; then
  LIVE=$(curl -fsSL "https://$OWNER_LC.github.io${BASEPATH}/version.json?t=$(date +%s)" 2>/dev/null | python3 -c "import sys,json;print(json.load(sys.stdin).get('v',''))" 2>/dev/null || true)
fi
SHA=$(echo "${GITHUB_SHA}" | cut -c1-7)
echo "live build: ${LIVE:-none} · this build: $SHA"
if [ -n "$LIVE" ] && [ "$LIVE" != "$SHA" ]; then
  # actions/checkout بيجيب كوميت واحد (depth 1)، و git fetch بـsha مختصر مابيشتغلش — فالفحص القديم
  # ما كانش بيلاقي LIVE أصلاً. بنجيب تاريخ الفرع الافتراضي كفاية عشان الاتنين يبقوا موجودين.
  git fetch -q --depth=300 origin "+refs/heads/${BH_DEFAULT_BRANCH:-main}:refs/remotes/origin/${BH_DEFAULT_BRANCH:-main}" 2>/dev/null || true
  if git rev-parse -q --verify "$LIVE^{commit}" >/dev/null 2>&1 && git merge-base --is-ancestor "$SHA" "$LIVE"; then
    echo "::notice::the live build $LIVE already contains $SHA - this run does not publish"
    echo "publish=false" >> "$OUT"
    exit 0
  fi
fi
echo "publish=true" >> "$OUT"
