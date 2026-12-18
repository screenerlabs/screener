/* ============================================================
   BH_ASK / BH_DB — طبقة البيانات لصفحة BessHawk
   بتشتغل على الملفات المنشورة من خط الأنابيب، مفيش أي مفتاح API في المتصفح.
   أي رقم مش منشور بيرجع null — مفيش اختراع أرقام.
   ============================================================ */
(function () {
  "use strict";

  var BASE = "data/api/";
  var WORKER = "https://broad-truth-c7d2.mohmed-elbess2018.workers.dev";

  function jget(url) {
    return fetch(url + (url.indexOf("?") < 0 ? "?v=" + Math.floor(Date.now() / 60000) : ""), { cache: "no-store" })
      .then(function (r) {
        if (!r.ok) {
          var e = new Error("HTTP " + r.status);
          e.code = r.status === 404 ? "no_data" : "http";
          e.status = r.status;
          throw e;
        }
        return r.json();
      });
  }

  function marketOf(p) {
    return /EGX|Egyptian Exchange|البورصة المصرية|المصرية/.test(p) ? "EGX" : "US";
  }
  function baseOf(mk) {
    return mk === "EGX" ? BASE + "egx/" : BASE;
  }
  function tickerOf(p) {
    var m = p.match(/(?:stock|سهم)\s+([A-Z][A-Z0-9.\-]{0,9})/);
    return m ? m[1] : null;
  }
  /* تيكر مش في الفحص المنشور: بنسأل الـ Worker، ولو مش متاح بنقول الحقيقة */
  function unavailable() {
    var e = new Error("البيانات مش متاحة دلوقتي / Data is not available right now");
    e.code = "unavailable";
    return e;
  }
  function fromWorker(path, q) {
    return fetch(WORKER + path + "?t=" + encodeURIComponent(q), { cache: "no-store" })
      .then(function (r) { return r.json().catch(function () { return { ok: false }; }); })
      .then(function (d) {
        if (!d || d.ok !== true) throw unavailable();
        return d;
      });
  }
  function notInScan(t) {
    var e = new Error(
      "السهم " + (t || "") + " مش في فحص النهارده المنشور. هيتحلل تلقائي في الفحص الجاي لو دخل القايمة. / " +
      (t || "") + " is not in today's published scan; it will be analysed automatically once it appears in one."
    );
    e.code = "not_in_scan";
    return e;
  }

  /* ---------- الأنواع ---------- */
  function isScan(p) { return /"asOf"/.test(p) && /"stocks"/.test(p); }
  function isFund(p) { return /"priceA"/.test(p); }
  function isTech(p) { return /"bars"/.test(p); }
  function isRegime(p) { return /"level"/.test(p) && /"ma50"/.test(p); }
  function isLogEval(p) { return /"results"/.test(p) && /"c1"/.test(p); }
  function isReport(p) { return /Write the whole report|اكتب التقرير|market report/i.test(p); }

  /* ---------- تقييم التوقعات القديمة من الشموع المنشورة ---------- */
  function evalItems(p) {
    var i = p.indexOf("Items:");
    if (i < 0) return [];
    var s = p.slice(i + 6);
    var a = s.indexOf("["), b = s.lastIndexOf("]");
    if (a < 0 || b < 0) return [];
    try { return JSON.parse(s.slice(a, b + 1)); } catch (e) { return []; }
  }
  function evalOne(item) {
    var mk = /EGX/.test(item.market || "") ? "EGX" : "US";
    var t = String(item.ticker || "").toUpperCase();
    if (!t) return Promise.resolve(null);
    return jget(baseOf(mk) + "tech/" + encodeURIComponent(t) + ".json").then(function (tech) {
      var bars = (tech.bars || []).slice().sort(function (a, b) { return a.d < b.d ? -1 : 1; });
      var after = bars.filter(function (b) { return b.d > item.from; });
      var close = function (n) { return after.length >= n ? after[n - 1].c : null; };
      var out = { id: item.id, c1: close(1), c5: close(5), c20: close(20), first: null };
      var tg = item.target == null ? null : Number(item.target);
      var st = item.stop == null ? null : Number(item.stop);
      var shortSide = String(item.side || "").toLowerCase().indexOf("short") >= 0;
      if (tg != null || st != null) {
        var hit = null;
        for (var k = 0; k < Math.min(20, after.length); k++) {
          var b = after[k];
          if (shortSide) {
            if (st != null && b.h >= st) { hit = "stop"; break; }
            if (tg != null && b.l <= tg) { hit = "target"; break; }
          } else {
            if (st != null && b.l <= st) { hit = "stop"; break; }
            if (tg != null && b.h >= tg) { hit = "target"; break; }
          }
        }
        out.first = hit || (after.length >= 20 ? "none" : null);
      }
      return out;
    }).catch(function () { return null; });
  }

  /* ---------- BH_ASK ---------- */
  window.BH_ASK = function (prompt) {
    var p = String(prompt || "");
    var mk = marketOf(p);

    if (isScan(p)) return jget(baseOf(mk) + "scan.json");

    if (isFund(p)) {
      var tf = tickerOf(p);
      if (!tf) return Promise.reject(notInScan(tf));
      return jget(baseOf(mk) + "fund/" + encodeURIComponent(tf) + ".json").then(function (d) {
        /* الأسماء اللي صفحته بتقراها، مبنية من ملفاتنا */
        d.fScore = (d.piotroski || {}).value != null ? d.piotroski.value : (d.fScore != null ? d.fScore : null);
        d.altmanZ = (d.altman || {}).value != null ? d.altman.value : (d.altmanZ != null ? d.altmanZ : null);
        d.insider = d.insider || d.insiders || null;
        return d;
      }).catch(function (e) {
        if (e && e.status === 404) {
          return fromWorker("/fund", tf).then(function (d) {
            d.fScore = null; d.altmanZ = null; d.insider = null;
            return d;
          });
        }
        throw e;
      });
    }

    if (isTech(p)) {
      var tt = tickerOf(p);
      if (!tt) return Promise.reject(notInScan(tt));
      return jget(baseOf(mk) + "tech/" + encodeURIComponent(tt) + ".json").catch(function (e) {
        if (e && e.status === 404) return fromWorker("/tech", tt);
        throw e;
      });
    }

    if (isRegime(p)) {
      return jget(BASE + "market_" + mk + ".json").then(function (m) {
        var ix = m.index || {};
        return {
          level: ix.close != null ? ix.close : null,
          ma50: ix.ma50 != null ? ix.ma50 : null,
          ma200: ix.ma200 != null ? ix.ma200 : null,
          chg20: m.chg20 != null ? m.chg20 : null,
          vix: (m.vix || {}).level != null ? m.vix.level : null,
          index: ix.name || (mk === "EGX" ? "EGX30" : "S&P 500"),
          note: ""
        };
      });
    }

    if (isLogEval(p)) {
      var items = evalItems(p);
      if (!items.length) return Promise.resolve({ results: [] });
      return Promise.all(items.map(evalOne)).then(function (rows) {
        return { results: rows.filter(Boolean) };
      });
    }

    if (isReport(p)) {
      return Promise.resolve({
        text: "التقرير النصي مش بيتولد جوه الصفحة: خط الأنابيب المنشور هو اللي بيكتب تقرير قبل الفتح وبعد الإغلاق ويبعته على تليجرام. " +
              "الأرقام اللي في الصفحة كلها من ملفات الفحص المنشورة، ومفيش رقم هنا متولد من غير مصدر.\n\n" +
              "The written report is produced by the published pipeline and sent to Telegram; it is not generated inside the page.",
        sources: []
      });
    }

    var err = new Error("طلب غير معروف لطبقة البيانات / unknown data request");
    err.code = "unknown_request";
    return Promise.reject(err);
  };

  /* ---------- BH_DB: نفس الواجهة، تخزين على الجهاز ---------- */
  var PREFIX = "bh.db.";
  function all(col) {
    try { return JSON.parse(localStorage.getItem(PREFIX + col) || "{}"); } catch (e) { return {}; }
  }
  function put(col, obj) {
    try { localStorage.setItem(PREFIX + col, JSON.stringify(obj)); return true; } catch (e) { return false; }
  }

  window.BH_DB = {
    doc: function (path) {
      var i = String(path).indexOf("/");
      var col = i < 0 ? String(path) : String(path).slice(0, i);
      var id = i < 0 ? "" : String(path).slice(i + 1);
      return {
        get: function () {
          return Promise.resolve().then(function () {
            var o = all(col);
            return { exists: Object.prototype.hasOwnProperty.call(o, id), data: function () { return o[id]; } };
          });
        },
        set: function (obj) {
          return Promise.resolve().then(function () {
            var o = all(col);
            o[id] = Object.assign({ id: id }, obj || {});
            return put(col, o);
          });
        },
        delete: function () {
          return Promise.resolve().then(function () {
            var o = all(col);
            delete o[id];
            return put(col, o);
          });
        }
      };
    },
    collection: function (name) {
      return {
        get: function () {
          return Promise.resolve().then(function () {
            var o = all(name);
            return {
              docs: Object.keys(o).map(function (k) {
                return { id: k, data: function () { return o[k]; } };
              })
            };
          });
        }
      };
    }
  };
})();
