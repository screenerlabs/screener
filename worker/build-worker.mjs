/* يجمع الـ worker في ملف واحد قبل النشر: bh-adv.js بيتحط قبل worker.js
   عشان Cloudflare تنشر ملف واحد من غير import لملف برة مجلد الـ worker. */
import { readFileSync, writeFileSync } from "node:fs";

const adv = readFileSync(new URL("../bh-adv.js", import.meta.url), "utf8");
let w = readFileSync(new URL("./worker.js", import.meta.url), "utf8");
w = w.replace(/^\s*import\s+["']\.\/bh-adv\.js["'];?\s*$/m, "/* bh-adv.js inlined below */");
const out = "/* built by build-worker.mjs - do not edit by hand */\n" + adv + "\n" + w;
writeFileSync(new URL("./worker-bundle.js", import.meta.url), out);
console.log("worker-bundle.js", out.length, "bytes");
