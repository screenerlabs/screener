#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""يبني تقرير «قبل الفتح» و«بعد الإغلاق» لكل سوق من الأرقام اللي الفحص جمعها.
تقرير أرقام من مصدر البيانات — مفيش أي نص مولَّد أو تخمين."""
import argparse
import datetime as dt
import glob
import json
import os

import yfinance as yf

import bh_session

CAIRO = dt.timezone(dt.timedelta(hours=2))
ET = dt.timezone(dt.timedelta(hours=-5))


def load(p, default=None):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def save(p, d):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)


def spy_block():
    out = {"name": "S&P 500 (SPY)", "sym": "SPY", "close": None, "chg": None, "pre": None, "chg20": None}
    try:
        h = yf.Ticker("SPY").history(period="2mo", interval="1d", auto_adjust=False)
        if len(h) >= 2:
            c = float(h["Close"].iloc[-1]); pc = float(h["Close"].iloc[-2])
            out["close"] = round(c, 2); out["chg"] = round((c / pc - 1) * 100, 2)
            if len(h) >= 21:
                out["chg20"] = round((c / float(h["Close"].iloc[-21]) - 1) * 100, 2)
    except Exception:
        pass
    try:
        now_et = dt.datetime.now(ET)
        pre_window = dt.time(4, 0) <= now_et.time() < dt.time(9, 30)
        m = yf.Ticker("SPY").history(interval="5m", prepost=True, **bh_session.yf_span(now_et)) if pre_window else None
        if m is not None and not m.empty and out["close"]:
            out["pre"] = round((float(m["Close"].iloc[-1]) / out["close"] - 1) * 100, 2)
    except Exception:
        pass
    return out


def build(market, kind, site):
    api = os.path.join(site, "data", "api")
    if market == "EGX":
        scan = load(os.path.join(api, "egx", "scan.json"), {}) or {}
        funds = {}
        for p in glob.glob(os.path.join(api, "egx", "fund", "*.json")):
            d = load(p, {}) or {}
            funds[os.path.basename(p)[:-5]] = d
        ix = scan.get("index") or {}
        index = {"name": "EGX30", "sym": "EGX30", "close": ix.get("close"), "chg": ix.get("chg"),
                 "pre": None, "chg20": ix.get("chg1m")}
        at = scan.get("asOf") or dt.datetime.now(CAIRO).strftime("%Y-%m-%d %H:%M")
    else:
        scan = load(os.path.join(api, "scan.json"), {}) or {}
        funds = {}
        for p in glob.glob(os.path.join(api, "fund", "*.json")):
            d = load(p, {}) or {}
            funds[os.path.basename(p)[:-5]] = d
        index = spy_block()
        at = scan.get("asOf") or ""
    stocks = scan.get("stocks") or []
    up = sum(1 for s in stocks if (s.get("changePct") or 0) > 0)
    down = sum(1 for s in stocks if (s.get("changePct") or 0) < 0)

    def mover(s):
        t = s.get("ticker")
        f = funds.get(t) or {}
        d = {"t": t, "name": s.get("name"), "price": s.get("price"), "chg": s.get("changePct"),
             "value": s.get("valueTraded") if market == "EGX" else ((s.get("price") or 0) * (s.get("volume") or 0) or None),
             "vol": s.get("volume"),
             "pmH": f.get("premarketHigh"), "pmL": f.get("premarketLow")}
        w = []
        if market == "US":
            sec = f.get("sec") or {}
            if sec.get("dilution"): w.append("dilution")
            if sec.get("haltedToday"): w.append("halt")
            ne = f.get("nextEarnings")
            if ne and ne <= (dt.date.today() + dt.timedelta(days=2)).strftime("%Y-%m-%d"): w.append("earnings")
        d["warn"] = w
        nw = f.get("news") or []
        d["headline"] = (nw[0].get("title") if nw else "") or s.get("headline") or ""
        return d

    movers = [mover(s) for s in stocks]
    if kind == "post":
        movers = sorted([m for m in movers if m["chg"] is not None], key=lambda m: -m["chg"])
        movers = movers[:5] + sorted([m for m in movers if m["chg"] is not None], key=lambda m: m["chg"])[:5]
    else:
        movers = sorted([m for m in movers if m["chg"] is not None], key=lambda m: -abs(m["chg"]))[:6]

    events = []
    if market == "US":
        full = load(os.path.join(site, "data", "full.json"), {}) or {}
        today = dt.datetime.now(ET).strftime("%Y-%m-%d")
        for r in full.get("rows") or []:
            ne = (r.get("earnings") or {}).get("nextEarnings")
            if ne and ne >= today and ne <= (dt.date.today() + dt.timedelta(days=1)).strftime("%Y-%m-%d"):
                events.append({"t": r.get("t"), "what": "نتايج", "when": ne})
    src = [{"title": "Yahoo Finance", "url": "https://finance.yahoo.com/quote/SPY"}] if market == "US" else \
          [{"title": "TradingView (EGX)", "url": "https://www.tradingview.com/markets/stocks-egypt/"}]
    return {"market": market, "kind": kind, "at": at, "index": index,
            "breadth": {"n": len(stocks), "up": up, "down": down},
            "movers": movers, "events": events, "sources": src,
            "generated": dt.datetime.now(CAIRO).strftime("%Y-%m-%d %H:%M") + " القاهرة"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--site", default="site")
    ap.add_argument("--markets", default="US,EGX")
    args = ap.parse_args()
    for m in [x.strip() for x in args.markets.split(",") if x.strip()]:
        for k in ("pre", "post"):
            d = build(m, k, args.site)
            save(os.path.join(args.site, "data", "api", f"report_{k}_{m}.json"), d)
            print(f"{m} {k}: index={d['index'].get('close')} breadth={d['breadth']} movers={len(d['movers'])}")


if __name__ == "__main__":
    main()
