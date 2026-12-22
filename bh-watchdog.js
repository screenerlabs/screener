#!/usr/bin/env node
'use strict';
// BessHawk watchdog. Runs on its own schedule (and can be pinged from outside).
// Looks at the LIVE site, not at the scan job, so it catches every cause:
// a skipped cron slot, a failed scan, a failed deploy, a wrong path, a CDN copy.
// During a market window, if a file is older than maxAgeMin it:
//   1) dispatches the scan workflow (unless one is already queued/running),
//   2) opens (or updates) one GitHub issue per file -> you get an email/push from GitHub.
// When the file is fresh again it closes the issue.
//
// env: GITHUB_TOKEN, GITHUB_REPOSITORY=owner/repo, BH_LIVE=https://owner.github.io/repo/, BH_REF=main
// node bh-watchdog.js --manifest bh-data-manifest.json [--dry]
const fs = require('fs');
const B = require('./bh-data.js');
const S = require('./bh-session.js');
const LABEL = 'bh-stale-data';

function gh(fetchFn, token, repo) {
  return async (method, p, body) => {
    const r = await fetchFn(`https://api.github.com/repos/${repo}${p}`, {
      method,
      headers: { Authorization: `Bearer ${token}`, Accept: 'application/vnd.github+json', 'X-GitHub-Api-Version': '2022-11-28', 'Content-Type': 'application/json' },
      body: body ? JSON.stringify(body) : undefined
    });
    if (r.status === 204) return null;
    const j = await r.json().catch(() => null);
    if (!r.ok) throw new Error(`GitHub ${method} ${p}: ${r.status} ${j && j.message}`);
    return j;
  };
}

async function check(opt) {
  const fetchFn = opt.fetch || globalThis.fetch;
  const now = opt.now || Date.now();
  const man = typeof opt.manifest === 'string' ? JSON.parse(fs.readFileSync(opt.manifest, 'utf8')) : opt.manifest;
  const live = opt.live || man.live;
  const root = new URL(live);
  const api = opt.dry ? null : gh(fetchFn, opt.token, opt.repo);
  const getLive = async file => {
    try {
      const r = await fetchFn(B.resolveDataUrl(file, root.pathname, root.origin, now), { headers: { 'Cache-Control': 'no-cache' } });
      if (!r.ok) return { error: `HTTP ${r.status}` };
      return { data: await r.json() };
    } catch (e) { return { error: e.message }; }
  };
  const st = await getLive(man.status || 'data/status.json');
  const status = (st.data && st.data.files) || {};
  let openIssues = [];
  if (api) openIssues = await api('GET', `/issues?state=open&labels=${LABEL}&per_page=100`);
  const report = [];
  const dispatched = new Set();

  let board = null;
  for (const f of man.files) {
    const key = f.key || f.file;
    const res = await getLive(f.file);
    if (key === 'us_board') board = res.data || null;
    const v = res.data ? B.validate(res.data, f, now) : { ok: false, error: res.error };
    const fr = v.ok ? B.freshness(v.t, f, now) : { state: B.inWindow(f.window, now) ? 'stale' : 'closed', age: null };
    // عمر الملف لوحده مش كفاية: يوم 22 ديسمبر الملف كان مكتوب من 5 دقايق وأسعاره بتاعة أمس
    let sess = null;
    if (v.ok && f.session && B.inWindow(f.window, now)) {
      if (f.session === 'preopen') sess = S.preopenRefusal(res.data, board, now);
      else { const b = S.boardStale(res.data, f.market || 'US', now, f.graceMin); if (b.stale) sess = `${b.date} instead of ${b.want}`; }
      if (sess) fr.state = 'stale';
    }
    const s = status[key] || {};
    const title = `[BessHawk] ${key} data is stale`;
    const issue = openIssues.find(i => i.title === title);
    const row = { key, state: fr.state, age: fr.age, error: v.ok ? null : v.error, lastAttemptError: s.ok === false ? s.error : null };
    if (fr.state === 'stale') {
      const why = !v.ok ? `live file invalid/unreachable: ${v.error}`
        : sess ? `wrong session in the live file: ${sess}`
        : s.ok === false ? `last scan attempt failed at ${s.attempt_at}: ${s.error}`
        : (s.attempt_at && B.ageMin(B.parseTime(s.attempt_at), now) > (f.maxAgeMin || 10)) ? `no scan attempt since ${s.attempt_at} (schedule skipped or deploy failed)`
        : 'no new data reached the site';
      row.why = why;
      if (api && f.workflow && !dispatched.has(f.workflow + JSON.stringify(f.inputs || {}))) {
        const busy = [];
        for (const stt of ['queued', 'in_progress']) {
          const r = await api('GET', `/actions/workflows/${f.workflow}/runs?status=${stt}&per_page=20`);
          busy.push(...((r && r.workflow_runs) || []));
        }
        const startedRecently = busy.some(r => now - Date.parse(r.created_at) < 20 * 60000);
        if (!startedRecently) {
          await api('POST', `/actions/workflows/${f.workflow}/dispatches`, { ref: opt.ref || 'main', inputs: f.inputs || {} });
          row.dispatched = true;
        } else row.dispatched = 'already running';
        dispatched.add(f.workflow + JSON.stringify(f.inputs || {}));
      }
      const body = `**${key}** (${f.file}) is ${fr.age == null ? 'missing' : fr.age + ' min old'} at ${new Date(now).toISOString()}.\n\nWhy: ${why}\n\nWatchdog action: ${row.dispatched === true ? 'started the scan workflow again' : row.dispatched || 'none'}.`;
      if (api) {
        if (!issue) await api('POST', '/issues', { title, body, labels: [LABEL] });
        else if (now - Date.parse(issue.updated_at) > 30 * 60000) await api('POST', `/issues/${issue.number}/comments`, { body });
      }
    } else if (issue && (fr.state === 'live' || fr.state === 'closed') && v.ok) {
      if (api) {
        await api('POST', `/issues/${issue.number}/comments`, { body: `Recovered: ${key} updated ${new Date(v.t).toISOString()} (${fr.age} min old).` });
        await api('PATCH', `/issues/${issue.number}`, { state: 'closed' });
      }
      row.closedIssue = issue.number;
    }
    report.push(row);
  }
  return report;
}

if (require.main === module) {
  const a = process.argv.slice(2);
  const mi = a.indexOf('--manifest');
  const opt = {
    manifest: mi >= 0 ? a[mi + 1] : 'bh-data-manifest.json',
    dry: a.includes('--dry'),
    token: process.env.GITHUB_TOKEN, repo: process.env.GITHUB_REPOSITORY,
    live: process.env.BH_LIVE, ref: process.env.BH_REF || 'main'
  };
  check(opt).then(r => {
    for (const x of r) console.log(`[watchdog] ${x.key}: ${x.state}${x.age != null ? ' ' + x.age + 'min' : ''}${x.why ? ' — ' + x.why : ''}${x.dispatched ? ' → dispatched: ' + x.dispatched : ''}`);
    const bad = r.filter(x => x.state === 'stale');
    if (bad.length && process.env.GITHUB_STEP_SUMMARY) fs.appendFileSync(process.env.GITHUB_STEP_SUMMARY, bad.map(x => `- ❌ ${x.key}: ${x.why}`).join('\n') + '\n');
  }).catch(e => { console.error(e); process.exit(1); });
}
module.exports = { check, gh, LABEL };
