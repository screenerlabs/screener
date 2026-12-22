/* نسخة احتياطية من بيانات الصفحة: تصدير/استيراد بملف JSON فيه رقم إصدار.
   الدوال هنا نقية (بتاخد مخزن شبه localStorage وبترجّع كائنات) عشان تتختبر من غير متصفح. */
(function (root) {
  'use strict';
  var VERSION = 1;
  var KEYS = ['us-screener.v1', 'us-screener.v1.capital', 'us-screener.v1.riskPct',
    'us-screener.v1.mkt', 'us-screener.v1.hideNA', 'bh.theme', 'bh.strat', 'bh.lang',
    'bh.hawk', 'bh.filt', 'bh.accSide', 'bh.pmvol', 'bh.tvLayout'];

  function build(store, cloud, now) {
    var local = {};
    for (var i = 0; i < KEYS.length; i++) {
      var v = store.getItem(KEYS[i]);
      if (v !== null && v !== undefined) local[KEYS[i]] = v;
    }
    return {
      app: 'besshawk', version: VERSION,
      exported_at: now || new Date().toISOString(),
      local: local,
      cloud: {
        trades: (cloud && cloud.trades) || [],
        watch: (cloud && cloud.watch) || [],
        log: (cloud && cloud.log) || []
      }
    };
  }

  function summarize(data) {
    if (!data || typeof data !== 'object') return { ok: false, why: 'الملف مش JSON صالح' };
    if (data.app !== 'besshawk') return { ok: false, why: 'الملف ده مش نسخة من بيانات BessHawk' };
    var v = Number(data.version);
    if (!(v >= 1 && v <= VERSION)) return { ok: false, why: 'إصدار الملف ' + data.version + ' مش مدعوم (المدعوم 1 إلى ' + VERSION + ')' };
    var c = data.cloud || {};
    return {
      ok: true, version: v, exported_at: data.exported_at || '',
      settings: Object.keys(data.local || {}).length,
      trades: (c.trades || []).length, watch: (c.watch || []).length, log: (c.log || []).length
    };
  }

  /* الدمج: بيضيف الناقص بس، وما بيمسحش أي حاجة موجودة عند المستخدم */
  function merge(current, data) {
    var out = { local: {}, trades: [], watch: [], log: [] };
    var cl = (current && current.cloud) || {};
    var dl = data.cloud || {};
    out.local = Object.assign({}, data.local || {});
    function add(cur, inc, idf) {
      var seen = {}, res = [];
      (cur || []).forEach(function (x) { var k = idf(x); if (k != null) seen[k] = 1; res.push(x); });
      (inc || []).forEach(function (x) { var k = idf(x); if (k == null || !seen[k]) { res.push(x); if (k != null) seen[k] = 1; } });
      return res;
    }
    var byId = function (x) { return x && (x.id || x.t); };
    out.trades = add(cl.trades, dl.trades, byId);
    out.watch = add(cl.watch, dl.watch, function (x) { return x && x.m && x.t ? x.m + ':' + x.t : null; });
    out.log = add(cl.log, dl.log, byId);
    out.added = {
      trades: out.trades.length - ((cl.trades || []).length),
      watch: out.watch.length - ((cl.watch || []).length),
      log: out.log.length - ((cl.log || []).length)
    };
    return out;
  }

  var api = { VERSION: VERSION, KEYS: KEYS, build: build, summarize: summarize, merge: merge };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.BHBackup = api;
})(typeof self !== 'undefined' ? self : this);
