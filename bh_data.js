/* ============================================================
   BH_ASK / BH_DB — طبقة البيانات لصفحة BessHawk
   بتشتغل على الملفات المنشورة من خط الأنابيب، مفيش أي مفتاح API في المتصفح.
   أي رقم مش منشور بيرجع null — مفيش اختراع أرقام.
   ============================================================ */
(function () {
  "use strict";

  var BASE = "data/api/";
  var WORKER = "https://besshawk-data.mohmed-elbess2018.workers.dev";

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

  /* السيرفر ساعات بيرفض طلب واحد (503) وبيقبل اللي بعده، فبنحاول مرتين كمان قبل ما نقول إن البيانات مش متاحة */
  function wget(path, left) {
    if (left == null) left = 2;
    return fetch(WORKER + path, { cache: "no-store" }).then(function (r) {
      if (r.status < 500 || !left) return r.json();
      return new Promise(function (ok) { setTimeout(ok, left === 2 ? 700 : 2000); }).then(function () { return wget(path, left - 1); });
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
      /* الشمعة المنشورة مصفوفة [تاريخ، فتح، أعلى، أقل، إقفال، حجم]. شمعة جلسة لسه شغالة ما بتتحسبش إقفال */
      var ses = tech.dataSession || {}, live = ses.phase === "open" ? ses.date : null;
      var bars = (tech.bars || []).map(function (b) { return Array.isArray(b) ? { d: String(b[0]).slice(0, 10), h: b[2], l: b[3], c: b[4] } : b; })
        .filter(function (b) { return b.c != null && b.d !== live; }).sort(function (a, b) { return a.d < b.d ? -1 : 1; });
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
  window.BH_WORKER = WORKER;

  window.BH_ASK = function (prompt) {
    var p = String(prompt || "");
    var mk = marketOf(p);

    /* ---------- Advanced mode: طلبات الـ Worker مباشرة ---------- */
    var mAdv = p.match(/^\[BH:advScan\]/i);
    if (mAdv) {
      return wget("/advScan?t=x");
    }
    var mw = p.match(/^Watchlist:\s*([A-Za-z.,\- ]+)$/m);
    var wq = mw ? "&w=" + encodeURIComponent(mw[1].split(",").map(function (x) { return x.trim().toUpperCase(); }).filter(Boolean).join(",")) : "";
    var mMom = p.match(/^\[BH:momScan\]/i);
    if (mMom) {
      var mom = function (from) { return wget("/momScan?t=x" + wq + (from ? "&from=" + from : "")); };
      /* السيرفر بيرجّع 8 أسهم في المرة: لو المطابق أكتر بنجيب الباقي (لحد 24)، عشان سهم مطابق ما يتشالش من القايمة */
      return mom(0).then(function (a) {
        var more = [], step = a && a.capped;
        if (a && a.stocks && a.from === 0) for (var i = step; i < Math.min(a.universe, step * 3); i += step) more.push(mom(i).catch(function () { return null; }));
        return Promise.all(more).then(function (rs) {
          rs.forEach(function (b) { ((b && b.stocks) || []).forEach(function (s) { if (!a.stocks.some(function (x) { return x.ticker === s.ticker; })) a.stocks.push(s); }); });
          return a;
        });
      });
    }
    var mOne = p.match(/^\[BH:stock\s+([A-Za-z0-9.\-]{1,12})\]/i);
    if (mOne) return wget("/stock?t=" + encodeURIComponent(mOne[1].toUpperCase()));
    /* قراية Claude للأخبار وقت الطلب: الـWorker بيشغّل مهمة Claude ويرجّع رقمها، والصفحة بتسأل بـreadGet لحد ما الرد يوصل */
    var mRead = p.match(/^\[BH:read\s+([A-Za-z0-9.\-]{1,12})\s+(US|EGX)(\s+fresh)?\]/i);
    if (mRead) {
      var pass = ""; try { pass = localStorage.getItem("bh.readpass") || ""; } catch (e) {}
      return fetch(WORKER + "/read?t=" + encodeURIComponent(mRead[1].toUpperCase()) + "&m=" + mRead[2].toUpperCase() + (mRead[3] ? "&fresh=1" : ""), { cache: "no-store", headers: pass ? { "x-bh-key": encodeURIComponent(pass) } : {} }).then(function (r) { return r.json(); });
    }
    var mGet = p.match(/^\[BH:readGet\s+([A-Za-z0-9.\-]{1,12})\s+(US|EGX)\s+([a-z0-9]+)\]/);
    if (mGet) return fetch(WORKER + "/readGet?t=" + encodeURIComponent(mGet[1].toUpperCase()) + "&m=" + mGet[2] + "&id=" + mGet[3], { cache: "no-store" }).then(function (r) { return r.json(); });
    var mPre = p.match(/^\[BH:preScan\]/i);
    if (mPre) return wget("/preScan?t=x" + wq);
    var mFade = p.match(/^\[BH:fadeScan\]/i);
    if (mFade) return wget("/fadeScan?t=x");
    var mSh = p.match(/^\[BH:shortScan\]/i);
    if (mSh) return wget("/shortScan?t=x");
    var mAdvT = p.match(/^\[BH:advStock\s+([A-Za-z0-9.\-]{1,12})\]/i);
    if (mAdvT) {
      var at = mAdvT[1].toUpperCase();
      return wget("/advStock?t=" + encodeURIComponent(at));
    }

    if (isScan(p)) return jget(baseOf(mk) + "scan.json?v=" + Date.now());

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
          chg: ix.chg != null ? ix.chg : null,
          chg5: m.chg5 != null ? m.chg5 : (m.index && m.index.chg1w != null ? m.index.chg1w : null),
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

  /* ---------- BH_DB: كلاود محمي بكلمة سر، والجهاز كاحتياطي ---------- */
  var PREFIX = "bh.db.";
  var KEY_NAME = "bh.dbkey";
  window.BH_DB_STORE = "device";

  function localAll(col) {
    try { return JSON.parse(localStorage.getItem(PREFIX + col) || "{}"); } catch (e) { return {}; }
  }
  function localPut(col, obj) {
    try { localStorage.setItem(PREFIX + col, JSON.stringify(obj)); return true; } catch (e) { return false; }
  }
  function dbKey() {
    try { return localStorage.getItem(KEY_NAME) || ""; } catch (e) { return ""; }
  }
  function askKey() {
    var k = window.prompt(L("رمز حفظ بياناتك (من الخزنة). سيبه فاضي عشان تخزّن على الجهاز بس.",
      "Your data passcode (from your vault). Leave it empty to keep everything on this device only."));
    if (k && k.trim()) { try { localStorage.setItem(KEY_NAME, k.trim()); } catch (e) {} return k.trim(); }
    return "";
  }
  function remote(path, opt) {
    var k = dbKey();
    if (!k) return Promise.reject({ code: "no_key" });
    var o = Object.assign({ headers: { "x-bh-key": k } }, opt || {});
    return fetch(WORKER + path, o).then(function (r) {
      if (r.status === 401) { try { localStorage.removeItem(KEY_NAME); } catch (e) {} throw { code: "bad_key" }; }
      if (!r.ok) throw { code: "http" };
      return r.json();
    });
  }

  window.BH_DB = {
    doc: function (path) {
      var i = String(path).indexOf("/");
      var col = i < 0 ? String(path) : String(path).slice(0, i);
      var id = i < 0 ? "" : String(path).slice(i + 1);
      return {
        get: function () {
          return remote("/db?c=" + encodeURIComponent(col) + "&id=" + encodeURIComponent(id))
            .then(function (d) { window.BH_DB_STORE = "cloud"; return { exists: !!d.exists, data: function () { return d.data; } }; })
            .catch(function () {
              window.BH_DB_STORE = "device";
              var o = localAll(col);
              return { exists: Object.prototype.hasOwnProperty.call(o, id), data: function () { return o[id]; } };
            });
        },
        set: function (obj) {
          var row = Object.assign({ id: id }, obj || {});
          return remote("/db?c=" + encodeURIComponent(col) + "&id=" + encodeURIComponent(id), {
            method: "PUT", headers: { "x-bh-key": dbKey(), "content-type": "application/json" }, body: JSON.stringify(row)
          }).then(function () { window.BH_DB_STORE = "cloud"; return true; })
            .catch(function () {
              window.BH_DB_STORE = "device";
              var o = localAll(col); o[id] = row; return localPut(col, o);
            });
        },
        delete: function () {
          // نمسح من المخزنين: السحابة لو متاحة، والجهاز دايماً — عشان مفيش صف يرجع بعد إعادة التحميل
          var localDel = function () {
            var o = localAll(col); if (Object.prototype.hasOwnProperty.call(o, id)) { delete o[id]; localPut(col, o); }
            return true;
          };
          return remote("/db?c=" + encodeURIComponent(col) + "&id=" + encodeURIComponent(id), { method: "DELETE" })
            .then(function () { window.BH_DB_STORE = "cloud"; localDel(); return true; })
            .catch(function () { window.BH_DB_STORE = "device"; return localDel(); });
        }
      };
    },
    collection: function (name) {
      return {
        get: function () {
          return remote("/db?c=" + encodeURIComponent(name))
            .then(function (d) {
              window.BH_DB_STORE = "cloud";
              return { docs: (d.docs || []).map(function (r) { return { id: r.id, data: function () { return r.data; } }; }) };
            })
            .catch(function () {
              window.BH_DB_STORE = "device";
              var o = localAll(name);
              return { docs: Object.keys(o).map(function (k) { return { id: k, data: function () { return o[k]; } }; }) };
            });
        }
      };
    },
    askKey: askKey,
    hasKey: function () { return !!dbKey(); },
    store: function () { return window.BH_DB_STORE; }
  };
})();
