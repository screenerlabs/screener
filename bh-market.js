/* نبذة السوق في تاب «السوق»: اتجاه كل مؤشر، بيانات اليوم وتأثيرها المعتاد، والخلاصة. عرض وشرح بس:
 * مالهاش أي دخل في الاختيار أو الخطة، ومفيهاش توقع ولا نصيحة شراء أو بيع. كل نص [عربي، إنجليزي].
 * المتصفح: window.BHMarket — Node: require('./bh-market.js'). مفاتيح NEWS هي مفاتيح econ_calendar.py. */
(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.BHMarket = api;
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';
  const HOT = ["رقم أعلى من اللي السوق مستنيه غالباً بيضغط على الأسهم لأن الفايدة ممكن تفضل عالية، والأقل غالباً بيدعمها.", "A figure above what the market expects usually weighs on stocks because rates may stay high; a lower one usually supports them."];
  const GROWTH = ["رقم أقوى معناه اقتصاد أحسن، بس لو قوي زيادة ممكن يقلق السوق من الفايدة.", "A stronger figure means a healthier economy, but one that is too strong can raise worries about rates."];
  const NEWS = {
    fomc: { imp: "high", name: ["قرار الفايدة من الفيدرالي", "Fed rate decision"], what: ["البنك المركزي الأمريكي بيعلن سعر الفايدة.", "The US central bank announces its interest rate."], effect: ["من أقوى الأخبار على السوق كله. رفع الفايدة أو كلام متشدد غالباً بيضغط على الأسهم، والخفض غالباً بيدعمها.", "One of the strongest events for the whole market. A hike or tough wording usually weighs on stocks; a cut usually supports them."] },
    cpi: { imp: "high", name: ["التضخم (CPI)", "Inflation (CPI)"], what: ["أسعار السلع والخدمات للمستهلك زادت قد إيه.", "How much consumer prices rose."], effect: HOT },
    jobs: { imp: "high", name: ["تقرير الوظائف", "Jobs report"], what: ["عدد الوظائف الجديدة ونسبة البطالة ونمو الأجور.", "New jobs, the unemployment rate and wage growth."], effect: ["من أكتر البيانات اللي بتحرك السوق. رقم ضعيف بيقلق من الاقتصاد، ورقم قوي زيادة بيقلق من الفايدة.", "Among the most market-moving data. A weak figure raises worries about the economy; one that is too strong raises worries about rates."] },
    pce: { imp: "high", name: ["تضخم PCE", "PCE inflation"], what: ["مقياس التضخم اللي الفيدرالي بيعتمد عليه.", "The inflation measure the Fed relies on."], effect: HOT },
    ppi: { imp: "medium", name: ["أسعار المنتجين (PPI)", "Producer prices (PPI)"], what: ["أسعار البيع عند المصانع والموردين.", "Prices charged by producers and suppliers."], effect: HOT },
    gdp: { imp: "medium", name: ["الناتج المحلي (GDP)", "GDP growth"], what: ["الاقتصاد الأمريكي كبر بنسبة قد إيه.", "How fast the US economy grew."], effect: GROWTH },
    retail: { imp: "medium", name: ["مبيعات التجزئة", "Retail sales"], what: ["الناس صرفت أكتر ولا أقل من الشهر اللي قبله.", "Whether people spent more or less than the month before."], effect: GROWTH },
    claims: { imp: "medium", name: ["طلبات إعانة البطالة", "Jobless claims"], what: ["عدد اللي طلبوا إعانة بطالة لأول مرة الأسبوع اللي فات.", "How many people filed for unemployment for the first time last week."], effect: ["بتتنشر كل أسبوع وتأثيرها غالباً محدود، إلا لو الرقم اتغير فجأة.", "It comes out weekly and its effect is usually limited, unless the figure jumps."] },
    ismMfg: { imp: "medium", name: ["مؤشر ISM الصناعي", "ISM manufacturing"], what: ["نشاط المصانع. فوق 50 نمو، وتحت 50 انكماش.", "Factory activity. Above 50 is growth, below 50 is contraction."], effect: GROWTH },
    ismSvc: { imp: "medium", name: ["مؤشر ISM للخدمات", "ISM services"], what: ["نشاط قطاع الخدمات. فوق 50 نمو، وتحت 50 انكماش.", "Services activity. Above 50 is growth, below 50 is contraction."], effect: GROWTH },
    jolts: { imp: "medium", name: ["الوظائف المتاحة (JOLTS)", "Job openings (JOLTS)"], what: ["عدد الوظائف الفاضية عند الشركات.", "How many jobs companies have open."], effect: GROWTH },
    adp: { imp: "medium", name: ["وظائف القطاع الخاص (ADP)", "Private payrolls (ADP)"], what: ["تقدير لوظائف الشركات قبل تقرير الوظائف الرسمي.", "An estimate of company hiring ahead of the official jobs report."], effect: GROWTH },
    umich: { imp: "medium", name: ["ثقة المستهلك (ميشيجان)", "Consumer sentiment (Michigan)"], what: ["استطلاع لنظرة الناس للاقتصاد.", "A survey of how people see the economy."], effect: ["تأثيره غالباً محدود، والسوق بيبص على توقعات التضخم اللي فيه.", "Its effect is usually limited; the market looks at its inflation expectations."] },
    conf: { imp: "medium", name: ["ثقة المستهلك", "Consumer confidence"], what: ["استطلاع لثقة الناس في الاقتصاد والوظائف.", "A survey of confidence in the economy and jobs."], effect: ["تأثيره غالباً محدود، إلا لو الرقم بعيد عن اللي قبله.", "Its effect is usually limited, unless it is far from the previous one."] },
    durable: { imp: "medium", name: ["طلبات السلع المعمرة", "Durable goods orders"], what: ["طلبات المصانع على المعدات والأجهزة اللي بتعيش سنين.", "Orders for equipment and goods that last for years."], effect: GROWTH }
  };
  const VALUE = { rate: ["الفايدة", "Rate"], yy: ["سنوي", "Yearly"], mm: ["شهري", "Monthly"], coreYy: ["الأساسي سنوي", "Core yearly"], payrolls: ["الوظائف", "Jobs"], unemp: ["البطالة", "Unemployment"], wages: ["الأجور شهري", "Wages monthly"], growth: ["النمو", "Growth"], claims: ["الطلبات", "Claims"], index: ["المؤشر", "Index"], openings: ["الوظائف المتاحة", "Openings"] };
  const IMPACT = { high: ["تأثير قوي", "Strong effect"], medium: ["تأثير متوسط", "Medium effect"] };
  const TREND = { up: ["اتجاه صاعد", "Uptrend"], down: ["اتجاه هابط", "Downtrend"], side: ["اتجاه عرضي", "Sideways"] };
  const num = v => typeof v === 'number' && isFinite(v) ? v : null;
  const sgn = v => (v >= 0 ? "+" : "") + v.toFixed(2) + "%";
  const known = evs => (Array.isArray(evs) ? evs : []).filter(e => e && NEWS[e.key] && Date.parse(e.at));
  const done = e => (e.values || []).some(v => num(v.actual) != null);

  /* جملة مكان السعر من المتوسطين، وحركة الأسبوع والشهر. رقم ناقص = الجملة بتتشال، مش بتتخمن */
  function trendLine(t) {
    const p = num(t.close), a = num(t.ma50), b = num(t.ma200), w = num(t.chg5), m = num(t.chg20), ar = [], en = [];
    if (p != null && a != null && b != null) {
      const x = p > a && p > b ? ["فوق متوسط 50 و200 يوم", "above its 50- and 200-day averages"] : p <= a && p <= b ? ["تحت متوسط 50 و200 يوم", "below its 50- and 200-day averages"]
        : p > a ? ["فوق متوسط 50 وتحت متوسط 200 يوم", "above its 50-day and below its 200-day average"] : ["تحت متوسط 50 وفوق متوسط 200 يوم", "below its 50-day and above its 200-day average"];
      ar.push(x[0]); en.push(x[1]);
    }
    if (w != null) { ar.push(`5 جلسات \u2066${sgn(w)}\u2069`); en.push(`5 sessions ${sgn(w)}`); }
    if (m != null) { ar.push(`20 جلسة \u2066${sgn(m)}\u2069`); en.push(`20 sessions ${sgn(m)}`); }
    return [ar.join(" · "), en.join(" · ")];
  }
  /* اللي فاضل عليه ساعة أو أقل، الأقرب الأول */
  const soon = (evs, now) => known(evs).filter(e => { const d = Date.parse(e.at) - now; return d > 0 && d <= 3600e3; }).sort((a, b) => Date.parse(a.at) - Date.parse(b.at) || (NEWS[a.key].imp === "high" ? -1 : 1));
  const cairo = ms => new Intl.DateTimeFormat("en-CA", { timeZone: "Africa/Cairo", year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date(ms));
  function split(evs, now) {
    const d = cairo(now), a = known(evs);
    return { today: a.filter(e => cairo(Date.parse(e.at)) === d), next: a.filter(e => cairo(Date.parse(e.at)) > d) };
  }

  /* الخلاصة: عنوان من حالة السوق وحركة الجلسة، وتحته الأسباب. state هي حالة السوق المنشورة، ومش بتتحسب هنا تاني.
     o: {state, vix, tiles, events (null = الجدول مش متاح), now, open: فيه جلسة النهارده, last: الأرقام من جلسة فاتت} */
  function summary(o) {
    const c = (o.tiles || []).map(t => num(t.chg)).filter(v => v != null), n = c.length, ups = c.filter(v => v > 0.1).length, dns = c.filter(v => v < -0.1).length;
    const day = !n ? null : ups === n ? "up" : dns === n ? "down" : "mix", L0 = o.last ? ["في آخر جلسة", "in the last session"] : ["النهارده", "today"];
    const H = {
      up: { up: ["سوق صاعد وجلسة إيجابية", "A rising market with a positive session"], down: ["سوق صاعد بس الجلسة نازلة", "A rising market, but the session is down"], mix: ["سوق صاعد وجلسة هادية أو مختلطة", "A rising market with a flat or mixed session"] },
      down: { up: ["سوق هابط بس الجلسة طالعة", "A falling market, but the session is up"], down: ["سوق هابط وجلسة سلبية", "A falling market with a negative session"], mix: ["سوق هابط وجلسة هادية أو مختلطة", "A falling market with a flat or mixed session"] },
      side: { up: ["سوق من غير اتجاه واضح وجلسة إيجابية", "A market without a clear trend, and a positive session"], down: ["سوق من غير اتجاه واضح وجلسة سلبية", "A market without a clear trend, and a negative session"], mix: ["سوق من غير اتجاه واضح", "A market without a clear trend"] }
    };
    const title = !H[o.state] ? ["حالة السوق مش معروفة دلوقتي", "The market state isn't known right now"] : H[o.state][day || "mix"], lines = [];
    const st = (o.tiles || []).filter(t => TREND[t.state]);
    if (st.length > 1) { const u = st.filter(t => t.state === "up").length, d = st.filter(t => t.state === "down").length;
      lines.push([`${u} من ${st.length} مؤشرات في اتجاه صاعد${d ? `، و${d} في اتجاه هابط` : ""}.`, `${u} of ${st.length} indices are in an uptrend${d ? `, ${d} in a downtrend` : ""}.`]); }
    if (n > 1) lines.push(day === "up" ? [`كل المؤشرات طالعة ${L0[0]}.`, `All the indices are up ${L0[1]}.`] : day === "down" ? [`كل المؤشرات نازلة ${L0[0]}.`, `All the indices are down ${L0[1]}.`] : [`المؤشرات مختلطة أو شبه ثابتة ${L0[0]}.`, `The indices are mixed or nearly flat ${L0[1]}.`]);
    const v = num(o.vix);
    if (v != null) { const k = v < 15 ? ["والسوق هادي", "calm"] : v < 20 ? ["في المستوى العادي", "normal"] : v < 30 ? ["والقلق أعلى من العادي", "more nervous than usual"] : ["والخوف عالي", "fearful"];
      lines.push([`مؤشر الخوف VIX عند ${v.toFixed(1)}، ${k[0]}.`, `The VIX fear gauge is at ${v.toFixed(1)}: ${k[1]}.`]); }
    if (o.open === false) lines.push(["البورصة مقفولة النهارده.", "The market is closed today."]);
    if (o.events === null) lines.push(["مواعيد البيانات الاقتصادية مش متاحة دلوقتي.", "The economic calendar isn't available right now."]);
    else if (o.events) {
      const left = split(o.events, o.now).today.filter(e => Date.parse(e.at) > o.now), hi = left.filter(e => NEWS[e.key].imp === "high"), pick = hi.length ? hi : left;
      const nm = i => [...new Set(pick.map(e => NEWS[e.key].name[i]))].slice(0, 2);
      if (pick.length) lines.push([`لسه فيه بيانات ${hi.length ? "قوية" : "متوسطة التأثير"} النهارده: ${nm(0).join(" و")}. ممكن تغيّر حركة السوق.`, `${hi.length ? "Major" : "Medium-impact"} data is still due today: ${nm(1).join(" and ")}. It could change the market's direction.`]);
      else if (o.open !== false) lines.push(["مفيش بيانات مؤثرة باقية النهارده.", "No market-moving data is left today."]);
    }
    return { tone: o.state === "up" || o.state === "down" ? o.state : "", title, lines };
  }
  return { NEWS, VALUE, IMPACT, TREND, trendLine, soon, split, summary, done, known };
});
