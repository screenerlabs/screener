#!/usr/bin/env python3
"""علامة الماليات على كروت الأسهم الأمريكية (قوية / متوسطة / ضعيفة). عرض بس: ما بتغيّرش الاختيار ولا الخطة ولا التقدير.

المصدر: ماليات الشركات في TradingView (آخر 12 شهر، ولو مش كاملة آخر سنة مالية)، كل الأسهم في طلب واحد.
  g قوية    كل الشروط: كسبانة في آخر 12 شهر وآخر سنة مالية، إيراداتها بتزيد، شغلها بيدخّل كاش، ديونها متغطية
            (الكاش يغطيها، أو الباقي منها يتسدد من كاش 3 سنين شغل. الصناديق العقارية: الدين مش أكبر من حقوق الملكية)
  r ضعيفة   بتخسر وشغلها بيصرف كاش. شركة من غير إيرادات لسه بتقع هنا لوحدها
  y متوسطة  الباقي
  null      رقم أساسي ناقص أو قديم: «مش متاحة»، من غير تخمين
البنوك والتأمين وشركات التمويل: الديون والكاش جزء من الشغل نفسه، فبنبص على المكسب، وزيادته، والعائد على حقوق الملكية (10% أو أكتر).

  python fins.py
"""
import datetime as dt
import json
import os
import sys
import urllib.request

FILE = os.path.join("data", "fins.json")
TV = "https://scanner.tradingview.com/america/scan"
DEBT_YEARS, BANK_ROE, NO_SALES = 3, .10, 1e6
TTM_DAYS, FY_DAYS = 200, 500
MIN_ROWS, MIN_MARKED = 4000, .75
REIT, DEVELOPER, SHELL = "Real Estate Investment Trusts", "Real Estate Development", "Financial Conglomerates"
COLS = ["name", "sector", "industry", "fiscal_period_end_fq", "fiscal_period_end_current", "net_income_ttm", "net_income_fy",
        "net_income_yoy_growth_ttm", "net_income_yoy_growth_fy", "total_revenue_ttm", "total_revenue_fy",
        "total_revenue_yoy_growth_ttm", "total_revenue_yoy_growth_fy", "cash_f_operating_activities_ttm", "cash_f_operating_activities_fy",
        "cash_n_short_term_invest_fq", "cash_n_equivalents_fq", "total_debt_fq", "total_equity_fq"]


def mark(r, now):
    """سطر من المصدر -> {"m": g/y/r/None, ...الأرقام اللي العلامة اتبنت عليها بالمليون دولار}"""
    bank = r["sector"] == "Finance" and r["industry"] not in (REIT, DEVELOPER)
    age = lambda k: (now - r[k]) / 86400 if r[k] else 1e9
    need = ["net_income"] + ([] if bank else ["cash_f_operating_activities"])
    k = "ttm" if age("fiscal_period_end_fq") < TTM_DAYS and all(r[x + "_ttm"] is not None for x in need) else "fy"
    end = r["fiscal_period_end_fq" if k == "ttm" else "fiscal_period_end_current"]
    if k == "fy" and age("fiscal_period_end_current") > FY_DAYS:
        return {"m": None}
    ni, fy, rev, ocf = r["net_income_" + k], r["net_income_fy"], r["total_revenue_" + k], r["cash_f_operating_activities_" + k]
    grow = r[("net_income" if bank else "total_revenue") + "_yoy_growth_" + k]
    debt, eq = r["total_debt_fq"], r["total_equity_fq"]
    cash = r["cash_n_short_term_invest_fq"] if r["cash_n_short_term_invest_fq"] is not None else r["cash_n_equivalents_fq"]
    if ni is None or fy is None or (bank and r["industry"] == SHELL and not rev):     # شركة صورية مستنية اندماج: مفيش شغل يتقيّم
        return {"m": None}
    mil = lambda v: None if v is None else float("%.3g" % (v / 1e6))
    out = {"k": "b" if bank else "e" if r["industry"] == REIT else "c", "p": k, "end": dt.datetime.fromtimestamp(end, dt.timezone.utc).strftime("%Y-%m"), "ni": mil(ni)}
    if fy < 0 <= ni:
        out["fy"] = mil(fy)                     # كسبانة في آخر 12 شهر، بس آخر سنة مالية كاملة خسارة
    if grow is not None:
        out["g"] = round(grow)
    loss = ni < 0 or fy < 0
    if bank:
        if ni < 0:
            return {"m": "r", **out}
        if grow is None or not eq or eq < 0:
            return {"m": None}
        out["roe"] = round(ni / eq * 100, 1)
        return {"m": "g" if not loss and grow > 0 and ni / eq >= BANK_ROE else "y", **out}
    if ocf is None:
        return {"m": None}
    out.update(ocf=mil(ocf), cash=mil(cash), debt=mil(debt))
    if (rev or 0) < NO_SALES:
        out["nr"] = 1
        out.pop("g", None)                      # نسبة على إيراد شبه صفر مالهاش معنى
    if debt is not None:
        out["d"] = int(debt <= (eq or 0) if r["industry"] == REIT else debt <= (cash or 0) or (ocf > 0 and debt - (cash or 0) <= DEBT_YEARS * ocf))
    if loss and ocf < 0:
        return {"m": "r", **out}
    if debt is None or (grow is None and "nr" not in out):
        return {"m": None}
    return {"m": "g" if not loss and ocf > 0 and "g" in out and grow > 0 and out["d"] else "y", **out}


def fetch():
    q = {"filter": [{"left": "exchange", "operation": "in_range", "right": ["NASDAQ", "NYSE", "AMEX"]}, {"left": "type", "operation": "in_range", "right": ["stock", "dr"]}],
         "options": {"lang": "en"}, "columns": COLS, "sort": {"sortBy": "name", "sortOrder": "asc"}, "range": [0, 9000]}
    req = urllib.request.Request(TV, data=json.dumps(q).encode(), headers={"User-Agent": "Mozilla/5.0", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return [dict(zip(COLS, x["d"])) for x in json.load(r)["data"]]


def build(rows, now):
    us = {r["name"]: {a: b for a, b in mark(r, now).items() if b is not None or a == "m"} for r in rows}
    seen = sum(e["m"] is not None for e in us.values())
    if len(us) < MIN_ROWS or seen < MIN_MARKED * len(us):
        raise RuntimeError("only %d of %d stocks marked; the old file stays" % (seen, len(us)))
    return us


def main():
    now = dt.datetime.now(dt.timezone.utc)
    try:
        us = build(fetch(), now.timestamp())
    except (RuntimeError, OSError) as e:
        sys.exit(str(e))
    with open(FILE, "w", encoding="utf-8") as f:      # سطر لكل سهم: التغيير اليومي في الريبو بيبقى صغير
        f.write('{"at":"%s","us":{\n' % now.strftime("%Y-%m-%dT%H:%M:%SZ"))
        f.write(",\n".join(json.dumps(t) + ":" + json.dumps(e, separators=(",", ":")) for t, e in sorted(us.items())))
        f.write("\n}}\n")
    print("fins:", {m: sum(e["m"] == m for e in us.values()) for m in ("g", "y", "r", None)})


if __name__ == "__main__":
    main()
