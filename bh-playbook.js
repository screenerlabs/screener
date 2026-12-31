/* BessHawk day playbook: Gainers only, opening-range breakout (20 Dec 2026).
   LONG day trade on the 5-minute frame with a 500$ position. Technical only, no financials.
   The Losers (bounce) mode was removed: it lost money in every version of the backtest.

   GAINERS: stocks up 10%+ BEFORE the open (pre-market gap), 1-20$, with same-day news.
     1. pick: pre-market gap >= 10%, price 1-20$, liquid (20-day average >= 1M$ a day), and a headline. No news -> out.
        Offering or bankruptcy news -> out. Ranked by the news impact, then the gap.
     2. opening range: the high and low of the first 15 minutes (the 3 bars 09:30, 09:35, 09:40).
     3. entry: a BUY STOP at the 15-minute high. It fills at market when a later bar trades above it,
        up to the 11:00 bar. No break by then -> no trade.
     4. stop: the 15-minute low. Stop farther than 15% under the entry -> no trade.
     5. target: entry + 2 x risk (1:2). A trade not closed by the end of the day is sold at the close.
        The page keeps this entry and stop, and takes the target and the shares from BHMA.gainPlan (26 Dec 2026):
        a $50 to $100 gain, the same rule as Most Active.
   Size: floor(500$ / entry) shares, cut so the loss at the stop is at most 25$ before costs (BHDay.plan does this).

   Backtest (Yahoo 5m, 12 Oct to 18 Dec 2026, US stocks, SEC filing on the day or the day before as the news proxy,
   0.2% slippage on the buy and 0.1% on the sell): 65 trades, 51% winners, +6.37$ net a trade, t = 1.98.
   December alone (10 trades): -2.88$ a trade. A small sample: run it as PAPER trades first.
   «أداة فحص وتصفية فقط، وليست توصية بالشراء أو البيع»

   Use: Node: const P = require("./bh-playbook.js") (needs bh-day.js next to it) | page: load bh-day.js, then bh-playbook.js, use window.BHPlay */
