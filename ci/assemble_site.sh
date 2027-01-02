#!/usr/bin/env bash
# يجمّع ملفات التطبيق في site/ — خطوة واحدة للسوقين (كانت متكررة في screener.yml وegx.yml).
# usage: ci/assemble_site.sh SITE_DIR
set -euo pipefail
SITE="${1:-site}"
BUILD=$(python3 ci/build_info.py id)     # بصمة محتوى الصفحة، مش الكوميت: نشر بيانات بس ما بيغيرش مسار الصفحة
OWNER_LC=$(echo "${GITHUB_REPOSITORY%%/*}" | tr 'A-Z' 'a-z')
REPONAME="${GITHUB_REPOSITORY#*/}"
if [ "$(echo "$REPONAME" | tr 'A-Z' 'a-z')" = "$OWNER_LC.github.io" ]; then BASEPATH=""; else BASEPATH="/$REPONAME"; fi
LIVE_BASE="https://$OWNER_LC.github.io${BASEPATH}"

mkdir -p "$SITE"
cp site_index.html "$SITE/index.html"
rm -f "$SITE/data/studies.json"
if [ -f site_preview.html ]; then cp site_preview.html "$SITE/preview.html"; fi
cp bh-session.js bh-rules.js bh_data.js bh-adv.js bh-day.js bh-playbook.js "$SITE/"
# مكتبة قواعد واحدة: الصفحة بتاخد نفس بايتات الملفات اللي السيرفر بيشغّلها
python3 ci/inline_libs.py "$SITE/index.html"
if [ -f "$SITE/preview.html" ]; then python3 ci/inline_libs.py "$SITE/preview.html"; fi
sed -i "s/__BUILD__/${BUILD}/g" "$SITE/index.html"
[ -f "$SITE/preview.html" ] && sed -i "s/__BUILD__/${BUILD}/g" "$SITE/preview.html"

# مسار لكل بناء: الصفحة الحقيقية على /<build>/index.html والجذر صفحة تحويل صغيرة.
# آخر بنائين بيفضلوا صفحات كاملة، واللي أقدم منهم بيبقى تحويلة (build_shell.py).
LIVE_VER=$(curl -fsSL "$LIVE_BASE/version.json?t=$(date +%s)") || { echo "::error::مش قادر أقرا version.json الحي ($LIVE_BASE) — وقفت بدل ما أبني موقع من غير مسار النسخة السابقة"; exit 1; }
KEEP=""
for k in $(python3 ci/build_info.py keep --live "$LIVE_VER" --build "$BUILD"); do
  if ! python3 ci/build_info.py complete "$SITE/$k/index.html" "$k"; then
    mkdir -p "$SITE/$k"
    curl -fsSL "$LIVE_BASE/$k/index.html?t=$(date +%s)" -o "$SITE/$k/index.html" || true
  fi
  if python3 ci/build_info.py complete "$SITE/$k/index.html" "$k"; then KEEP="$KEEP $k"; else echo "::notice::البناء $k مش موجود كامل — هيبقى تحويلة"; fi
done
# مسارات بناء قديمة ممكن تكون متحفوظة كأيقونة على التليفون
if [ -f old_builds.txt ]; then
  while read -r ob; do [ -n "$ob" ] && mkdir -p "$SITE/$ob"; done < old_builds.txt
fi
PYTHONPATH=. python3 build_shell.py "$SITE" "$BUILD" "$BASEPATH" $KEEP
mkdir -p "$SITE/data"
python3 - "$SITE" "$BUILD" $KEEP <<'PY'
import json, sys
json.dump({"build": sys.argv[2], "prev": sys.argv[3:], "complete": False}, open(sys.argv[1] + "/data/build.json", "w"))
PY
echo "shell: ${BASEPATH}/${BUILD}/index.html  kept:${KEEP:- none}"
mkdir -p "$SITE/data/api"
cp data/premarket_log.json "$SITE/data/api/premarket_log.json" || echo "::notice::مفيش premarket_log.json في التشغيل ده"
cp data/events.json "$SITE/data/api/events.json" || echo "::notice::مفيش events.json في التشغيل ده"
cp data/news.json "$SITE/data/api/news.json" || echo "::notice::مفيش news.json في التشغيل ده"
cp data/delist.json "$SITE/data/api/delist.json" || echo "::notice::مفيش delist.json في التشغيل ده"
cp data/offers.json "$SITE/data/api/offers.json" || echo "::notice::مفيش offers.json في التشغيل ده"
cp data/danger.json "$SITE/data/api/danger.json" || echo "::notice::مفيش danger.json في التشغيل ده"
# drop_reasons.py: ملف لكل سهم على فرع drop-data. مش موجود = الصفحة بتقرا الفرع على طول
if git fetch -q --depth 1 origin drop-data 2>/dev/null; then rm -rf "$SITE/data/api/drops"; mkdir -p "$SITE/data/api/drops"; git archive FETCH_HEAD us egx | tar -x -C "$SITE/data/api/drops" || echo "::notice::فرع drop-data ناقص"; else echo "::notice::مفيش فرع drop-data في التشغيل ده"; fi
cp data/accuracy.json "$SITE/data/api/accuracy.json"      # plan_accuracy.py — تبويب «دقة السكرينر»
# سجل التجميد المحفوظ في الريبو: بيتنشر مع كل بناء، والملف اللي الرن ده كتبه ما بيتلمسش
mkdir -p "$SITE/data/freeze"
cp -n data/freeze/*.json "$SITE/data/freeze/" 2>/dev/null || echo "::notice::مفيش سجل تجميد محفوظ في الريبو"
# آخر نسخة سليمة من اللوحتين: الصفحة بتقراها لو الملف الأساسي مرجعش، ومكتوب عليها «قديم من»
mkdir -p "$SITE/data/last-good"
for f in scan.json egx-scan.json; do cp "data/last-good/$f" "$SITE/data/last-good/$f" || echo "::notice::مفيش نسخة محفوظة من $f"; done
cp manifest.webmanifest icon.png "$SITE/"
sed -i "s/__BUILD__/${BUILD}/g" "$SITE/manifest.webmanifest"
cp icon-180.png icon-192.png icon-512.png icon-512-maskable.png "$SITE/"
# فحص نهائي: النسخة المحقونة = ملفات الريبو، ومفيش وسم data-inline متساب
python3 ci/inline_libs.py --check "$SITE/index.html" "$SITE/$BUILD/index.html"
