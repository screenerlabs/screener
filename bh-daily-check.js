#!/usr/bin/env node
'use strict';
// الفحص اليومي على الموقع الحي نفسه، مش على الكود ولا على سجل التشغيل.
// بيفتح الموقع زي ما المستخدم بيفتحه ويتأكد إن:
//   1) version.json بيشاور على بناء مكتمل، والجذر مش بيلف
//   2) كل ملف في bh-data-manifest.json جلسته هي الجلسة الصح في الوقت ده
//   3) من 09:00 نيويورك: ملف ما قبل الفتح من شموع النهارده ومش نسخة من لوحة أمس
//   4) الأخبار والأحداث مش أقدم من الحد بتاعها (daily في الـmanifest)
//   5) الصفحة بتعرض نسخة مسترجعة (lastGood)؟ بيقول من إمتى
// لو فيه مشكلة: بيفتح issue واحد (أو يكمّل على المفتوح) والـjob بيفشل، فـGitHub بيبعت إيميل. ولما تتحل بيقفله.
//
// node bh-daily-check.js --manifest bh-data-manifest.json [--dry]
const fs = require('fs');
const B = require('./bh-data.js');
const S = require('./bh-session.js');
const { gh } = require('./bh-watchdog.js');
const LABEL = 'bh-daily-check';
const TITLE = '[BessHawk] الفحص اليومي على الموقع الحي لقى مشكلة';
const WHY = { missing: 'مش موجود', nosession: 'مش مكتوب جواه جلسته، أو أسعاره مش من ما قبل الفتح', noprice: 'مفيهوش وقت سعر',
  copy: 'نسخة من لوحة الجلسة اللي فاتت', olddate: 'من يوم تاني' };

async function inspect(opt) {
  const fetchFn = opt.fetch || globalThis.fetch, now = opt.now || Date.now(), man = opt.manifest;
  const live = opt.live || man.live, root = new URL(live);
  const problems = [], passed = [];
  const say = (ok, name, why) => (ok ? passed.push(name) : problems.push(`${name}: ${why}`));
  const get = async (file, json = true) => {
    let last;
    for (let k = 0; k < 3; k++) {                 // عطل شبكة لحظي مش عطل في الموقع
      if (k) await new Promise(r => setTimeout(r, opt.retryMs == null ? 4000 : opt.retryMs));
      try {
        const r = await fetchFn(B.resolveDataUrl(file, root.pathname, root.origin, now + k), { headers: { 'Cache-Control': 'no-cache' } });
        if (!r.ok) { last = `HTTP ${r.status}`; if (r.status === 404) break; continue; }
        const t = await r.text();
        return { data: json ? JSON.parse(t) : t };
      } catch (e) { last = e.message; }
    }
    return { error: last };
  };

  const ver = await get('version.json'), v = ver.data && ver.data.v;
  if (!v) say(false, 'version.json', ver.error || 'من غير رقم بناء');
  else {
    const page = await get(`${v}/`, false), home = await get('', false);
    say(!!page.data && page.data.includes('bh-build-complete:' + v), `بناء ${v}`, page.error || 'الصفحة مش مكتملة');
    say(!!home.data && home.data.includes('location.replace(UP + id'), 'صفحة الفتح', home.error || 'لسه بالتحويل القديم اللي بيلف');
  }

  const files = {};
  for (const f of man.files) files[f.key] = await get(f.file);
  for (const f of man.files) {
    const mk = f.market || 'US', d = files[f.key].data;
    if (f.session === 'preopen') {
      const c = S.clock('US', now);
      if (!S.isSession('US', c.date) || c.min < 540 || c.min >= 960) continue;      // 09:00–16:00 نيويورك
      const why = S.preopenRefusal(d, files.us_board && files.us_board.data, now);
      say(!why, f.key, `${WHY[why] || why}${d ? ` (جلسته ${S.sessionOf(d, 'US') || 'مش معروفة'})` : ` (${files[f.key].error})`}`);
      continue;
    }
    if (!d) { say(false, f.key, files[f.key].error); continue; }
    const st = S.boardStale(d, mk, now, f.graceMin);
    const mixed = (d.stocks || []).filter(r => r.changePct != null && !S.row(r, st.date).ok).length;
    say(!st.stale, f.key, `جلسته ${st.date || 'مش معروفة'} والمفروض ${st.want}`);
    if (mixed) say(false, f.key, `${mixed} سهم نسبتهم من جلسة وسعرهم من جلسة تانية`);
    if (d.lastGood) say(false, f.key, `معروض من النسخة المحفوظة، قديم من ${d.lastGood.staleSince}`);
  }
  for (const f of man.daily || []) {
    const r = await get(f.file);
    const t = r.data ? B.dataTime(r.data) : NaN, h = Math.round((now - t) / 36e5);
    say(h <= f.maxAgeHours, f.file, r.error || (Number.isFinite(h) ? `آخر تحديث من ${h} ساعة (الحد ${f.maxAgeHours})` : 'من غير وقت تحديث'));
  }
  return { problems, passed };
}

async function check(opt) {
  const res = await inspect(opt);
  if (opt.dry) return res;
  const api = gh(opt.fetch || globalThis.fetch, opt.token, opt.repo);
  const open = (await api('GET', `/issues?state=open&labels=${LABEL}&per_page=100`)).find(i => i.title === TITLE);
  const at = new Date(opt.now || Date.now()).toISOString();
  if (res.problems.length) {
    const body = `${at}\n\n${res.problems.map(p => '- ❌ ' + p).join('\n')}\n\nسليم: ${res.passed.join('، ') || 'مفيش'}`;
    if (open) await api('POST', `/issues/${open.number}/comments`, { body });
    else await api('POST', '/issues', { title: TITLE, body, labels: [LABEL] });
  } else if (open) {
    await api('POST', `/issues/${open.number}/comments`, { body: `اتحلت: كل الفحوص عدّت ${at}` });
    await api('PATCH', `/issues/${open.number}`, { state: 'closed' });
  }
  return res;
}

if (require.main === module) {
  const a = process.argv.slice(2), mi = a.indexOf('--manifest');
  check({
    manifest: JSON.parse(fs.readFileSync(mi >= 0 ? a[mi + 1] : 'bh-data-manifest.json', 'utf8')), dry: a.includes('--dry'),
    token: process.env.GITHUB_TOKEN, repo: process.env.GITHUB_REPOSITORY, live: process.env.BH_LIVE || undefined
  }).then(r => {
    for (const p of r.passed) console.log('ok    ' + p);
    for (const p of r.problems) console.log('::error title=BessHawk live check::' + p);
    if (process.env.GITHUB_STEP_SUMMARY) fs.appendFileSync(process.env.GITHUB_STEP_SUMMARY, [...r.problems.map(p => '- ❌ ' + p), ...r.passed.map(p => '- ✅ ' + p)].join('\n') + '\n');
    process.exitCode = r.problems.length ? 1 : 0;
  }).catch(e => { console.error(e); process.exitCode = 1; });
}
module.exports = { inspect, check, LABEL, TITLE };
