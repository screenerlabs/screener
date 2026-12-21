/* BessHawk refresh trigger
   POST /refresh -> يطلب فحص كامل جديد على GitHub Actions (mode=full) ويرجّع هل اتبعت ولا فيه فحص شغال.
   GET  /status  -> حالة آخر طلب.
   السر الوحيد اللي محتاجه: GITHUB_PAT (fine-grained، مستودع screenerlabs/screener، صلاحية Actions: read/write).
   الحالة في KV: مفتاح واحد besshawk:refresh. مفيش أي سر في الصفحة. */
const REPO = "screenerlabs/screener";
const WF = "screener.yml";
const ALLOW = ["https://screenerlabs.github.io"];
const MIN_GAP_SEC = 240;      /* لو آخر طلب أقل من 4 دقايق، منبعتش تاني */
const INFLIGHT_SEC = 1500;    /* أقصى مدة معقولة لفحص شغال */
const IP_GAP_SEC = 600;       /* كل IP: طلب واحد كل 10 دقايق */
const IP_MAX_PER_DAY = 12;    /* وسقف يومي لكل IP */

const cors = origin => ({
  "Access-Control-Allow-Origin": ALLOW.includes(origin) ? origin : ALLOW[0],
  "Access-Control-Allow-Methods": "GET,POST,OPTIONS",
  "Access-Control-Allow-Headers": "Content-Type",
  "Access-Control-Max-Age": "86400",
  "Vary": "Origin",
});
const json = (o, status, origin) =>
  new Response(JSON.stringify(o), { status: status || 200, headers: Object.assign({ "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store" }, cors(origin)) });

async function state(env) {
  try { return JSON.parse((await env.BH_REFRESH.get("besshawk:refresh")) || "{}"); } catch (e) { return {}; }
}
async function save(env, s) { await env.BH_REFRESH.put("besshawk:refresh", JSON.stringify(s)); }

export default {
  async fetch(req, env) {
    const origin = req.headers.get("Origin") || "";
    if (req.method === "OPTIONS") return new Response(null, { status: 204, headers: cors(origin) });
    const url = new URL(req.url);
    if (url.pathname === "/status") {
      const s = await state(env);
      const now = Math.floor(Date.now() / 1000);
      return json({ ok: true, in_flight: !!s.at && now - s.at < INFLIGHT_SEC, last: s.at || null, last_run: s.run || null, last_result: s.result || null,
        limits: { global_min_gap_sec: MIN_GAP_SEC, per_ip_gap_sec: IP_GAP_SEC, per_ip_daily: IP_MAX_PER_DAY, origin_required: ALLOW } }, 200, origin);
    }
    if (url.pathname !== "/refresh") return json({ ok: false, error: "not found" }, 404, origin);
    if (req.method !== "POST") return json({ ok: false, error: "use POST" }, 405, origin);
    /* CORS مش مصادقة: بنرفض أي طلب مش جاي من أصل الصفحة، وكمان بنحدد لكل IP */
    if (!ALLOW.includes(origin)) return json({ ok: false, started: false, reason: "origin not allowed" }, 403, origin);
    if (!env.GITHUB_PAT) return json({ ok: false, started: false, reason: "no credential configured" }, 500, origin);

    const now = Math.floor(Date.now() / 1000);
    /* حد لكل IP في KV: مفتاح لكل IP فيه وقت آخر طلب وعدّاد اليوم */
    const ip = (req.headers.get("CF-Connecting-IP") || "unknown").slice(0, 45);
    const ipKey = "besshawk:ip:" + ip;
    let ips = {};
    try { ips = JSON.parse((await env.BH_REFRESH.get(ipKey)) || "{}"); } catch (e) { ips = {}; }
    const day = new Date(now * 1000).toISOString().slice(0, 10);
    const cnt = ips.day === day ? (ips.n || 0) : 0;
    if (ips.at && now - ips.at < IP_GAP_SEC) return json({ ok: true, started: false, reason: "this address asked " + (now - ips.at) + "s ago" }, 200, origin);
    if (cnt >= IP_MAX_PER_DAY) return json({ ok: true, started: false, reason: "this address reached its daily limit" }, 200, origin);
    const s = await state(env);
    if (s.at && now - s.at < INFLIGHT_SEC) {
      return json({ ok: true, started: false, reason: "a run is already in flight", since: s.at, run: s.run || null }, 200, origin);
    }
    if (s.at && now - s.at < MIN_GAP_SEC) {
      return json({ ok: true, started: false, reason: "the last request was " + (now - s.at) + "s ago", since: s.at }, 200, origin);
    }
    let r;
    try {
      r = await fetch("https://api.github.com/repos/" + REPO + "/actions/workflows/" + WF + "/dispatches", {
        method: "POST",
        headers: {
          "Authorization": "Bearer " + env.GITHUB_PAT,
          "Accept": "application/vnd.github+json",
          "X-GitHub-Api-Version": "2022-11-28",
          "User-Agent": "besshawk-refresh",
          "Content-Type": "application/json",
        },
        body: JSON.stringify({ ref: "main", inputs: { mode: "full" } }),
      });
    } catch (e) {
      return json({ ok: false, started: false, reason: "github unreachable: " + String(e).slice(0, 120) }, 502, origin);
    }
    if (r.status !== 204) {
      const t = (await r.text()).slice(0, 200);
      return json({ ok: false, started: false, reason: "github said " + r.status, detail: t }, 502, origin);
    }
    await save(env, { at: now, run: null, result: "dispatched" });
    try { await env.BH_REFRESH.put(ipKey, JSON.stringify({ at: now, n: cnt + 1, day }), { expirationTtl: 90000 }); } catch (e) {}
    return json({ ok: true, started: true, at: now, note: "the run starts in the background; the page keeps the published result until the new one lands" }, 200, origin);
  },
};
