/* كارت «الأكثر نشاطاً» لازم يفضل نفس كارت الجاينرز: نفس الأقسام بنفس الترتيب.
   الاختبار ده بيقرا الصفحة نفسها ويمنع رجوع الكارت المختصر (الإحصائيات + الخطة بس). */
const assert = require("assert");
const fs = require("fs");
const path = require("path");

const src = fs.readFileSync(path.join(__dirname, "site_index.html"), "utf8");
function fnBody(name) {
  const i = src.indexOf("function " + name + "(");
  assert.ok(i >= 0, "مفيش function " + name + " في site_index.html");
  const j = src.indexOf("\nfunction ", i + 1);
  return src.slice(i, j < 0 ? src.length : j);
}

/* كل قسم: بديل كارت الجاينرز / بديل كارت الأكثر نشاطاً */
const SECTIONS = [
  ["signal", /daySignalLine\(|maSignalLine\(/],
  ["head", /class="top"/],
  ["news", /newsHTML\(|maNews\(/],
  ["catalyst", /dayCatHTML\(/],
  ["setup", /daySetupHTML\(|maSetupHTML\(/],
  ["chart", /dayChartHTML\(|maLevelsSVG\(/],
  ["plan", /dayKeys\(/],
  ["form", /data-dayentry=/],
  ["tradingview", /class="tvl"/],
  ["paper", /data-daylog="[^"]*:paper"/],
  ["real", /data-daylog="[^"]*:real"/]
];

let n = 0;
const t = (name, fn) => { fn(); n++; console.log("ok  " + name); };

const gainers = fnBody("dayLongCard");
const mostActive = fnBody("maCard");

t("كل قسم في كارت الجاينرز موجود في كارت الأكثر نشاطاً", () => {
  for (const [name, rx] of SECTIONS) {
    assert.ok(rx.test(gainers), "كارت الجاينرز مافيهوش قسم " + name);
    assert.ok(rx.test(mostActive), "كارت الأكثر نشاطاً مافيهوش قسم " + name);
  }
});

t("الأقسام بنفس الترتيب في الكارتين", () => {
  const order = body => SECTIONS.map(([name, rx]) => [name, body.search(rx)]).filter(x => x[1] >= 0).map(x => x[0]);
  assert.deepStrictEqual(order(mostActive), order(gainers));
});

t("الاختبار بيمسك الكارت المختصر لو رجع", () => {
  /* الكارت القديم كان: stats + plan + why بس — من غير خبر ولا مستويات ولا شارت ولا لينك */
  const shortCard = `<article class="pick"><div class="keys">stats</div><div class="keys">plan</div></article>`;
  const hit = SECTIONS.filter(([, rx]) => rx.test(shortCard)).length;
  assert.ok(hit < 3, "الكارت المختصر مابيتحسبش كامل");
});

t("punchHTML بيرسم maCard بالصفوف كلها (مش الكارت المختصر)", () => {
  const body = fnBody("punchHTML");
  assert.ok(/maCard\(s, i\)/.test(body), "punchHTML مش بيرسم maCard(s, i)");
  assert.ok(!/list\.map\(maCard\)/.test(body), "لسه بيرسم الكارت القديم");
  assert.ok(/state\.dayma/.test(body), "state.dayma مش متسجل — زرار الصفقة مش هيلاقي الخطة");
});

t("الخطة على كارت الأكثر نشاطاً من البايلود بس — مفيش حساب في الصفحة", () => {
  assert.ok(/BHMA\.plan\(/.test(mostActive), "الكارت مش بيقرا الخطة من BHMA.plan");
  for (const bad of ["dayPlanTarget(", "dayLongPlanParts(", "BHPlay.punch(", "BHDay.mtfZones(", "dayPlanFor("]) {
    assert.ok(mostActive.indexOf(bad) < 0, "الكارت بيحسب حاجة بنفسه: " + bad);
  }
});

t("سبب التقدير C ظاهر، واللي مالهوش بيانات مكتوب عليه «غير متاح»", () => {
  assert.ok(/gradeWhy/.test(mostActive), "سبب التقدير مش على الكارت");
  assert.ok(/maNotAvailHTML\(/.test(mostActive), "سطر «غير متاح» مش على الكارت");
  assert.ok(/maLevelsHTML\(/.test(mostActive), "سطور المستويات مش على الكارت");
  assert.ok(/earnLine\(/.test(mostActive), "سطر نتايج الشركة الجاية مش على الكارت");
});

t("سطر نتايج الشركة الجاية على التلات كروت", () => {
  assert.ok(/earnLine\(r\.t/.test(fnBody("dayLongCard")), "كارت الجاينرز");
  assert.ok(/earnLine\(r\.t/.test(fnBody("fadeCard")), "كارت اللوزرز");
  assert.ok(/earnLine\(s\.ticker/.test(mostActive), "كارت الأكثر نشاطاً");
});

t("مربع «الخبر ده معناه إيه؟» على كارت الأكثر نشاطاً", () => {
  const news = fnBody("maNews") + fnBody("maNewsMain");
  assert.ok(/newsRead\(/.test(news), "الكارت مش بيقرا الخبر بالشكل اللي الشرح بيحتاجه");
  assert.ok(/newsExplainHTML\(/.test(news), "مربع الخبر مش على الكارت");
  assert.ok(/newsOf\(/.test(news) && /newsOf\(/.test(fnBody("maItems")), "الأخبار لازم تيجي من ملف الأخبار: عنوان صف اللوحة فاضي دايماً");
  assert.ok(/مفيش خبر/.test(news), "لازم يكتب «مفيش خبر» لما المصدر يرد من غير أخبار");
  assert.ok(/maNews\(s\)/.test(mostActive), "الكارت مش بينادي maNews");
});

t("مكتبة الكارت بتعلن نفس ترتيب الأقسام", () => {
  const MA = require("./bh-ma.js");
  assert.deepStrictEqual(MA.SECTIONS, ["signal", "head", "grade", "news", "catalyst", "setup", "chart", "levels", "plan", "form"]);
});

console.log(n + " tests passed");
