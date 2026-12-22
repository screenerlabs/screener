#!/usr/bin/env bash
# كل فحوص الـCI في مكان واحد، تشتغل محلياً بنفس الأمر: bash ci/run_ci.sh
# (الـsmoke test بيحتاج Chrome و puppeteer-core؛ لو مش موجودين بيتخطى ويقول كده — في الـCI موجودين)
set -euo pipefail
cd "$(dirname "$0")/.."
echo "::group::JS tests"; npm test; echo "::endgroup::"
echo "::group::Financial pipeline (rank_pool -> api_scan)"; python3 -W ignore -m unittest tests.test_fin_pipeline -v; echo "::endgroup::"
echo "::group::Python regression tests"; python3 -W ignore -m unittest discover -s tests -v; echo "::endgroup::"
echo "::group::One rules library (no hand copy in the page sources)"; python3 ci/inline_libs.py --check-source site_index.html site_preview.html; echo "::endgroup::"
echo "::group::One publish path"; python3 ci/check_workflows.py; echo "::endgroup::"

echo "::group::Fixture build through the same steps as a real deploy"
SITE=$(mktemp -d)/site
REF=$(python3 ci/make_fixture_site.py "$SITE")
export GITHUB_SHA="${GITHUB_SHA:-ci00000000000}" GITHUB_REPOSITORY="${GITHUB_REPOSITORY:-screenerlabs/screener}"
BUILD=$(python3 ci/build_info.py id)
bash ci/assemble_site.sh "$SITE"
python3 publish_check.py "$SITE" --only=US
SITE_DIR="$SITE" python3 drop_stale_preopen.py
node bh-publish.js --manifest bh-data-manifest.json --site "$SITE" --expect us_board --strict --live http://127.0.0.1:9/
python3 verify_page.py --site "$SITE" --manifest bh-data-manifest.json --expect us_board --market us
python3 ci/seal_build.py --site "$SITE"
echo "::endgroup::"

echo "::group::Page smoke test in a real browser"
CHROME="${CHROME_PATH:-$(command -v google-chrome || command -v chromium || true)}"
if [ -n "$CHROME" ] && node -e "require.resolve('puppeteer-core')" >/dev/null 2>&1; then
  REPONAME="${GITHUB_REPOSITORY#*/}"
  CHROME_PATH="$CHROME" node ci/page_smoke.mjs --site "$SITE" --build "$BUILD" --base "/$REPONAME" --ref "$REF"
  CHROME_PATH="$CHROME" node ci/session_smoke.mjs --site "$SITE" --build "$BUILD"
  CHROME_PATH="$CHROME" node ci/mobile_overflow.mjs --site "$SITE" --build "$BUILD" --base "/$REPONAME"
  CHROME_PATH="$CHROME" node ci/resume_smoke.mjs --site "$SITE" --build "$BUILD" --base "/$REPONAME"
else
  echo "skipped: no Chrome or no puppeteer-core here (npm install --no-save puppeteer-core@23)"
  [ -n "${CI:-}" ] && { echo "::error::the smoke test must run in CI"; exit 1; }
fi
echo "::endgroup::"
echo "CI: all checks passed"
