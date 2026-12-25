'use strict';
const assert = require('assert');
const S = require('./bh-session.js'), { publish } = require('./bh-publish.js'), W = require('./bh-watchdog.js'), D = require('./bh-daily-check.js');
const fs = require('fs'), os = require('os'), path = require('path');
const man = JSON.parse(fs.readFileSync(path.join(__dirname, 'bh-data-manifest.json'), 'utf8'));
let n = 0; const ok = (c, m) => { assert.ok(c, m); n++; }; const eq = (a, b, m) => { assert.deepStrictEqual(a, b, m); n++; };
const T = s => Date.parse(s), PRE = T('2026-12-22T14:05:00Z');      // 09:05 نيويورك يوم 22 ديسمبر

// لوحة 21 ديسمبر، والملف الغلط زي ما اتنشر فعلاً: أرقام 21 مكتوب عليها 22 ديسمبر 09:04
const rows = [{ ticker: 'CARS', price: 16.93, changePct: 31.96 }, ...Array.from({ length: 40 }, (_, i) => ({ ticker: 'T' + i, price: 10 + i, changePct: 0.5 + i }))];
const board = { generated_at: '2026-12-22T07:57:54Z', asOf: '2026-12-21 16:00 ET', session: 'closed', stocks: rows, dataSession: { market: 'US', date: '2026-12-21', phase: 'closed', priceTime: '2026-12-21T21:00:00Z' } };
const bad = { ...board, generated_at: '2026-12-22T14:04:09Z', asOf: '2026-12-22 09:04 ET — بيانات جلسة ما قبل الافتتاح', session: 'premarket', dataSession: undefined };
const ds = { market: 'US', date: '2026-12-22', phase: 'premarket', priceTime: '2026-12-22T14:00:00Z' };
const good = { ...bad, dataSession: ds, stocks: rows.map(r => ({ ...r, price: +(r.price * 1.003).toFixed(4), changePct: 0.3, priceDate: '2026-12-22', chgDate: '2026-12-22' })) };

eq(S.preopenRefusal(bad, board, PRE), 'nosession', 'الملف اللي اتنشر يوم 22 بيترفض');
eq(S.preopenRefusal({ ...bad, dataSession: ds }, board, PRE), 'copy', 'حتى لو اتكتب عليه جلسة النهارده، هو نسخة من لوحة أمس');
eq(S.preopenRefusal(good, board, PRE), null);
eq(S.preopenRefusal(good, board, PRE + 864e5), 'olddate', 'ملف أمس ما يتعرضش النهارده');
eq(S.preopenRefusal(null, board, PRE), 'missing');
eq(S.row({ changePct: 31.96, chgDate: '2026-12-21', priceDate: '2026-12-22' }, '2026-12-22').chg, null, 'نسبة أمس جنب سعر النهارده = مفيش نسبة');
eq(S.row({ changePct: 1 }, '2026-12-22').chg, 1);
eq(S.boardStale(board, 'US', T('2026-12-22T15:00:00Z'), 60).stale, false, 'أول ساعة بعد الفتح سماح');
eq(S.boardStale(board, 'US', T('2026-12-22T16:00:00Z'), 60), { stale: true, date: '2026-12-21', want: '2026-12-22' });
eq(S.boardStale(board, 'US', PRE, 60).stale, false);

