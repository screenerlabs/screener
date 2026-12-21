#!/usr/bin/env bash
# مفيش نشر من رن مش على آخر main، ومفيش رجوع لكوميت أقدم من النسخة اللي بتتخدم.
# المقارنة بترتيب الكوميتات من GitHub (compare API) مش من git المحلي: actions/checkout
# بيجيب نسخة shallow وgit fetch --depth بيفشل فيها، فالفحص القديم ما كانش بيلاقي النسخة الحية
# وكان بيسمح بنشر b7b09bf فوق 8410f84 (رن 50877797522، 21 ديسمبر 19:29Z).
set -euo pipefail
OUT="${GITHUB_OUTPUT:-/dev/stdout}"
GITHUB_REPOSITORY="${GITHUB_REPOSITORY:-screenerlabs/screener}"
REPO_ROOT=$(cd "$(dirname "$0")/.." && pwd)
OWNER_LC=$(echo "${GITHUB_REPOSITORY%%/*}" | tr 'A-Z' 'a-z')
REPONAME="${GITHUB_REPOSITORY#*/}"
if [ "$(echo "$REPONAME" | tr 'A-Z' 'a-z')" = "$OWNER_LC.github.io" ]; then BASEPATH=""; else BASEPATH="/$REPONAME"; fi
AUTH=()
[ -n "${GITHUB_TOKEN:-}" ] && AUTH=(-H "Authorization: Bearer ${GITHUB_TOKEN}")
API="https://api.github.com/repos/${GITHUB_REPOSITORY}"
SHA=$(echo "${GITHUB_SHA:-local}" | cut -c1-7)
LIVE="${BH_LIVE_VERSION:-}"
if [ -z "$LIVE" ]; then
  LIVE=$(curl -fsSL "https://$OWNER_LC.github.io${BASEPATH}/version.json?t=$(date +%s)" 2>/dev/null \
    | python3 -c "import sys,json;print(json.load(sys.stdin).get('v',''))" 2>/dev/null || true)
fi
HEAD=$(curl -fsSL "${AUTH[@]}" -H "Accept: application/vnd.github+json" "$API/commits/main" 2>/dev/null \
  | python3 -c "import sys,json;print(json.load(sys.stdin).get('sha','')[:7])" 2>/dev/null || true)
CMP=""
if [ -n "$LIVE" ] && [ "$LIVE" != "$SHA" ]; then
  CMP=$(curl -fsSL "${AUTH[@]}" -H "Accept: application/vnd.github+json" "$API/compare/$SHA...$LIVE" 2>/dev/null \
    | python3 -c "import sys,json;print(json.load(sys.stdin).get('status',''))" 2>/dev/null || true)
fi
# لو الـAPI مش رادّ، بنقارن محليًا بالكوميتات اللي عندنا (شغال في التست وفي نسخة فيها التاريخ)
if [ -z "$CMP" ] && [ -n "$LIVE" ] && [ "$LIVE" != "$SHA" ]; then
  if git rev-parse -q --verify "$LIVE^{commit}" >/dev/null 2>&1 && git rev-parse -q --verify "$SHA^{commit}" >/dev/null 2>&1; then
    if git merge-base --is-ancestor "$LIVE" "$SHA"; then CMP="behind"
    elif git merge-base --is-ancestor "$SHA" "$LIVE"; then CMP="ahead"; fi
  fi
fi
echo "live build: ${LIVE:-none} · this build: $SHA · main head: ${HEAD:-unknown} · compare: ${CMP:-none}"
VERDICT=$(python3 -c "
import sys
sys.path.insert(0, '$REPO_ROOT')
from ci.guard import decide
ok, why = decide('$SHA', '${LIVE}', '${HEAD}', '${CMP}' or None)
print(('publish=true' if ok else 'publish=false') + (' ' + why if why else ''))
")
case "$VERDICT" in
  publish=true*) echo "publish=true" >> "$OUT" ;;
  *) echo "::notice::${VERDICT#publish=false }"; echo "publish=false" >> "$OUT" ;;
esac
