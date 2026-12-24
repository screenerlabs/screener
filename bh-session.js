/* قاعدة واحدة: كل رقم يعرف هو من أنهي جلسة. نفس bh_session.py بالحرف (tests/test_sessions.py بيقارنهم).
 * المتصفح: window.BHSession (متحقنة في الصفحة) — Node: require('./bh-session.js') في الحاجز والـwatchdog. */
(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.BHSession = api;
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';
  const TZ = { US: 'America/New_York', EGX: 'Africa/Cairo' };
  const OPEN = { US: 570, EGX: 600 }, PRE_FROM = 240, COPY_RATIO = 0.95, COPY_MIN = 20;
  /* من market_calendar.py — الاختبار بيفشل لو القايمتين اختلفوا */
  const HOLIDAYS = {
    US: ["2026-01-01", "2026-01-19", "2026-02-16", "2026-04-03", "2026-05-25", "2026-06-19", "2026-07-03", "2026-09-07", "2026-11-26", "2026-12-25", "2027-01-01", "2027-01-18", "2027-02-15", "2027-03-26", "2027-05-31", "2027-06-18", "2027-07-05", "2027-09-06", "2027-11-25", "2027-12-24"],
    EGX: ["2026-01-07", "2026-01-25", "2026-03-20", "2026-04-13", "2026-05-01", "2026-06-30", "2026-07-23", "2026-10-06", "2027-01-07", "2027-01-25", "2027-03-20", "2027-05-01", "2027-06-30", "2027-07-23", "2027-10-06"]
  };
  const US_HALF = ["2026-11-27", "2026-12-24", "2027-11-26"];

  function clock(market, now) {
    const p = {};
    for (const x of new Intl.DateTimeFormat('en-GB', { timeZone: TZ[market], year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false }).formatToParts(new Date(now == null ? Date.now() : now))) p[x.type] = x.value;
    return { date: `${p.year}-${p.month}-${p.day}`, min: (+p.hour % 24) * 60 + +p.minute };
  }
  const shift = (ymd, k) => new Date(Date.parse(ymd + 'T00:00:00Z') + k * 864e5).toISOString().slice(0, 10);
  function isSession(market, ymd) {
    const wd = new Date(ymd + 'T00:00:00Z').getUTCDay();
    if (market === 'US' ? (wd === 0 || wd === 6) : (wd === 5 || wd === 6)) return false;
    return !HOLIDAYS[market].includes(ymd);
  }
  function prevSession(market, ymd) { let d = shift(ymd, -1); while (!isSession(market, d)) d = shift(d, -1); return d; }
  const closeMin = (market, ymd) => market === 'US' ? (US_HALF.includes(ymd) ? 780 : 960) : 870;
  /* الجلسة اللي آخر سعر رسمي بتاعها، والمرحلة. قبل الفتح = الجلسة اللي فاتت */
  function current(market, now) {
    const c = clock(market, now), day = isSession(market, c.date);
    if (!day || c.min < OPEN[market]) return { date: prevSession(market, c.date), phase: market === 'US' && day && c.min >= PRE_FROM ? 'premarket' : 'closed', min: c.min, today: c.date };
    return { date: c.date, phase: c.min < closeMin(market, c.date) ? 'open' : 'closed', min: c.min, today: c.date };
  }
  function sessionOf(data, market) {
    const s = data && data.dataSession;
    if (s && /^\d{4}-\d\d-\d\d$/.test(s.date || '')) return s.date;
    if (!data || data.session === 'premarket') return null;
    const m = String(data.asOf || '').match(/\d{4}-\d\d-\d\d/);
    if (!m || Number.isNaN(Date.parse(m[0] + 'T00:00:00Z'))) return null;
    return isSession(market, m[0]) ? m[0] : prevSession(market, m[0]);
  }
  function isCopy(pre, board) {
    const b = new Map(((board && board.stocks) || []).map(r => [r.ticker, r]));
    let seen = 0, same = 0;
    for (const r of (pre && pre.stocks) || []) {
      const o = b.get(r.ticker);
      if (!o || r.changePct == null || o.changePct == null) continue;
      seen++; if (r.price === o.price && r.changePct === o.changePct) same++;
    }
    return seen >= COPY_MIN && same >= seen * COPY_RATIO;
  }
  /* عيب في الملف نفسه، من غير مقارنة بالساعة */
  function preopenProblem(pre, board) {
    const s = pre && pre.dataSession;
    if (!s || s.phase !== 'premarket' || !sessionOf(pre, 'US')) return 'nosession';
    if (!s.priceTime) return 'noprice';
    if (isCopy(pre, board) && sessionOf(board, 'US') !== s.date) return 'copy';
    return null;
  }
  /* الصفحة: الملف ينفع يتعرض دلوقتي على إنه ما قبل افتتاح النهارده؟ null = أيوه */
  function preopenRefusal(pre, board, now) {
    if (!pre) return 'missing';
    return preopenProblem(pre, board) || (sessionOf(pre, 'US') !== clock('US', now).date ? 'olddate' : null);
  }
  /* اللوحة: من جلسة أقدم من المتوقع؟ graceMin بعد الفتح لحد ما أول فحص كامل يخلص */
  function boardStale(data, market, now, graceMin) {
    const c = current(market, now), d = sessionOf(data, market);
    const want = c.phase === 'open' && c.min < OPEN[market] + (graceMin || 0) ? prevSession(market, c.date) : c.date;
    return { stale: !d || d < want, date: d, want };
  }
  /* الجلسة اللي قايمة اتفحصت وقتها بتتكلم عنها. من بداية ما قبل الفتح بنبقى في اليوم الجديد، فقايمة امبارح تسقط */
  function scanSession(market, at) { const c = current(market, at); return c.phase === 'premarket' ? c.today : c.date; }
  /* قايمة محفوظة في المتصفح: تنفع تتعرض دلوقتي؟ من غير وقت فحص = لأ */
  function scanExpired(market, at, now) { return !(at > 0) || scanSession(market, at) !== scanSession(market, now); }
  /* صف واحد: النسبة null لو تاريخها مش نفس تاريخ السعر */
  function row(r, fileDate) {
    const priceDate = (r && r.priceDate) || fileDate || null, chgDate = (r && r.chgDate) || fileDate || null;
    const ok = !!priceDate && priceDate === chgDate;
    return { priceDate, chgDate, ok, chg: ok && r.changePct != null ? r.changePct : null };
  }
  return { HOLIDAYS, US_HALF, closeMin, clock, isSession, prevSession, current, sessionOf, isCopy, preopenProblem, preopenRefusal, boardStale, scanSession, scanExpired, row };
});