(async () => {
  // ---- الحاجز ----
  const reply = m => async u => { const f = Object.keys(m).find(k => new URL(u).pathname === '/screener/' + k); return f != null ? new Response(typeof m[f] === 'string' ? m[f] : JSON.stringify(m[f])) : new Response('', { status: 404 }); };
  const site = files => { const d = fs.mkdtempSync(path.join(os.tmpdir(), 'bh-')); for (const [f, j] of Object.entries(files)) { fs.mkdirSync(path.dirname(path.join(d, f)), { recursive: true }); fs.writeFileSync(path.join(d, f), JSON.stringify(j)); } return d; };
  const US = 'data/api/scan.json', PO = 'data/api/scan_preopen.json', EG = 'data/api/egx/scan.json';
  const run = (local, live, expect) => { const d = site(local); return publish({ manifest: man, site: d, fetch: reply(live), now: PRE, expect, log: false }).then(r => ({ ...r, d })); };
  let r = await run({ [US]: board, [PO]: bad }, {}, []);
  ok(!fs.existsSync(path.join(r.d, PO)), 'الحاجز بيشيل ملف ما قبل الفتح المرفوض');
  r = await run({ [US]: board }, { [PO]: bad }, []);
  ok(!fs.existsSync(path.join(r.d, PO)), 'والملف الغلط اللي على الحي ما بيرجعش');
  r = await run({ [US]: board, [PO]: good }, {}, ['us_preopen']);
  ok(fs.existsSync(path.join(r.d, PO)) && r.status.files.us_preopen.session_date === '2026-12-22' && r.status.files.us_preopen.ok);
  r = await run({ [US]: { ...board, lastGood: { staleSince: 'x' } } }, {}, ['us_board']);
  ok(r.problems.some(p => p.startsWith('us_board: restored')), 'نسخة مسترجعة ما تتحسبش تحديث');
  const today = { ...board, generated_at: '2026-12-22T14:00:00Z', dataSession: { ...board.dataSession, date: '2026-12-22' } };
  r = await run({ [US]: { ...board, generated_at: '2026-12-22T14:04:00Z' } }, { [US]: today }, []);
  eq(r.status.files.us_board.source, 'kept-live', 'ملف مكتوب أحدث من جلسة أقدم ما يستبدلش الحي');

  // ---- قايمة محفوظة في المتصفح: CARS 21/12 20:15 القاهرة اتعرضت يوم 22 على إنها النهارده ----
  const CARS = T('2026-12-21T18:15:19Z');
  eq(S.scanExpired('US', CARS, T('2026-12-22T17:35:00Z')), true, 'قايمة امبارح وقت جلسة النهارده');
  eq(S.scanExpired('US', CARS, T('2026-12-22T09:30:00Z')), true, 'وقبل فتح النهارده');
  eq(S.scanExpired('US', CARS, T('2026-12-21T23:30:00Z')), false, 'بعد نص الليل في القاهرة لسه نفس الجلسة');
  eq(S.scanExpired('US', T('2026-12-22T13:00:00Z'), T('2026-12-22T15:00:00Z')), false, 'قايمة ما قبل الفتح تفضل لجلسة نفس اليوم');
  eq(S.scanExpired('US', T('2026-12-18T19:00:00Z'), T('2026-12-20T12:00:00Z')), false, 'الويك إند: آخر جلسة هي الجمعة');
  eq(S.scanExpired('US', undefined, CARS), true, 'من غير وقت فحص');

  // ---- الـwatchdog: الملف مكتوب من دقيقة بس أسعاره أمس ----
  let w = await W.check({ manifest: man, dry: true, now: PRE, fetch: reply({ [US]: board, [PO]: bad }) });
  eq(w.find(x => x.key === 'us_preopen').state, 'stale');
  w = await W.check({ manifest: man, dry: true, now: PRE, fetch: reply({ [US]: board, [PO]: good }) });
  eq(w.find(x => x.key === 'us_preopen').state, 'live');

  // ---- الفحص اليومي ----
  const egx = { generated_at: '2026-12-22T12:44:00Z', dataSession: { market: 'EGX', date: '2026-12-22' }, stocks: rows };
  const fresh = { updated: '2026-12-22T13:00:00Z' };
  const base = { 'version.json': { v: 'abc1234' }, 'abc1234/': '<html>…<!-- bh-build-complete:abc1234 -->', '': 'location.replace(UP + id', [US]: board, [PO]: good, [EG]: egx, 'data/api/news.json': fresh, 'data/api/events.json': fresh };
  const day = (over, now = PRE) => D.inspect({ manifest: man, now, retryMs: 0, fetch: reply({ ...base, ...over }) }).then(x => x.problems);
  eq(await day({}), [], 'موقع سليم = مفيش تنبيه');
  ok((await day({ [PO]: bad }))[0].startsWith('us_preopen'), 'بعد 09:00 ملف ما قبل الفتح القديم بيتمسك');
  ok((await day({ 'abc1234/': '<html>نص' }))[0].includes('مش مكتملة'));
  ok((await day({ '': '<meta http-equiv="refresh" content="0;url=./x/">' }))[0].includes('صفحة الفتح'));
  ok((await day({}, T('2026-12-22T16:30:00Z'))).some(p => p.includes('جلسته 2026-12-21 والمفروض 2026-12-22')), 'لوحة أمس بعد الفتح بساعتين');
  ok((await day({ [US]: { ...board, lastGood: { staleSince: '2026-12-21T21:00:00Z' } } })).some(p => p.includes('قديم من 2026-12-21')));
  ok((await day({ [US]: { ...board, stocks: [{ ticker: 'A', price: 1, changePct: 5, priceDate: '2026-12-21', chgDate: '2026-12-18' }] } })).some(p => p.includes('جلسة تانية')));
  // التنبيه نفسه: issue بيتفتح مع المشكلة وبيتقفل لما تتحل
  const calls = [];
  const withGh = (files, open) => async (u, o) => { if (!u.startsWith('https://api.github.com')) return reply(files)(u); calls.push(o.method + ' ' + new URL(u).pathname.split('/r/')[1]); return new Response(JSON.stringify(o.method === 'GET' ? open : {})); };
  await D.check({ manifest: man, now: PRE, retryMs: 0, token: 't', repo: 'o/r', fetch: withGh({ ...base, [PO]: bad }, []) });
  await D.check({ manifest: man, now: PRE, retryMs: 0, token: 't', repo: 'o/r', fetch: withGh(base, [{ number: 7, title: D.TITLE }]) });
  eq(calls, ['GET issues', 'POST issues', 'GET issues', 'POST issues/7/comments', 'PATCH issues/7']);
  eq([S.closeMin('US', '2026-12-24'), S.closeMin('US', '2026-12-23')], [780, 960]);   // نص يوم 13:00، والعادي 16:00
  console.log(`bh-session: ${n} checks passed`);
})().catch(e => { console.error(e); process.exit(1); });