(function (root, factory) {
  const D = typeof module === "object" && module.exports ? require("./bh-day.js") : root.BHDay;
  const P = factory(D);
  if (typeof module === "object" && module.exports) module.exports = P;
  else root.BHPlay = P;
})(typeof globalThis !== "undefined" ? globalThis : this, function (D) {
  "use strict";
  const num = D.num || (v => { const x = typeof v === "string" ? parseFloat(v.replace(/[,$%]/g, "")) : v; return typeof x === "number" && isFinite(x) ? x : null; });
  const r2 = v => Math.round(v * 100) / 100, rp = v => (v >= 1 ? r2(v) : Math.round(v * 10000) / 10000);

  const RULES = {
    size: 500, maxLoss: 25,
    gainers: { minGap: 0.10, minPrice: 1, maxPrice: 20, minDollarVol: 1e6, needNews: true,
      orBars: 3,          // opening range = first 15 minutes (3 x 5m)
      lastSlot: 18,       // the break must come by the 11:00 bar (slot 18), as in the backtest
      minRR: 2, maxStopPct: 0.15,
      skipBuyoutTarget: false },   // true = a stock with a takeover offer on it is left out of Gainers (needs the owner's OK)
    losers: { maxChg: -0.10, minPrice: 1, maxPrice: 20, minDollarVol: 1e6 },
    minRR: 2, frames: ["5m", "30m", "1h", "D"],
    support: { minKinds: 2, tolPct: 0.006, maxBelow: 0.15, stopBuf: 0.005, maxStopPct: 0.08, minStopPct: 0.003 }
  };

  /* ---------- news: type and impact ---------- */
  const TYPES = [
    // type, regex, impact, kills Gainers
    ["bankruptcy", /\b(chapter 11|chapter 7|bankrupt(cy)?|insolven(t|cy)|going concern|delist(ing|ed)?|deficiency notice|receivership)\b/i, "high", true],
    ["offering", /\b(offering|private placement|registered direct|shelf registration|at[- ]the[- ]market|atm program|warrants? (exercise|inducement))\b/i, "high", true],
    ["legal", /\b(fraud|investigation|probe|subpoena|lawsuit|class action|sued|sues|short (seller )?report|restate(s|d|ment)?|sec charges)\b/i, "high", false],
    ["merger", /\b(to be acquired|acquired by|acquire[sd]?|acquisition|merger|merge|buyout|takeover|tender offer|go(ing)? private)\b/i, "high", false],
    ["fda", /\b(fda|phase (1|2|3|i{1,3})|clinical|trial|topline|data readout|approval|clearance|breakthrough designation|orphan drug|pdufa)\b/i, "high", false],
    ["earnings", /\b(earnings|results|eps|revenue|quarter(ly)?|q[1-4]|fiscal (year|q))\b/i, "high", false],
    ["guidance", /\b(guidance|outlook|forecast|preliminary)\b/i, "medium", false],
    ["contract", /\b(contract|awarded|award|partnership|collaboration|agreement|purchase order|deal|license)\b/i, "medium", false],
    ["analyst", /\b(upgrade[sd]?|downgrade[sd]?|price target|initiates?|coverage|reiterate[sd]?)\b/i, "low", false],
    ["product", /\b(launch(es|ed)?|unveil(s|ed)?|announces? new|release[sd]?|patent)\b/i, "low", false]
  ];
  const IMPACT = { high: 3, medium: 2, low: 1, none: 0 };
  /* stock: {news:[{title,time,url,publisher,tone?}], filings:[{form,filed,items}]}. Uses BHDay.catalyst for tone, offering and bankruptcy. */
  function newsRead(stock, asOf) {
    const c = D.catalyst(stock || {}, asOf);
    const found = [];
    for (const h of c.heads || []) {
      const t = TYPES.find(x => x[1].test(h.title));
      found.push({ type: t ? t[0] : "other", impact: t ? t[2] : "low", tone: h.tone, title: h.title, time: h.time, url: h.url, publisher: h.publisher });
    }
    if (c.offering && !found.some(f => f.type === "offering")) found.unshift({ type: "offering", impact: "high", tone: "neg", title: "SEC filing: offering" + (c.offeringAt ? " (" + c.offeringAt + ")" : ""), time: null });
    if (c.bankrupt && !found.some(f => f.type === "bankruptcy")) found.unshift({ type: "bankruptcy", impact: "high", tone: "neg", title: "SEC filing: bankruptcy", time: null });
    const main = found.slice().sort((a, b) => IMPACT[b.impact] - IMPACT[a.impact])[0] || null;
    const types = [...new Set(found.map(f => f.type))];
    const killG = types.filter(t => (TYPES.find(x => x[0] === t) || [])[3]);
    const killL = types.filter(t => (TYPES.find(x => x[0] === t) || [])[4]);
    return { hasNews: found.length > 0, tone: c.tone, main, types, items: found.slice(0, 3), impact: main ? main.impact : "none",
      killGainers: killG, killLosers: killL, impactNote: "estimate by news type, not measured" };
  }

  /* ---------- plain-language news explainer (display only) ----------
     explain(news, {name, ticker, price, prevClose, target}) -> {kind, what, move, watch, facts, offer} or null when there is no headline.
     Every text is [ar, en]. Fixed texts by news type, read from the headline alone: no scoring, no forecast, no advice.
     It never changes the pick, the plan or the rank. */
  const EXPLAIN = {
    buyoutTarget: { what: ["فيه جهة عايزة تشتري الشركة دي.", "Another party wants to buy this company."],
      move: ["السهم غالباً بيقفز مرة واحدة قرب سعر العرض، وبعدها حركته بتضعف لأن سعر العرض بيبقى زي سقف.", "The stock usually jumps once towards the offer price, then goes quiet because the offer acts like a ceiling."],
      watch: ["لو العرض اترفض أو اتلغى، السهم ممكن يرجع قرب سعره القديم. ولو ظهر عرض أعلى، ممكن يطلع تاني.", "If the offer is rejected or dropped, the stock can fall back towards its old price. A higher offer can lift it again."] },
    buyoutBuyer: { what: ["الشركة دي هي اللي بتشتري شركة تانية.", "This company is the one buying another company."],
      move: ["كتير السهم بينزل، لأن الشركة بتدفع فلوس أو بتستلف أو بتصدر أسهم. وممكن يطلع لو السوق شايف الصفقة مفيدة.", "The stock often dips, because the company spends cash, borrows or issues shares. It can rise if the market likes the deal."],
      watch: ["حجم الصفقة بالنسبة لحجم الشركة، وهتتدفع كاش ولا أسهم.", "The size of the deal against the company's own size, and whether it is paid in cash or shares."] },
    buyoutBroken: { what: ["صفقة أو عرض استحواذ اترفض أو اتلغى.", "A takeover deal or offer was rejected or called off."],
      move: ["الشركة اللي كانت هتتشرى غالباً بتنزل ناحية سعرها قبل العرض.", "The company that was to be bought usually falls towards its price before the offer."],
      watch: ["ممكن يظهر عرض معدّل أو مشتري تاني.", "A revised offer or another buyer can still appear."] },
    buyoutUnclear: { what: ["خبر استحواذ أو اندماج، والعنوان مش موضّح الشركة دي بتشتري ولا بتتشرى ولا بتبيع جزء منها.", "A takeover or merger headline that doesn't make clear whether this company is buying, being bought or selling a part."],
      move: ["الفرق كبير: اللي بتتشرى غالباً بتقفز وبعدها تهدى، واللي بتشتري كتير بتنزل.", "It matters: the one being bought usually jumps then goes quiet, the buyer often dips."],
      watch: ["افتح الخبر واعرف دور الشركة، وسعر العرض لو موجود.", "Open the story and check the company's role, and the offer price if there is one."] },
    offering: { what: ["الشركة بتبيع أسهم جديدة عشان تجيب فلوس، أو قدمت ورق يسمح لها بكده.", "The company is selling new shares to raise cash, or filed papers that allow it."],
      move: ["غالباً ضغط على السعر، لأن عدد الأسهم بيزيد ونصيب كل سهم بيقل.", "Usually pressure on the price: more shares means a smaller slice for each one."],
      watch: ["سعر الطرح: السهم كتير بيتشد ناحيته.", "The offering price: the stock is often pulled towards it."] },
    bankruptcy: { what: ["خطر إفلاس أو شطب من البورصة.", "A risk of bankruptcy or delisting."],
      move: ["حركة عنيفة في الاتجاهين، والاتجاه العام غالباً لتحت.", "Violent moves both ways, with the general direction usually down."],
      watch: ["في الإفلاس، أصحاب الأسهم آخر ناس بتاخد فلوس، وممكن ماياخدوش حاجة.", "In a bankruptcy, shareholders are paid last and may get nothing."] },
    legal: { what: ["خبر قضية أو تحقيق يخص الشركة.", "A lawsuit or an investigation about the company."],
      move: ["التحقيق الرسمي بيضغط على السعر. إعلانات مكاتب المحاماة كتيرة وتأثيرها غالباً ضعيف.", "An official investigation weighs on the price. Law-firm notices are common and usually matter little."],
      watch: ["مين اللي بيحقق: جهة حكومية ولا مكتب محاماة بيدوّر على عملاء.", "Who is behind it: a government body, or a law firm looking for clients."] },
    fda: { what: ["خبر عن دواء أو جهاز طبي: قرار من FDA أو نتيجة تجربة.", "News about a drug or medical device: an FDA decision or a trial result."],
      move: ["من أقوى الأخبار حركةً، والاتجاه حسب النتيجة نفسها.", "Among the strongest movers; the direction depends on the result itself."],
      watch: ["المرحلة: موافقة نهائية غير تجربة أولية. وشركات الأدوية الصغيرة كتير بتطرح أسهم بعد القفزة.", "The stage: a final approval is not an early trial. Small drug companies often sell shares after a jump."] },
    earnings: { what: ["الشركة أعلنت نتايج أعمالها، أو قربت تعلنها.", "The company reported its results, or is about to."],
      move: ["السعر بيتحرك على الفرق بين النتيجة واللي كان متوقع، مش على الربح نفسه.", "The price moves on the gap between the result and what was expected, not on the profit itself."],
      watch: ["توقعات الشركة للفترة الجاية ممكن تقلب الاتجاه حتى لو النتيجة حلوة.", "The company's outlook can flip the direction even when the result is good."] },
    guidance: { what: ["الشركة قالت توقعاتها للفترة الجاية أو عدّلتها.", "The company gave or changed its outlook."],
      move: ["رفع التوقعات بيدعم السعر، وخفضها بيضغط عليه.", "A raised outlook supports the price, a cut weighs on it."],
      watch: ["التوقعات الجديدة أعلى ولا أقل من اللي السوق كان مستنيه.", "Whether the new outlook is above or below what the market expected."] },
    contract: { what: ["الشركة أعلنت عقد أو شراكة أو اتفاق.", "The company announced a contract, partnership or agreement."],
      move: ["ممكن يدعم السعر لو المبلغ كبير بالنسبة لإيراداتها. من غير أرقام، الحركة كتير بتهدى بسرعة.", "It can support the price if the amount is large against its revenue. With no numbers, the move often fades fast."],
      watch: ["قيمة العقد ومدته واسم العميل مكتوبين ولا لأ.", "Whether the value, the length and the customer's name are stated."] },
    analyst: { what: ["محلل غيّر رأيه في السهم أو السعر اللي متوقعه.", "An analyst changed a rating or a price target."],
      move: ["تأثيره غالباً محدود وقصير، ولوحده نادراً ما يفسر قفزة كبيرة.", "Usually a limited, short effect; it rarely explains a big jump by itself."],
      watch: ["لو السهم طالع جامد، دوّر على سبب تاني.", "If the stock is up a lot, look for another reason."] },
    product: { what: ["الشركة أعلنت منتج جديد أو براءة اختراع أو إصدار.", "The company announced a new product, patent or release."],
      move: ["التأثير غالباً محدود لحد ما يبان في المبيعات.", "Usually a limited effect until it shows in sales."],
      watch: ["الخبر فيه أرقام أو عملاء حقيقيين، ولا كلام دعاية.", "Whether it has numbers or real customers, or is just promotion."] },
    insiderSale: { what: ["حد من إدارة الشركة أو كبار ملاكها باع أسهم من اللي معاه.", "An executive or a large holder of the company sold some of their own shares."],
      move: ["كتير بيضغط على السعر كام يوم لأن السوق بيقراه قلة ثقة. بس الشركة نفسها ما باعتش أسهم، وعدد الأسهم ما زادش.", "It often weighs on the price for a few days because the market reads it as less confidence. The company itself sold nothing and the share count did not grow."],
      watch: ["باع قد إيه من اللي معاه، والبيع كان بخطة متحددة قبلها (10b5-1) ولا قرار جديد.", "How much of their holding was sold, and whether it was a plan set earlier (10b5-1) or a new decision."] },
    insiderBuy: { what: ["حد من إدارة الشركة أو كبار ملاكها اشترى أسهم بفلوسه.", "An executive or a large holder of the company bought shares with their own money."],
      move: ["ممكن يدعم السعر لأن السوق بيقراه ثقة في الشركة.", "It can support the price because the market reads it as confidence."],
      watch: ["المبلغ كبير بالنسبة له ولا رمزي، وفيه أكتر من واحد اشترى ولا لأ.", "Whether the amount is meaningful or symbolic, and whether more than one person bought."] },
    debt: { what: ["الشركة بتستلف فلوس بسندات، مش بتبيع أسهم جديدة.", "The company is borrowing money with notes or bonds, not selling new shares."],
      move: ["مفيش زيادة في عدد الأسهم، بس الديون والفوايد بتزيد. التأثير حسب حجم الدين والفلوس رايحة فين.", "The share count does not grow, but debt and interest do. The effect depends on the size of the debt and what the money is for."],
      watch: ["سعر الفايدة وميعاد السداد، وحجم الدين بالنسبة لقيمة الشركة.", "The interest rate, the due date, and the size of the debt against the company's value."] },
    notNamed: { what: ["اسم الشركة دي مش مكتوب في العنوان. ممكن الخبر يكون عن شركة تانية أو عن القطاع كله.", "This company isn't named in the headline. The story may be about another company or the whole sector."],
      move: ["العنوان ده لوحده مش بيفسر حركة السهم.", "This headline alone doesn't explain the stock's move."],
      watch: ["دوّر على خبر أو إفصاح من الشركة نفسها.", "Look for news or a filing from the company itself."] },
    other: { what: ["العنوان مش داخل تحت نوع معروف عندنا.", "The headline doesn't match a type we know."],
      move: ["مانقدرش نقول تأثيره من العنوان لوحده.", "Its effect can't be told from the headline alone."],
      watch: ["افتح الخبر واقراه، واتأكد إنه عن الشركة دي فعلاً.", "Open the story, read it, and check it is really about this company."] }
  };
  const DEAL = "(?:offers?|merger|deal|bid|proposals?|buyout|acquisition|takeover)";
  const RX = {
    broken: new RegExp("\\b(?:terminat\\w*|reject\\w*|withdr[ae]w\\w*|call(?:s|ed)? off|abandon\\w*)\\s+(?:[\\w.$'’-]+\\s+){0,4}?" + DEAL + "\\b|\\b" + DEAL + "\\s+(?:is |was |has been )?(?:terminated|rejected|withdrawn|called off|collapses|falls through)", "i"),
    part: /\b((?<!per[\s-])unit|division|business|subsidiary|assets?|stake|portfolio|property|properties|facility|rights)\b/i,
    // the company before these words is the one being bought, the one after them is the buyer
    passive: /\b(to be (?:acquired|bought|taken private)|(?:is |being |been )?(?:acquired|bought|taken private) by|receiv(?:es|ed) (?=.*\b(?:offer|proposal|bid)\b)|gets? (?=.*\b(?:offer|proposal|bid)\b))/i,
    // the company before these words is the buyer, the one after them is being bought
    active: /\b(to (?:acquire|buy)|acquires?|acquired|buys?|offers to (?:acquire|buy)|(?:makes?|made|submits?|submitted|launch(?:es|ed)?) (?:[\w.$'’-]+ ){0,6}?(?:offer|proposal|bid)|(?:completes?|completed|announces?|closes?) (?:the )?acquisition of|tender offer for)/i
  };
  const GENERIC = /^(the|inc|corp|corporation|company|co|ltd|limited|plc|lp|llc|sa|nv|ag|group|holdings?|new|first|american|united|global|international|national|general|class|common|stock)$/i;
  const esc = t => t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  /* display only: these never change TYPES, so the Gainers pick and rank stay as they are.
     debt = a notes or bonds sale with nothing about shares or converting into them */
  const isDebt = t => /\b(notes|bonds|debentures)\b/i.test(t) && !/\b(convertible|exchangeable|shares?|stock|equity|warrants?|units)\b/i.test(t);
  const WHO = "(?:insiders?|ceo|cfo|coo|cto|chairman|chairwoman|chair|president|directors?|founder|co-founder|executives?|officers?)";
  const INSIDER = {
    insiderSale: new RegExp("\\b" + WHO + "(?:['’]s)?\\b[^;:]{0,40}?\\b(?:sells?|sold|selling|dump(?:s|ed)|unload(?:s|ed)|(?:stock|shares?) sales?|sales? of (?:[\\w$.,]+ ){0,3}?(?:stock|shares))\\b", "i"),
    insiderBuy: new RegExp("\\b" + WHO + "\\b[^;:]{0,20}?\\b(?:buys?|bought|purchase[sd]?)\\b[^;:]{0,40}?\\b(?:shares|stock)\\b", "i") };
  const insiderKind = t => Object.keys(INSIDER).find(k => INSIDER[k].test(t)) || null;
  /* where this company is named in a headline: its ticker, or the first distinctive word of its name */
  function nameHits(title, o) {
    const w = String(o.name || "").split(/[^\p{L}\p{N}&]+/u).filter(x => x.length > 2 && !GENERIC.test(x))[0];
    const out = [];
    if (w) for (const m of title.matchAll(new RegExp("(?<![\\p{L}\\p{N}])" + esc(w) + "(?![\\p{L}\\p{N}])", "giu"))) out.push(m.index);
    if (o.ticker) for (const m of title.matchAll(new RegExp("(?<![A-Za-z0-9])" + esc(String(o.ticker)) + "(?![A-Za-z0-9])", "g"))) out.push(m.index);
    return out;
  }
  /* buyoutTarget | buyoutBuyer | buyoutBroken | buyoutUnclear, from one merger headline */
  function dealRole(full, o) {
    if (RX.broken.test(full)) return "buyoutBroken";
    // a headline can hold two stories split by ";": read the one that holds the deal
    const title = full.split(";").find(c => RX.passive.test(c) || RX.active.test(c)) || full;
    if (RX.part.test(title)) return "buyoutUnclear";
    const p = RX.passive.exec(title), a = p ? null : RX.active.exec(title), m = p || a;
    if (!m) return "buyoutUnclear";
    const hits = nameHits(title, o), before = hits.some(i => i < m.index), after = hits.some(i => i > m.index);
    if (before === after) return "buyoutUnclear";                       // not named, or named on both sides: don't guess
    return before === !!p ? "buyoutTarget" : "buyoutBuyer";
  }
  function offerPrice(title, price) {
    const m = /\$\s?(\d+(?:\.\d+)?)[\s-]*(?:in cash[\s-]*)?(?:per|a|\/)[\s-]*(?:common[\s-]*|ordinary[\s-]*)?(?:share|unit|ads)\b/i.exec(title);
    const v = m ? parseFloat(m[1]) : null;
    return v > 0 && (!(price > 0) || (v > price * 0.3 && v < price * 4)) ? v : null;
  }
  function explain(news, opt) {
    const o = opt || {}, m = news && news.main; if (!m) return null;
    let kind = m.type, offer = null;
    const price = num(o.price), pc = num(o.prevClose), target = num(o.target), facts = [];
    if (kind === "other") kind = insiderKind(String(m.title || "")) || kind;
    if (kind === "offering" && isDebt(String(m.title || ""))) kind = "debt";
    if (kind === "merger") {
      const heads = [m].concat(news.items || []).filter((h, i, a) => h && h.type === "merger" && a.findIndex(x => x.title === h.title) === i);
      const roles = heads.map(h => dealRole(String(h.title || ""), o));
      kind = roles.includes("buyoutBroken") ? "buyoutBroken" : roles.find(r => r !== "buyoutUnclear") || "buyoutUnclear";
      if (roles.includes("buyoutTarget") && roles.includes("buyoutBuyer")) kind = "buyoutUnclear";
      if (kind === "buyoutTarget") for (const h of heads) { offer = offerPrice(String(h.title || ""), price); if (offer) break; }
    }
    if (offer) {
      const f = v => v.toFixed(2), pct = v => (Math.abs(v) * 100).toFixed(1) + "%";
      facts.push([`سعر العرض في العنوان: $${f(offer)}.`, `Offer price in the headline: $${f(offer)}.`]);
      if (price > 0) { const d = offer / price - 1;
        facts.push(Math.abs(d) < 0.0005 ? ["السعر دلوقتي عند سعر العرض.", "The price is at the offer now."]
          : d > 0 ? [`من السعر دلوقتي لسعر العرض: ${pct(d)}.`, `From the price now up to the offer: ${pct(d)}.`]
          : [`السعر دلوقتي أعلى من العرض بـ ${pct(price / offer - 1)}.`, `The price is ${pct(price / offer - 1)} above the offer now.`]); }
      if (price > 0 && pc > 0 && pc < price) facts.push([`لو رجع لإقفال امبارح ($${f(pc)}): نزول ${pct(pc / price - 1)}.`, `Back to yesterday's close ($${f(pc)}) would be a ${pct(pc / price - 1)} drop.`]);
      if (target > offer) facts.push([`هدف الخطة ($${f(target)}) أعلى من سعر العرض.`, `The plan's target ($${f(target)}) is above the offer price.`]);
    }
    // the company isn't named in the headline: say so, and don't explain another company's news as this one's
    const named = kind.startsWith("buyout") || /^SEC filing:/.test(String(m.title || "")) || !(o.name || o.ticker) || nameHits(String(m.title || ""), o).length > 0;
    if (!named && kind === "other") kind = "notNamed";
    else if (!named) facts.push(["اسم الشركة مش مكتوب في العنوان، فممكن الخبر يكون عن شركة تانية.", "The company isn't named in the headline, so the story may be about another company."]);
    const t = EXPLAIN[kind] || EXPLAIN.other;
    return { kind: EXPLAIN[kind] ? kind : "other", what: t.what, move: t.move, watch: t.watch, facts, offer };
  }

  /* ---------- opening range breakout on today's 5m bars ----------
     tb: today's regular-session bars [{t,o,h,l,c,v}], oldest first.
     returns {status, orHigh, orLow, order, plan, trigger}
       status: "buildingRange" (the first 15 minutes are not over) | "waitBreak" (buy stop placed) | "triggered" | "noBreak" (past 11:00) | "stopTooWide" | "noShares" */
  function orb(tb) {
    const G = RULES.gainers;
    /* the live feed sends the candle that is still forming, plus one bar for the last trade (09:38:12), so counting bars closes the
       range too early and its high keeps moving. It is closed only when a bar of 09:45 or later exists. */
    const n = (tb || []).filter(b => D.slotOf(b.t) < G.orBars).length;
    if (!n || n === tb.length) return { status: "buildingRange", order: null, plan: null };
    const rng = tb.slice(0, n);
    const hi = Math.max(...rng.map(r => r.h)), lo = Math.min(...rng.map(r => r.l));
    const out = { orHigh: rp(hi), orLow: rp(lo) };
    const mk = entry => {
      const stop = lo, risk = entry - stop;
      if (!(risk > 0) || risk / entry > G.maxStopPct) return { status: "stopTooWide", riskPct: r2(risk / entry * 100) };
      const target = rp(entry + G.minRR * risk);
      const p = D.plan({ side: "long", entry, stop, target, size: RULES.size, maxLoss: RULES.maxLoss });
      if (!p) return { status: "noShares" };
      return { plan: Object.assign(p, { frame: "5m", rrPrice: G.minRR, orHigh: rp(hi), orLow: rp(lo) }), riskPct: r2(risk / entry * 100) };
    };
    for (let i = n; i < tb.length; i++) {
      const b = tb[i];
      if (D.slotOf(b.t) > G.lastSlot) break;
      if (b.h > hi) {                                   // the buy stop filled: at the 15m high, or at the open if it gapped over it
        const entry = rp(Math.max(hi, b.o));
        const m = mk(entry);
        return Object.assign(out, m, { status: m.plan ? "triggered" : m.status, order: m.plan ? "bought" : null, trigger: { i, t: b.t, price: entry } });
      }
    }
    const last = tb[tb.length - 1];
    if (D.slotOf(last.t) >= G.lastSlot) return Object.assign(out, { status: "noBreak", order: null, plan: null });
    const m = mk(rp(hi));                               // still waiting: a buy stop at the 15m high
    return Object.assign(out, m, { status: m.plan ? "waitBreak" : m.status, order: m.plan ? "buyStop" : null });
  }

  /* ---------- gap candle drawing (display only: it never touches the pick, the plan or the rank) ----------
     On a stock that opened 10%+ up: the first 5-minute candle [lo, hi], and the older daily swing zones it meets walking back in time.
     support = [low, body bottom] of a swing low that crosses the candle's low; resistance = [body top, high] of a swing high that crosses its high.
     cross: true = the most recent zone that crosses the edge | false = none crosses, so the nearest one outside it (10% under / 20% over).
     Backtest, Dec 2024 to Dec 2026: buying at these levels lost money, so they are a reading aid.
     o: {bars (today, 5m), daily (before today, rows [date,o,h,l,c]), prevClose} -> null when there is no gap or no 9:30 bar */
  function gapZones(o) {
    const tb = (o && o.bars) || [], pc = num(o && o.prevClose), b0 = tb[0];
    if (!b0 || !(pc > 0) || D.slotOf(b0.t) !== 0) return null;
    const gap = b0.o / pc - 1, lo = b0.l, hi = b0.h;
    if (gap < RULES.gainers.minGap - 1e-9 || !(lo > 0) || !(hi >= lo)) return null;
    const d = ((o && o.daily) || []).filter(r => Array.isArray(r) && [1, 2, 3, 4].every(i => num(r[i]) > 0)), K = 3, S = [], R = [];
    for (let i = K; i < d.length - K; i++) {
      const w = d.slice(i - K, i + K + 1), r = d[i];
      if (r[3] === Math.min(...w.map(x => x[3]))) S.push({ i, date: r[0], lo: r[3], hi: Math.min(r[1], r[4]) });
      if (r[2] === Math.max(...w.map(x => x[2]))) R.push({ i, date: r[0], lo: Math.max(r[1], r[4]), hi: r[2] });
    }
    const pick = (list, cross, near, better) => {
      const c = list.filter(cross).pop();
      if (c) return Object.assign({ cross: true }, c);
      const q = list.filter(near).sort((a, b) => better(a, b) || b.i - a.i)[0];
      return q ? Object.assign({ cross: false }, q) : null;
    };
    return { gap: r2(gap * 100), lo, hi, t: b0.t, days: d.length,
      sup: pick(S, z => z.lo < lo && z.hi >= lo, z => z.hi < lo && z.hi >= lo * 0.9, (a, b) => b.hi - a.hi),
      res: pick(R, z => z.lo <= hi && z.hi > hi, z => z.lo > hi && z.lo <= hi * 1.2, (a, b) => a.lo - b.lo) };
  }

  /* ---------- GAINERS ----------
     s: {prevClose, prePrice, preHigh, daily, news, filings, bars5m (when the session is open), session?} */
  function gainers(s, asOf) {
    const G = RULES.gainers, why = [];
    const pc = num(s && s.prevClose), pre = num(s && s.prePrice), dly = Array.isArray(s && s.daily) ? s.daily : [];
    if (!(pc > 0) || !(pre > 0)) return { ok: false, why: ["noPremarket"], stage: "pick" };
    const gap = pre / pc - 1;
    if (gap < G.minGap) why.push("gapSmall");
    if (pre < G.minPrice) why.push("under1");
    if (pre > G.maxPrice) why.push("over20");
    const dv = D.dv20(dly); if (dv == null) why.push("noVolume"); else if (dv < G.minDollarVol) why.push("thin");
    const nw = newsRead(s, asOf);
    if (G.needNews && !nw.hasNews) why.push("noNews");
    if (nw.killGainers.length) why.push("badNews:" + nw.killGainers.join(","));
    if (G.skipBuyoutTarget) { const x = explain(nw, { name: s.name, ticker: s.ticker, price: pre }); if (x && x.kind === "buyoutTarget") why.push("buyoutTarget"); }
    const out = { ok: false, why, stage: "pick", gap: r2(gap * 100), price: rp(pre), dv20: dv, news: nw };
    if (why.length) return out;
    // the session is open only when today's bars exist: s.session "pre" (the pre-market scan) or bars of an older day (asOf) -> wait
    let tb = s.session === "pre" ? [] : D.todayBars(s.bars5m || []);
    if (tb.length && asOf && D.nyParts(tb[tb.length - 1].t).day !== asOf) tb = [];
    if (!tb.length) return Object.assign(out, { ok: true, stage: "watch", status: "waitOpen" });
    const o = orb(tb);
    const stage = o.status === "triggered" ? "entry" : o.status === "waitBreak" ? "pending" : o.status === "buildingRange" ? "watch" : "done";
    if (o.status === "noBreak" || o.status === "stopTooWide" || o.status === "noShares") why.push(o.status);
    return Object.assign(out, { ok: !why.length, stage, status: o.status, orHigh: o.orHigh, orLow: o.orLow, riskPct: o.riskPct,
      order: o.order || null, plan: o.plan || null, trigger: o.trigger || null });
  }
  const gainersRank = rows => rows.slice().sort((a, b) => (b.ok - a.ok) || ((b.plan ? 1 : 0) - (a.plan ? 1 : 0))
    || (IMPACT[(b.news || {}).impact || "none"] - IMPACT[(a.news || {}).impact || "none"]) || ((b.gap || 0) - (a.gap || 0)));

  /* ---------- support where 2+ kinds of evidence agree ----------
     input: {bars5m (11 sessions, today last), daily (before today), prevClose, prevHigh, prevLow, pmHigh}
     returns the highest confirmed support under the price, or null, with the kinds that agree */
  function confluence(input) {
    input = input || {};
    const S = RULES.support;
    const tb = D.todayBars(input.bars5m), all = D.parseBars(input.bars5m);
    if (tb.length < 3) return { best: null, cands: [], status: "noBars" };
    const price = tb[tb.length - 1].c, ctx = { prevClose: input.prevClose, prevHigh: input.prevHigh, prevLow: input.prevLow, pmHigh: input.pmHigh };
    const L = D.levels(tb, ctx), vw = D.vwap(tb)[tb.length - 1];
    const Z = D.mtfZones({ bars5m: all, daily: input.daily || [], price }).zones || {};
    const pats = D.patternSignals(tb, ctx);
    const last3 = tb.slice(-3), recentLow = Math.min(...tb.slice(-26).map(r => r.l));
    const near = (a, b) => Math.abs(a / b - 1) <= Math.max(S.tolPct, (num(L.tol) || 0) / b);
    const cands = [];
    for (const s of L.sup || []) cands.push(s.p);
    if (vw > 0 && vw < price) cands.push(vw);
    for (const tf of D.TF_ORDER) for (const z of (Z[tf] ? Z[tf].sup : [])) if (z.hi < price && z.lo > price * (1 - S.maxBelow)) cands.push(z.hi);
    const out = [];
    for (const p of [...new Set(cands.map(rp))]) {
      if (!(p < price) || p < price * (1 - S.maxBelow)) continue;
      const kinds = new Set(), tfs = new Set();
      for (const s of L.sup || []) if (near(s.p, p)) {
        if (s.kinds.some(k => k === "pivotLow")) kinds.add("pivot");
        if (s.kinds.some(k => k === "prevClose" || k === "prevHigh" || k === "prevLow" || k === "pmHigh" || k === "lod")) kinds.add("dayLevel");
      }
      if (vw > 0 && near(vw, p)) kinds.add("vwap");
      for (const tf of D.TF_ORDER) for (const z of (Z[tf] ? Z[tf].sup : [])) if (z.lo <= p * (1 + S.tolPct) && z.hi >= p * (1 - S.tolPct)) tfs.add(tf);
      if (tfs.size >= 2) kinds.add("multiTF");
      if (pats.some(x => x.kind === "candle" && x.side === "bull") && last3.some(r => near(r.l, p))) kinds.add("candle");
      if (pats.some(x => x.kind === "chart" && x.side === "bull" && (x.name === "doubleBottom" || x.name === "invHeadShoulders")) && near(recentLow, p)) kinds.add("chart");
      const zlo = Math.min(p, ...D.TF_ORDER.flatMap(tf => (Z[tf] ? Z[tf].sup : []).filter(z => z.lo <= p * (1 + S.tolPct) && z.hi >= p * (1 - S.tolPct)).map(z => z.lo)));
      out.push({ level: p, bottom: rp(zlo), kinds: [...kinds], tfs: D.TF_ORDER.filter(t => tfs.has(t)), n: kinds.size });
    }
    out.sort((a, b) => b.level - a.level);
    const best = out.find(c => c.n >= S.minKinds) || null;
    return { best, cands: out.slice(0, 5), status: best ? "ok" : "noConfluence", price, zones: Z, pats };
  }

  /* ---------- target: first resistance with R:R >= 2, frames 5m -> 30m -> 1h -> D ---------- */
  function target(entry, stop, zones, res5m) {
    const risk = entry - stop;
    if (!(risk > 0)) return null;
    for (const tf of RULES.frames) {
      const lv = tf === "5m"
        ? [...(res5m || []).map(r => num(r.p ?? r)), ...((zones["5m"] || {}).res || []).map(z => z.lo)]
        : ((zones[tf] || {}).res || []).map(z => z.lo);
      for (const p of lv.filter(v => v > entry).sort((a, b) => a - b).slice(0, 8))
        if ((p - entry) / risk >= RULES.minRR) return { target: rp(p), frame: tf, rr: r2((p - entry) / risk) };
    }
    return null;
  }

  function buildPlan(entry, sup, zones, res5m) {
    const S = RULES.support;
    const stop = Math.floor(sup.bottom * (1 - S.stopBuf) * 1e4) / 1e4, risk = (entry - stop) / entry;
    if (risk > S.maxStopPct) return { plan: null, status: "stopTooWide", riskPct: r2(risk * 100) };
    if (risk < S.minStopPct) return { plan: null, status: "stopTooTight", riskPct: r2(risk * 100) };
    const t = target(entry, stop, zones, res5m);
    if (!t) return { plan: null, status: "noTarget1to2", riskPct: r2(risk * 100) };
    const p = D.plan({ side: "long", entry, stop, target: t.target, size: RULES.size, maxLoss: RULES.maxLoss });
    if (!p) return { plan: null, status: "noShares" };
    return { plan: Object.assign(p, { frame: t.frame, rrPrice: t.rr }), status: "ok", riskPct: r2(risk * 100) };
  }

  /* ---------- PUNCH (bounce, long): قواعد اللوزرز زي ما هي، الاسم بس اتغيّر ----------
     s: {prevClose, price?, daily, news, filings, bars5m} */
  function bounceConfirmed(tb, level) {
    const n = tb.length; if (n < 3) return { ok: false };
    const last = tb[n - 1], prev = tb[n - 2], tol = RULES.support.tolPct;
    const touched = tb.slice(-3).some(r => r.l <= level * (1 + tol));
    const pats = D.patternSignals(tb, {}).filter(x => x.kind === "candle" && x.side === "bull").map(x => x.name);
    const turn = pats.length > 0 || last.c > prev.h;
    const above = last.c > level && last.c > last.o;
    return { ok: touched && turn && above, touched, turn, above, candles: pats };
  }
  function punch(s, asOf) {
    const Lr = RULES.losers, why = [];
    const pc = num(s && s.prevClose), dly = Array.isArray(s && s.daily) ? s.daily : [];
    const tb = D.todayBars((s && s.bars5m) || []);
    const price = tb.length ? tb[tb.length - 1].c : num(s && s.price);
    if (!(pc > 0) || !(price > 0)) return { ok: false, why: ["noBars"], stage: "pick" };
    const chg = price / pc - 1;
    if (chg > Lr.maxChg) why.push("dropSmall");
    if (price < Lr.minPrice) why.push("under1");
    if (price > Lr.maxPrice) why.push("over20");
    const dv = D.dv20(dly), dayVal = tb.reduce((a, r) => a + (r.v || 0) * r.c, 0);
    if (dv == null && !dayVal) why.push("noVolume"); else if ((dv || 0) < Lr.minDollarVol && dayVal < Lr.minDollarVol) why.push("thin");
    const nw = newsRead(s, asOf);
    if (nw.killLosers.length) why.push("badNews:" + nw.killLosers.join(","));
    const out = { ok: false, why, stage: "pick", chg: r2(chg * 100), price: rp(price), dv20: dv, news: nw };
    if (why.length) return out;
    const pd = dly.length ? dly[dly.length - 1] : null;
    const cf = confluence({ bars5m: s.bars5m, daily: dly, prevClose: pc, prevHigh: pd ? num(pd[2] ?? pd.h) : null, prevLow: pd ? num(pd[3] ?? pd.l) : null });
    // for a bounce the support can be the level the price is sitting on: also accept the best candidate at or just under the price
    out.support = cf.best; out.supportCands = cf.cands;
    if (!cf.best) return Object.assign(out, { ok: true, stage: "watch", status: cf.status });
    const bc = bounceConfirmed(tb, cf.best.level);
    out.bounce = bc;
    if (!bc.ok) return Object.assign(out, { ok: true, stage: "watch", status: "waitBounce" });
    const lv = D.levels(tb, { prevClose: pc });
    const bp = buildPlan(price, cf.best, cf.zones, lv.res);
    return Object.assign(out, { ok: true, stage: bp.plan ? "entry" : "watch", status: bp.status, riskPct: bp.riskPct, order: bp.plan ? "buyNow" : null, plan: bp.plan });
  }
  const punchRank = rows => rows.slice().sort((a, b) => (b.ok - a.ok) || ((b.plan ? 1 : 0) - (a.plan ? 1 : 0))
    || (((b.support || {}).n || 0) - ((a.support || {}).n || 0)) || ((b.dv20 || 0) - (a.dv20 || 0)) || ((a.chg || 0) - (b.chg || 0)));

  const WHY_AR = { noPremarket: "مفيش سعر قبل الافتتاح", gapSmall: "الفجوة أقل من 10%", dropSmall: "النزول أقل من 10%", under1: "السعر أقل من 1$", over20: "السعر أكتر من 20$",
    noVolume: "حجم التداول مش معروف", thin: "السيولة أقل من مليون دولار في اليوم", noNews: "مفيش خبر", buyoutTarget: "عليه عرض استحواذ",
    waitOpen: "مستني الافتتاح", buildingRange: "بيتكوّن أعلى وأقل سعر في أول 15 دقيقة", waitBreak: "أمر شراء مستني كسر أعلى أول 15 دقيقة",
    triggered: "اتكسر أعلى أول 15 دقيقة: اتشرى", noBreak: "ما كسرش أعلى أول 15 دقيقة لحد 11:00", stopTooWide: "الستوب بعيد أوي (أكتر من 15%)",
    noShares: "الحجم صفر بعد حد الـ25$", noBars: "مفيش شموع", noConfluence: "مفيش دعم بيتفق عليه مؤشرين", waitBounce: "مستني تأكيد الارتداد",
    stopTooTight: "الستوب لازق في الدخول", noTarget1to2: "مفيش مقاومة بتدي 1:2 على أي فريم", noBounce: "مفيش ارتداد مؤكد"};
  const NEWS_AR = { bankruptcy: "إفلاس/شطب", offering: "طرح أسهم", legal: "قضية/تحقيق", merger: "استحواذ/اندماج", fda: "FDA/تجارب", earnings: "نتايج أعمال",
    guidance: "توقعات", contract: "عقد/شراكة", analyst: "محللين", product: "منتج", other: "خبر تاني" };

  return { RULES, TYPES, IMPACT, newsRead, EXPLAIN, explain, isDebt, insiderKind, orb, gapZones, gainers, gainersRank, confluence, target, buildPlan, bounceConfirmed, punch, punchRank, WHY_AR, NEWS_AR };
});
