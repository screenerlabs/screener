#!/usr/bin/env bash
# أرقام آخر تشغيلات ناجحة بتنشر الموقع (السوقين)، الأحدث الأول. بيستخدمها screener.yml وegx.yml.
# usage: GH_TOKEN=… ci/last_site_runs.sh [COUNT]
#
# يوم 2026-12-30 الساعة 15:47 UTC قايمة GitHub رجعت فاضية مرة واحدة، والتشغيل افتكر إنه أول نشر
# وبنى الموقع من الصفر، فكل ملفات شموع المصري اتمسحت وكل نشر بعده ورث النقص.
# عشان كده: كل workflow بيتسأل لوحده (مش آخر 40 تشغيل من كل الأنواع)، والرد الفاضي بيتسأل تاني.
set -uo pipefail
COUNT="${1:-5}"
TRIES="${SITE_RUNS_TRIES:-4}"
for try in $(seq 1 "$TRIES"); do
  OUT="" FAILED=""
  for wf in screener.yml egx.yml; do
    R=$(gh api "repos/$GITHUB_REPOSITORY/actions/workflows/$wf/runs?status=success&per_page=$COUNT" \
      --jq '.workflow_runs[] | "\(.created_at) \(.id)"') || R=""
    if [ -n "$R" ]; then OUT+="$R"$'\n'; else FAILED+=" $wf"; fi
  done
  # سوق واحد ناقص ممكن يخلّينا نرجع لنشر أقدم: بنعيد السؤال، وبنرضى بيه في آخر محاولة بس
  if [ -n "$OUT" ] && { [ -z "$FAILED" ] || [ "$try" = "$TRIES" ]; }; then
    printf '%s' "$OUT" | sort -r | sed -n "1,${COUNT}p" | cut -d' ' -f2
    exit 0
  fi
  echo "no successful runs returned for:$FAILED (try $try of $TRIES)" >&2
  [ "$try" = "$TRIES" ] || sleep "${SITE_RUNS_WAIT:-10}"
done
exit 0
