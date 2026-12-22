#!/usr/bin/env node
'use strict';
// BessHawk publish guard. Run it AFTER the scan writes its files into the site folder
// and BEFORE the Pages deploy. For every data file in the manifest it ships the NEWER
// valid copy of (this run's file, the file that is live now). So:
//   - a failed/empty/broken scan never replaces good live data,
//   - an EGX deploy can never roll the US file back (and the other way round),
//   - a late run can never overwrite a newer one.
// It also writes data/status.json (every attempt, success or not) for the page and watchdog.
//
// node bh-publish.js --manifest bh-data-manifest.json --site _site \
//      --live https://OWNER.github.io/REPO/ --expect us_pre [--strict]
const fs = require('fs');
const path = require('path');
const B = require('./bh-data.js');
const S = require('./bh-session.js');

// صلاحية الملف = شكله (bh-data) + جلسته: ملف ما قبل الفتح لازم يكون من شموع ما قبل الفتح ومش نسخة من لوحة أمس
function judge(data, f, now, board) {
  const v = B.validate(data, f, now);
  if (v.ok && f.session === 'preopen') {
    const why = S.preopenProblem(data, board);
    if (why) return { ok: false, t: v.t, rows: v.rows, error: 'session: ' + why };
  }
  return v;
}
// ملف أحدث في وقت الكتابة بس من جلسة أقدم ما يستبدلش الحي (بس لو الاتنين مكتوب جواهم الجلسة)
const olderSession = (a, b) => !!(a && b && a.dataSession && b.dataSession && a.dataSession.date < b.dataSession.date);

function args(argv) {
  const a = { expect: [] };
  for (let i = 2; i < argv.length; i++) {
    const k = argv[i];
    if (k === '--strict') a.strict = true;
    else if (k === '--expect') a.expect.push(...String(argv[++i] || '').split(',').filter(Boolean));
    else if (k.startsWith('--')) a[k.slice(2)] = argv[++i];
  }
  return a;
}

async function fetchLive(liveRoot, file, fetchFn) {
  if (!liveRoot) return null;
  const url = B.resolveDataUrl(file, new URL(liveRoot).pathname, new URL(liveRoot).origin, Date.now());
  for (let k = 0; k < 3; k++) {
    try {
      const r = await fetchFn(url, { headers: { 'Cache-Control': 'no-cache' } });
      if (r.status === 404) return null;
      if (r.ok) return { text: await r.text() };
    } catch (e) { /* retry */ }
    await new Promise(r => setTimeout(r, 1500 * (k + 1)));
  }
  return { error: 'live unreachable' };
}
const parse = s => { try { return JSON.parse(s); } catch (e) { return undefined; } };

async function publish(opt) {
  const fetchFn = opt.fetch || globalThis.fetch;
  const now = opt.now || Date.now();
  const man = typeof opt.manifest === 'string' ? JSON.parse(fs.readFileSync(opt.manifest, 'utf8')) : opt.manifest;
  const live = opt.live || man.live;
  const statusFile = man.status || 'data/status.json';
  const expect = new Set(opt.expect || []);
  const prevRes = await fetchLive(live, statusFile, fetchFn);
  const prev = (prevRes && parse(prevRes.text)) || { files: {} };
  const status = { built_at: new Date(now).toISOString(), run_id: opt.runId || process.env.GITHUB_RUN_ID || null, files: {} };
  const problems = [];

  let board = null;
  for (const f of man.files) {
    const key = f.key || f.file;
    const p = path.join(opt.site, f.file);
    const localText = fs.existsSync(p) ? fs.readFileSync(p, 'utf8') : null;
    const local = localText == null ? undefined : parse(localText);
    const vl = localText == null ? { ok: false, error: 'not produced by this run' } : judge(local, f, now, board);
    const lv = await fetchLive(live, f.file, fetchFn);
    const liveData = lv && lv.text != null ? parse(lv.text) : undefined;
    const vv = liveData === undefined ? { ok: false, error: (lv && lv.error) || 'no live copy' } : judge(liveData, f, now, board);

    let source, chosen;
    if (vl.ok && (!vv.ok || (vl.t >= vv.t && !olderSession(local, liveData)))) { source = 'this-run'; chosen = vl; }
    else if (vv.ok) {
      source = 'kept-live'; chosen = vv;
      fs.mkdirSync(path.dirname(p), { recursive: true });
      fs.writeFileSync(p, lv.text);
    } else {
      source = 'none'; chosen = vl;
      if (localText != null && f.required === false) fs.unlinkSync(p);   // ملف مرفوض ما يتنشرش: الصفحة بتقول «مفيش بيانات»
    }
    const shipped = source === 'this-run' ? local : source === 'kept-live' ? liveData : null;
    if (key === 'us_board') board = shipped;

    const p0 = (prev.files && prev.files[key]) || {};
    const expected = expect.has(key);
    const refreshed = source === 'this-run' && (!vv.ok || vl.t > vv.t);
    const iso = t => (Number.isFinite(t) ? new Date(t).toISOString() : null);
    let ok, error, attempt_at, last_success_at;
    if (expected) {                       // this run was supposed to refresh this file
      ok = source === 'this-run' && !local.lastGood;
      error = ok ? null : local && local.lastGood ? 'restored from the last good copy' : (vl.ok ? 'scan output older than live copy' : vl.error);
      attempt_at = iso(now);
      last_success_at = ok ? iso(now) : (p0.last_success_at || null);
    } else {                              // not this run's file: keep what the last attempt said
      ok = source === 'none' ? false : (p0.ok !== false);
      error = source === 'none' ? (vv.error || vl.error) : (p0.ok === false ? (p0.error || null) : null);
      attempt_at = p0.attempt_at || null;
      last_success_at = p0.last_success_at || null;
    }
    status.files[key] = {
      file: f.file, generated_at: iso(chosen.t), rows: chosen.rows == null ? null : chosen.rows,
      session_date: shipped ? S.sessionOf(shipped, f.market || 'US') : null,
      stale_since: (shipped && shipped.lastGood && shipped.lastGood.staleSince) || null,
      source, ok, attempt_at, last_success_at, error
    };
    if (expected && !ok) problems.push(`${key}: ${error}`);
    if (!expected && source === 'none' && f.required !== false) problems.push(`${key}: no valid copy anywhere (this run: ${vl.error}; live: ${vv.error})`);
    if (opt.log !== false) console.log(`[bh-publish] ${key}: ${source}${refreshed ? ' (new)' : ''} t=${status.files[key].generated_at} rows=${status.files[key].rows}${error ? ' err=' + error : ''}`);
  }
  const sp = path.join(opt.site, statusFile);
  fs.mkdirSync(path.dirname(sp), { recursive: true });
  fs.writeFileSync(sp, JSON.stringify(status, null, 1));
  return { status, problems };
}

if (require.main === module) {
  const a = args(process.argv);
  if (!a.manifest || !a.site) { console.error('usage: bh-publish.js --manifest m.json --site DIR [--live URL] [--expect key,...] [--strict]'); process.exit(2); }
  publish({ manifest: a.manifest, site: a.site, live: a.live, expect: a.expect, runId: a['run-id'] }).then(({ problems }) => {
    const out = process.env.GITHUB_OUTPUT;
    if (out) fs.appendFileSync(out, `ok=${problems.length ? 'false' : 'true'}\nproblems=${problems.join(' | ').replace(/\n/g, ' ')}\n`);
    for (const p of problems) console.log(`::error title=BessHawk data::${p}`);
    process.exit(problems.length && a.strict ? 1 : 0);
  }).catch(e => { console.error(e); process.exit(1); });
}
module.exports = { publish, args };
