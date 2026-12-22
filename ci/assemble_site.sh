#!/usr/bin/env bash
# يجمّع ملفات التطبيق في site/ — خطوة واحدة للسوقين (كانت متكررة في screener.yml وegx.yml).
# usage: ci/assemble_site.sh SITE_DIR
set -euo pipefail
SITE="${1:-site}"
SHA=$(echo "${GITHUB_SHA:-local000}" | cut -c1-7)
OWNER_LC=$(echo "${GITHUB_REPOSITORY%%/*}" | tr 'A-Z' 'a-z')
REPONAME="${GITHUB_REPOSITORY#*/}"
if [ "$(echo "$REPONAME" | tr 'A-Z' 'a-z')" = "$OWNER_LC.github.io" ]; then BASEPATH=""; else BASEPATH="/$REPONAME"; fi
LIVE_BASE="https://$OWNER_LC.github.io${BASEPATH}"

mkdir -p "$SITE"
cp site_index.html "$SITE/index.html"
rm -f "$SITE/data/studies.json"
if [ -f site_preview.html ]; then cp site_preview.html "$SITE/preview.html"; fi
cp bh-rules.js bh_data.js bh-adv.js bh-day.js bh-playbook.js "$SITE/"
# مكتبة قواعد واحدة: الصفحة بتاخد نفس بايتات الملفات اللي السيرفر بيشغّلها
python3 ci/inline_libs.py "$SITE/index.html"
if [ -f "$SITE/preview.html" ]; then python3 ci/inline_libs.py "$SITE/preview.html"; fi
sed -i "s/__BUILD__/${SHA}/g" "$SITE/index.html"
[ -f "$SITE/preview.html" ] && sed -i "s/__BUILD__/${SHA}/g" "$SITE/preview.html"

# مسار لكل بناء: القشرة الحقيقية على /<sha>/index.html والجذر صفحة تحويل صغيرة
PREV=$(curl -fsSL "$LIVE_BASE/version.json?t=$(date +%s)" | python3 -c "import sys,json;print(json.load(sys.stdin).get('v',''))") || { echo "::error::مش قادر أقرا version.json الحي ($LIVE_BASE) — وقفت بدل ما أبني موقع من غير مسار النسخة السابقة"; exit 1; }
if [ -n "$PREV" ] && [ "$PREV" != "$SHA" ]; then
  mkdir -p "$SITE/$PREV"
  curl -fsSL "$LIVE_BASE/$PREV/index.html" -o "$SITE/$PREV/index.html" || { echo "::notice::نسخة $PREV مش موجودة على الحي — مش هنعمل مسار تحويل ليها"; rm -rf "${SITE:?}/$PREV"; }
fi
# مسارات بناء قديمة ممكن تكون متحفوظة كأيقونة على التليفون: build_shell.py بيحوّلها لصفحة تحويل للجذر
if [ -f old_builds.txt ]; then
  while read -r ob; do
    [ -n "$ob" ] || continue
    [ "$ob" = "$SHA" ] && continue
    mkdir -p "$SITE/$ob"
    if [ ! -f "$SITE/$ob/index.html" ]; then
      curl -fsSL "$LIVE_BASE/$ob/index.html" -o "$SITE/$ob/index.html" || { echo "::notice::نسخة قديمة $ob مش موجودة — كتبت صفحة تحويل فاضية"; echo "" > "$SITE/$ob/index.html"; }
    fi
  done < old_builds.txt
fi
python3 build_shell.py "$SITE" "$SHA" "$BASEPATH"
echo "shell: ${BASEPATH}/${SHA}/index.html  previous: ${PREV:-none}"
mkdir -p "$SITE/data/api"
cp data/premarket_log.json "$SITE/data/api/premarket_log.json" || echo "::notice::مفيش premarket_log.json في التشغيل ده"
cp data/events.json "$SITE/data/api/events.json" || echo "::notice::مفيش events.json في التشغيل ده"
cp data/news.json "$SITE/data/api/news.json" || echo "::notice::مفيش news.json في التشغيل ده"
# سجل التجميد المحفوظ في الريبو: بيتنشر مع كل بناء، والملف اللي الرن ده كتبه ما بيتلمسش
mkdir -p "$SITE/data/freeze"
cp -n data/freeze/*.json "$SITE/data/freeze/" 2>/dev/null || echo "::notice::مفيش سجل تجميد محفوظ في الريبو"
cp manifest.webmanifest icon.png "$SITE/"
sed -i "s/__BUILD__/${SHA}/g" "$SITE/manifest.webmanifest"
cp icon-180.png icon-192.png icon-512.png icon-512-maskable.png "$SITE/"
# فحص نهائي: النسخة المحقونة = ملفات الريبو، ومفيش وسم data-inline متساب
python3 ci/inline_libs.py --check "$SITE/index.html" "$SITE/$SHA/index.html"
