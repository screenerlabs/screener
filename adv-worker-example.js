/* Example: answer BessHawk's Advanced prompts on the server from free official data (SEC EDGAR + Yahoo chart), no web search.
   Node 18+ or a Cloudflare Worker (global fetch). The page sends prompts that start with "[BH:advScan]" or "[BH:advStock TICKER]".
   SEC rules: send a User-Agent with a real contact, stay under 10 requests/second.
     const ans = await answerAdv(prompt, { ua: "BessHawk you@example.com", universe })   // universe: [{ t, cik }] = your $1-20, $1M+/day list
   «أداة فحص وتصفية فقط، وليست توصية بالشراء أو البيع» */
const A = typeof module === "object" ? require("./bh-adv.js") : globalThis.BHAdv;
const sleep = ms => new Promise(r => setTimeout(r, ms));
let lastCall = 0;
async function sec(url, ua, as = "json") {
  const wait = 120 - (Date.now() - lastCall); if (wait > 0) await sleep(wait); lastCall = Date.now();   // ~8 requests/second
  const r = await fetch(url, { headers: { "User-Agent": ua, "Accept-Encoding": "gzip, deflate" } });
  if (!r.ok) throw new Error("SEC " + r.status + " " + url);
  return as === "json" ? r.json() : r.text();
}
const iso = d => d.toISOString().slice(0, 10);
const daysAgo = k => { const d = new Date(); d.setUTCDate(d.getUTCDate() - k); return iso(d); };

/* daily bars from Yahoo's chart API, oldest first: [[date, o, h, l, c, v]] */
async function yahooBars(t, range = "6mo") {
  const r = await fetch(`https://query1.finance.yahoo.com/v8/finance/chart/${encodeURIComponent(t)}?range=${range}&interval=1d`, { headers: { "User-Agent": "Mozilla/5.0" } });
  const j = await r.json(), x = j?.chart?.result?.[0]; if (!x) return [];
  const q = x.indicators.quote[0], tz = x.meta.gmtoffset || 0;
  const out = x.timestamp.map((s, i) => [new Date((s + tz) * 1000).toISOString().slice(0, 10), q.open[i], q.high[i], q.low[i], q.close[i], q.volume[i]]).filter(b => b.slice(1).every(v => v != null));
  // drop today's unfinished bar while the US market is open (signals use completed sessions only)
  const now = new Date(), ny = new Date(now.toLocaleString("en-US", { timeZone: "America/New_York" }));
  if (out.length && out[out.length - 1][0] === iso(ny) && (ny.getHours() < 16)) out.pop();
  return out;
}

/* everything bh-adv.js needs for one stock */
async function advStock(t, cik, ua) {
  const cik10 = String(cik).padStart(10, "0");
  const sub = await sec(`https://data.sec.gov/submissions/CIK${cik10}.json`, ua);
  const p = A.parseSubmissions(sub, daysAgo(180));
  const insiderBuys = [];
  for (const f of p.form4.filter(f => f.filed >= daysAgo(30))) {
    try {
      const xml = await sec(`https://www.sec.gov/Archives/edgar/data/${Number(cik)}/${String(f.accession).replace(/-/g, "")}/${String(f.primaryDocument).split("/").pop()}`, ua, "text");
      const row = A.parseForm4(xml, f.filed); if (row) insiderBuys.push(row);
    } catch (e) {}
  }
  return { t, bars: await yahooBars(t), earnFilings: p.earnFilings, offerings: p.offerings, insiderBuys };
}

/* which stocks of the universe filed an 8-K (last 5 days) or a Form 4 (last 14 days): SEC daily form index */
async function advCandidates(universe, ua) {
  const byCik = new Map(universe.map(u => [Number(u.cik), u])), hit = new Map();
  for (let k = 0; k <= 20; k++) {
    const d = new Date(); d.setUTCDate(d.getUTCDate() - k); if ([0, 6].includes(d.getUTCDay())) continue;
    const ymd = iso(d).replace(/-/g, ""), qtr = Math.floor(d.getUTCMonth() / 3) + 1;
    let txt = ""; try { txt = await sec(`https://www.sec.gov/Archives/edgar/daily-index/${d.getUTCFullYear()}/QTR${qtr}/form.${ymd}.idx`, ua, "text"); } catch (e) { continue; }
    for (const line of txt.split("\n")) {
      const m = line.match(/^(8-K|4)\s+.*?\s(\d{3,10})\s+(\d{8})\s+edgar\//); if (!m) continue;
      const u = byCik.get(Number(m[2])); if (!u) continue;
      if (m[1] === "8-K" && k > 7) continue;
      hit.set(u.t, u);
    }
  }
  return [...hit.values()];
}

const cache = new Map();
async function answerAdv(prompt, { ua, universe }) {
  if (prompt.startsWith("[BH:advStock")) {
    const t = prompt.match(/^\[BH:advStock ([A-Z.\-]+)\]/)[1], u = universe.find(x => x.t === t);
    if (!u) return { bars: [], earnFilings: [], offerings: [], insiderBuys: [] };
    if (!cache.has(t)) cache.set(t, await advStock(t, u.cik, ua));
    return cache.get(t);
  }
  if (prompt.startsWith("[BH:advScan]")) {
    const earnings = [], insiders = [];
    for (const u of await advCandidates(universe, ua)) {
      const s = await advStock(u.t, u.cik, ua); cache.set(u.t, s);
      const g = A.diagnose(s); if (!g.sig) continue;
      const price = s.bars.length ? s.bars[s.bars.length - 1][4] : null;
      if (g.sig.type === "earn") earnings.push({ ticker: u.t, name: u.name || "", price, resultsDate: s.earnFilings[s.earnFilings.length - 1], move2d: g.sig.r2 * 100 });
      else insiders.push({ ticker: u.t, name: u.name || "", price, buys: s.insiderBuys.map(b => ({ owner: b.owner, title: b.officerOrDirector ? "officer/director" : "10% owner", filed: b.filed, value: b.value })) });
    }
    return { asOf: new Date().toISOString(), earnings, insiders, sources: [{ title: "SEC EDGAR", url: "https://www.sec.gov/" }] };
  }
  return null;   // not an Advanced prompt: handle it as before
}
if (typeof module === "object") module.exports = { answerAdv, advStock, advCandidates, yahooBars };
