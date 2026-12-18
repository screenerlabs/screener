#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""تقرير تليجرام: قبل الفتح / بعد الإغلاق / ملخص الأسبوع.
المفتاح والـ chat id من متغيرات البيئة (GitHub Secrets) — مش مكتوبين في أي ملف.
لو المفتاح مش موجود، السكربت بيقول كده وبس، ومش بيبعت حاجة."""
import argparse
import datetime as dt
import json
import os
import sys

import requests

CAIRO = dt.timezone(dt.timedelta(hours=2))
LAST = "ده تقرير فحص مش توصية بالشراء أو البيع."


def load(p, d=None):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return d


def num(v):
    try:
        v = float(v)
        return v if v == v else None
    except Exception:
        return None


def f2(v, dec=2):
    v = num(v)
    return "—" if v is None else f"{v:,.{dec}f}"


def pct(v):
    v = num(v)
    return "—" if v is None else f"{v:+.1f}%"


def state_of(ix, vix):
    if not ix or num(ix.get("close")) is None or num(ix.get("ma50")) is None or num(ix.get("ma200")) is None:
        return None
    c, a, b = num(ix["close"]), num(ix["ma50"]), num(ix["ma200"])
    st = "إيجابي" if (c > a and c > b) else "سلبي" if (c < a and c < b) else "محايد"
    v = num(vix)
    if v is not None and v > 25 and st == "إيجابي":
        st = "محايد"
    if v is not None and v > 30 and st == "محايد":
        st = "سلبي"
    return st


def market_text(site, market, kind):
    base = os.path.join(site, "data", "api") if market == "US" else os.path.join(site, "data", "api", "egx")
    scan = load(os.path.join(base, "scan.json"), {}) or {}
    mb = load(os.path.join(site, "data", "api", f"market_{market}.json"), {}) or {}
    stocks = scan.get("stocks") or []
    cur = "ج.م" if market == "EGX" else "$"
    name = "البورصة المصرية (EGX)" if market == "EGX" else "السوق الأمريكي"
    ix = mb.get("index") or scan.get("index") or {}
    st = state_of(ix, (mb.get("vix") or {}).get("level"))
    lines = [f"📊 {name} — {'قبل الفتح' if kind == 'pre' else 'بعد الإغلاق'}"]
    lines.append(f"🕒 {dt.datetime.now(CAIRO).strftime('%Y-%m-%d %H:%M')} القاهرة")
    if ix.get("close") is not None:
        extra = f" · VIX {f2((mb.get('vix') or {}).get('level'))}" if (mb.get("vix") or {}).get("level") is not None else ""
        chg = pct(ix.get("chg"))
        lines.append(f"المؤشر: {ix.get('name') or ('EGX30' if market == 'EGX' else 'S&P 500')} {f2(ix.get('close'))} ({chg})"
                     f" · MA50 {f2(ix.get('ma50'))} · MA200 {f2(ix.get('ma200'))}{extra}")
        if st:
            lines.append(f"حالة السوق: {st}")
    br = mb.get("breadth") or {}
    if br.get("n"):
        lines.append(f"العرض: {br.get('up', 0)} صاعد · {br.get('down', 0)} هابط من {br.get('n')}")
    mv = [s for s in stocks if num(s.get("changePct")) is not None]
    up = sorted(mv, key=lambda s: -num(s["changePct"]))[:5]
    dn = sorted(mv, key=lambda s: num(s["changePct"]))[:5]
    if up:
        lines.append("أعلى 5: " + " · ".join(f"{s['ticker']} {pct(s['changePct'])}" for s in up))
    if dn:
        lines.append("أقل 5: " + " · ".join(f"{s['ticker']} {pct(s['changePct'])}" for s in dn))
    if stocks:
        lines.append(f"القائمة المنشورة: {len(stocks)} سهم · سعر وقيمة بال{'جنيه' if market == 'EGX' else 'دولار'}")
    if market == "US" and kind == "pre":
        ext = load(os.path.join(site, "data", "api", "extended.json"), {}) or {}
        top = (ext.get("stocks") or [])[:3]
        if top:
            lines.append("")
            lines.append(f"🌅 {ext.get('sessionLabel') or 'قبل الافتتاح'} — أكبر 3 حركة (TradingView · {ext.get('asOf')})")
            for z in top:
                lines.append(f"• {z.get('t')} {f2(z.get('price'))} ({pct(z.get('chg'))}) — {z.get('verdictWhy') or ''}")
        else:
            lines.append("")
            lines.append("🌅 قبل الافتتاح: البيانات مش متاحة دلوقتي")
    return "\n".join(lines)


def watch_text():
    """قايمة المتابعة: بتتعرض بس لو متوفرة كـ JSON في TELEGRAM_WATCHLIST.
    غير كده بنقول الحقيقة: إنها على جهازه."""
    raw = os.environ.get("TELEGRAM_WATCHLIST") or ""
    if not raw.strip():
        return ("👁 قايمتك: محفوظة في متصفح جهازك، فمش متاحة للسكربت ده — مفيش تنبيهات قايمة في الرسالة دي. "
                "لما تتخزن في قاعدة بيانات، هتوصلك هنا.")
    try:
        rows = json.loads(raw)
    except Exception:
        return "👁 قايمتك: البيانات المحفوظة مش قابلة للقراءة، فمفيش تنبيهات في الرسالة دي."
    if not isinstance(rows, list) or not rows:
        return "👁 قايمتك: فاضية."
    out = ["👁 قايمتك:"]
    alerts = []
    for r in rows[:25]:
        t = r.get("t") or ""
        price = num(r.get("lastPrice") or r.get("price"))
        sup = num(r.get("nowSup") or r.get("sup"))
        tgt = num(r.get("target"))
        stop = num(r.get("stop"))
        st = r.get("status") or ""
        out.append(f"• {t}: {f2(price)}" + (f" · دعم {f2(sup)}" if sup else "") + (f" · هدف {f2(tgt)}" if tgt else "") + (f" · إلغاء {f2(stop)}" if stop else ""))
        if st == "near":
            alerts.append(f"⚠ {t} قرب من الدعم {f2(sup)}")
        elif st == "target":
            alerts.append(f"✅ {t} وصل الهدف {f2(tgt)}")
        elif st == "stop":
            alerts.append(f"🛑 {t} كسر مستوى الإلغاء {f2(stop)}")
        elif st == "broken":
            alerts.append(f"🛑 {t} كسر الدعم {f2(sup)}")
    if alerts:
        out.append("تنبيهات:")
        out.extend(alerts)
    return "\n".join(out)


def weekly_text(site):
    parts = ["🗓 ملخص الأسبوع — من بيانات الفحص المنشورة"]
    for m in ("US", "EGX"):
        base = os.path.join(site, "data", "api") if m == "US" else os.path.join(site, "data", "api", "egx")
        scan = load(os.path.join(base, "scan.json"), {}) or {}
        mb = load(os.path.join(site, "data", "api", f"market_{m}.json"), {}) or {}
        ix = mb.get("index") or {}
        st = state_of(ix, (mb.get("vix") or {}).get("level"))
        nm = "EGX" if m == "EGX" else "US"
        br = mb.get("breadth") or {}
        parts.append(f"\n{nm}: المؤشر {f2(ix.get('close'))} ({pct(ix.get('chg'))}) · الحالة {st or '—'} · "
                     f"{br.get('up', 0)} صاعد / {br.get('down', 0)} هابط · {len(scan.get('stocks') or [])} سهم في القائمة")
    parts.append("\n👁 قايمتك وصفقاتك محفوظة على جهازك — مش متاحة للسكربت، فمش داخلة في الملخص ده.")
    return "\n".join(parts)


def send(text):
    token = (os.environ.get("TELEGRAM_BOT_TOKEN") or "").strip()
    chat = (os.environ.get("TELEGRAM_CHAT_ID") or "").strip()
    if not token or not chat:
        print("تليجرام: مفيش TELEGRAM_BOT_TOKEN أو TELEGRAM_CHAT_ID — مفيش إرسال.")
        return False
    r = requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                      data={"chat_id": chat, "text": text, "disable_web_page_preview": "true"}, timeout=25)
    j = {}
    try:
        j = r.json() or {}
    except Exception:
        j = {}
    ok = r.status_code == 200 and j.get("ok")
    if ok:
        res = j.get("result") or {}
        ch = res.get("chat") or {}
        print(f"تليجرام: تم الإرسال · message_id={res.get('message_id')} · chat_id={ch.get('id')} · type={ch.get('type')}")
    else:
        print(f"تليجرام: فشل {r.status_code} {str(j)[:200]}")
    return bool(ok)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--kind", choices=["pre", "post", "weekly", "stale"], required=True)
    ap.add_argument("--market", default="US", choices=["US", "EGX", "both"])
    ap.add_argument("--site", default="site")
    ap.add_argument("--dry", action="store_true", help="اطبع الرسالة بس من غير إرسال")
    ap.add_argument("--if-stale", action="store_true", help="ابعت تنبيه القديم بس لو الفحص الأمريكي مش من النهاردة")
    a = ap.parse_args()
    if a.kind == "stale":
        scan = load(os.path.join(a.site, "data", "api", "scan.json"), {}) or {}
        if a.if_stale:
            et_today = dt.datetime.now(dt.timezone(dt.timedelta(hours=-5))).strftime("%Y-%m-%d")
            if str(scan.get("asOf") or "")[:10] >= et_today:
                print("الفحص حديث — مفيش تنبيه.")
                return
        egx = load(os.path.join(a.site, "data", "api", "egx", "scan.json"), {}) or {}
        text = ("⚠️ بيانات الصفحة قديمة — الفحص الجديد ما نجحش.\n"
                f"آخر فحص أمريكي منشور: {scan.get('asOf') or 'مفيش'}\n"
                f"آخر فحص مصري منشور: {egx.get('asOf') or 'مفيش'}\n"
                "الأرقام اللي على الصفحة دلوقتي من الجلسة القديمة، مش من النهاردة.\n\n" + LAST)
        print(text)
        if not a.dry:
            send(text)
        return
    if a.kind == "weekly":
        text = weekly_text(a.site) + "\n\n" + LAST
    else:
        markets = ["US", "EGX"] if a.market == "both" else [a.market]
        text = "\n\n".join(market_text(a.site, m, a.kind) for m in markets) + "\n\n" + watch_text() + "\n\n" + LAST
    print(text)
    if a.dry:
        return
    if not send(text):
        sys.exit(0)


if __name__ == "__main__":
    main()
