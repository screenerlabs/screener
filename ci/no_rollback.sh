#!/usr/bin/env bash
# مفيش نشر من رن مش على آخر main، ومفيش رجوع لكوميت أقدم من النسخة اللي بتتخدم.
# أي فشل في GitHub API = وقوف صريح (publish=false + ::error:: في اللوج)، مش تعدية ومش كتم.
set -euo pipefail
OUT="${GITHUB_OUTPUT:-/dev/stdout}"
GITHUB_REPOSITORY="${GITHUB_REPOSITORY:-screenerlabs/screener}"
REPO_ROOT=$(cd "$(dirname "$0")/.." && pwd)
API_BASE="${BH_API_BASE:-https://api.github.com}"
OWNER_LC=$(echo "${GITHUB_REPOSITORY%%/*}" | tr 'A-Z' 'a-z')
REPONAME="${GITHUB_REPOSITORY#*/}"
if [ "$(echo "$REPONAME" | tr 'A-Z' 'a-z')" = "$OWNER_LC.github.io" ]; then BASEPATH=""; else BASEPATH="/$REPONAME"; fi
SHA=$(echo "${GITHUB_SHA:-local}" | cut -c1-7)

fail() {   # fail <الرسالة>: ممنوع النشر + الخطأ صريح في اللوج
  echo "::error::حاجز النشر: $1"
  echo "publish=false" >> "$OUT"
  exit 0
}

api_get() {  # api_get <path> -> يطبع الجسم؛ يرجّع 1 لو الـAPI فشل (شبكة، 403، 500، رد مش JSON)
  local url="$API_BASE/repos/${GITHUB_REPOSITORY}$1" body code
  body=$(curl -sS --max-time 20 -H "Authorization: Bearer ${GITHUB_TOKEN:-}" \
              -H "Accept: application/vnd.github+json" -w $'\n%{http_code}' "$url" 2>&1) || {
    echo "::error::GitHub API ما ردّش على $1 (فشل شبكة/timeout): $body" >&2; return 1; }
  code=$(printf '%s' "$body" | tail -n1)
  body=$(printf '%s' "$body" | sed '$d')
  case "$code" in
    2*) printf '%s' "$body" ;;
    *) echo "::error::GitHub API رفض $1 بكود $code: $(printf '%s' "$body" | head -c 300)" >&2; return 1 ;;
  esac
}

LIVE="${BH_LIVE_VERSION:-}"
if [ -z "$LIVE" ]; then
  LIVE=$(curl -fsSL --max-time 20 "https://$OWNER_LC.github.io${BASEPATH}/version.json?t=$(date +%s)" 2>&1 \
    | python3 -c "import sys,json;d=json.load(sys.stdin);print(d.get('commit') or d.get('v',''))" 2>&1) || {
      echo "::error::مش قادر أقرا version.json المنشور: $LIVE"; LIVE="__unreadable__"; }
fi
HEAD_JSON=$(api_get "/commits/main") || fail "ما قدرتش أتأكد من آخر كوميت على main — وقفت النشر."
HEAD=$(printf '%s' "$HEAD_JSON" | python3 -c "import sys,json;print((json.load(sys.stdin).get('sha') or '')[:7])" 2>&1) \
  || fail "رد GitHub لآخر كوميت مش مقروء: $HEAD"
[ -n "$HEAD" ] || fail "GitHub رجّع آخر كوميت فاضي — وقفت النشر."
FILES=""
if [ -n "$HEAD" ] && [ "$HEAD" != "$SHA" ]; then
  FILES_JSON=$(api_get "/compare/$SHA...$HEAD") || fail "ما قدرتش أجيب الملفات اللي اتغيرت بين $SHA و$HEAD — وقفت النشر."
  FILES=$(printf '%s' "$FILES_JSON" | python3 -c "
import sys,json
d=json.load(sys.stdin)
fs=[f.get('filename') for f in (d.get('files') or []) if f.get('filename')]
print(' '.join(fs))
") || fail "رد الملفات المتغيرة مش مقروء — وقفت النشر."
  [ -n "$FILES" ] || fail "main اتقدّم لـ$HEAD ومفيش قايمة ملفات — وقفت النشر."
  echo "changed since this commit: $FILES"
fi
CMP=""
if [ -n "$LIVE" ] && [ "$LIVE" != "$SHA" ] && [ "$LIVE" != "__unreadable__" ]; then
  CMP_JSON=$(api_get "/compare/$SHA...$LIVE") || fail "ما قدرتش أقارن $SHA بالنسخة الحية $LIVE — وقفت النشر."
  CMP=$(printf '%s' "$CMP_JSON" | python3 -c "import sys,json;print(json.load(sys.stdin).get('status',''))" 2>&1) \
    || fail "رد المقارنة مش مقروء: $CMP"
  [ -n "$CMP" ] || fail "المقارنة رجعت من غير حالة — وقفت النشر."
fi
echo "live build: ${LIVE:-none} · this build: $SHA · main head: $HEAD · compare: ${CMP:-none}"
VERDICT=$(python3 -c "
import sys
sys.path.insert(0, '$REPO_ROOT')
from ci.guard import decide
ok, why = decide('$SHA', '${LIVE}', '$HEAD', '${CMP}' or None, '${FILES}'.split() or None)
print(('publish=true' if ok else 'publish=false') + (' ' + why if why else ''))
")
case "$VERDICT" in
  publish=true*) echo "publish=true" >> "$OUT" ;;
  *) fail "${VERDICT#publish=false }" ;;
esac
