"""trader-scanner: scan every Binance USDT perpetual, list the best 5 setups.

    python3 scan.py universe             # liquidity filter -> trader/universe.json
    python3 scan.py scan                 # 3 setups on 1d/4h/1h -> trader/watchlist.json
    python3 scan.py scan --symbols SOLUSDT,XRPUSDT
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import trader_lib as T  # noqa: E402

STATE_ZH = {"trigger": "觸發", "armed": "就緒", "none": "等待", "invalid": "作廢", "nodata": T.NODATA}


def build_universe(client, cfg, now):
    return T.liquid_universe(client, cfg, now)


def score(sig, m, i, row, rank, n, funding, cfg):
    """0..100. Higher = cleaner, more tradeable setup right now."""
    parts = []
    pts = {"trigger": 50, "armed": 30}.get(sig["state"], 0)
    parts.append(("型態%s" % STATE_ZH[sig["state"]], pts))
    d = sig["direction"]
    k = m._k(m.h4T, m.h1[i]["T"])
    a4, e50 = m.h4_atr[k], m.h4_ema50[k]
    if d and a4 and e50:
        dist = (m.h1[i]["c"] - e50) / a4 * (1 if d == "long" else -1)
        p = round(max(0.0, min(dist, 3.0)) / 3.0 * 15, 1)
        parts.append(("趨勢強度 %.1f ATR" % dist, p))
    a1 = m.h1_atr[i]
    if a1:
        ap = a1 / m.h1[i]["c"] * 100
        p = 10 if 0.4 <= ap <= 2.0 else (5 if 0.25 <= ap <= 3.0 else 0)
        parts.append(("1h 波動 %.2f%%" % ap, p))
    liq = round(10 * (1 - rank / float(max(n, 1))), 1)
    parts.append(("流動性第 %d 名" % (rank + 1), liq))
    if d and funding is not None:
        paid = funding if d == "long" else -funding
        if paid > cfg["funding_crowded"]:
            parts.append(("費率 %s 對%s擁擠" % (T.pct(funding, 4), T.DIR_ZH[d]), -10))
        elif sig["setup"] != "divergence":
            parts.append(("費率 %s 不擁擠" % T.pct(funding, 4), 5))
    if d:
        oi4 = m.oi_change(m.h1[i]["T"], 4)
        if oi4 is not None and sig["setup"] == "breakout" and oi4 > 0:
            parts.append(("OI 4h %s 跟上" % T.pct(oi4, 1, True), 5))
    total = round(max(0.0, sum(p for _, p in parts)), 1)
    return total, parts


def scan(client, cfg, now, uni, symbols=None):
    rows = {r["symbol"]: r for r in uni["symbols"]}
    if symbols:
        cands = [rows.get(s, {"symbol": s, "quote_volume": 0}) for s in symbols]
    else:
        cands = uni["symbols"][:cfg["scan_candidates"]]
    prem = {}
    try:
        for r in client.get("/fapi/v1/premiumIndex"):
            prem[r["symbol"]] = r
    except T.DataError:
        pass
    hits, failed = [], []
    last_close = None
    for rank, row in enumerate(cands):
        sym = row["symbol"]
        try:
            m, meta = T.build_market(client, sym, now, cfg)
        except T.DataError as e:
            failed.append({"symbol": sym, "why": str(e)})
            continue
        if len(m.h1) < 60:
            failed.append({"symbol": sym, "why": "1h K 線不足 60 根"})
            continue
        i = len(m.h1) - 1
        last_close = max(last_close or 0, m.h1[i]["T"])
        _, allsig = m.best(i)
        fr = float(prem[sym]["lastFundingRate"]) if sym in prem else m.funding_at(m.h1[i]["T"])
        scored = sorted(((score(sg, m, i, row, rank, len(cands), fr, cfg), sg) for sg in allsig),
                        key=lambda x: -x[0][0])
        (sc, parts), sig = scored[0]
        reasons = list(sig["reasons"]) + ["%s %+g" % (n, p) for n, p in parts]
        hits.append({"symbol": sym, "setup": sig["setup"], "setup_zh": sig["setup_zh"],
                     "direction": sig["direction"], "state": sig["state"], "state_zh": STATE_ZH[sig["state"]],
                     "score": sc, "close": sig["close"], "level": sig["level"], "stop": sig["stop"],
                     "atr1h": sig["atr1h"], "bar_close": m.h1[i]["T"], "bar_close_local": T.fmt(m.h1[i]["T"]),
                     "funding": fr, "quote_volume": row.get("quote_volume"),
                     "others": {s["setup"]: s["state"] for s in allsig if s["setup"] != sig["setup"]},
                     "reasons": reasons, "notes": meta["notes"]})
    hits.sort(key=lambda h: (-h["score"], h["symbol"]))
    return hits, failed, last_close


def print_hits(out, cfg, now, uni_info):
    sess = T.session(now, cfg)
    print("掃描完成 %s（台灣），資料到 %s 收盤的 1h K 線" % (T.fmt(now), T.fmt(out["data_until"])))
    print("全市場 %d 檔 → 流動性過濾後 %d 檔 → 掃描 %d 檔%s" % (
        uni_info["total"], uni_info["kept"], out["scanned"],
        "，%d 檔失敗" % len(out["failed"]) if out["failed"] else ""))
    if sess["thin"]:
        print("注意：%s，不追價，只用觸發價掛限價單。" % "、".join(sess["why"]))
    print()
    top = out["hits"]
    if not top:
        print("沒有符合條件的幣種。")
        return
    print(T.table([[n, h["symbol"], h["setup_zh"], T.DIR_ZH.get(h["direction"], "—"), h["state_zh"],
                    "%.0f" % h["score"], T.fmt_price(h["close"])] for n, h in enumerate(top, 1)],
                  ["排名", "幣種", "型態", "方向", "狀態", "分數", "1h 收盤"]))
    print()
    for n, h in enumerate(top, 1):
        print("%d. %s %s：%s" % (n, h["symbol"], h["setup_zh"], h["reasons"][0] if h["reasons"] else ""))
    print()
    print("來源：%s；每檔資料時間見 trader/watchlist.json。掃描結果是條件式分析，不是買賣建議。" % out["source"])


def main(argv=None):
    p = T.make_parser("Binance USDT 永續合約掃描")
    p.add_argument("cmd", nargs="?", default="scan", choices=["universe", "scan"])
    p.add_argument("--symbols", help="只掃這些，逗號分隔")
    p.add_argument("--top", type=int, help="列前幾名（預設 5）")
    p.add_argument("--fresh", action="store_true", help="重抓流動性名單")
    T.add_common_args(p)
    a = p.parse_args(argv)
    cfg = T.load_config(a.config)
    client = T.client_from(a)
    now = T.now_ms(a.now)
    try:
        uni = T.load_json(T.tpath("universe.json"))
        stale = (not uni or a.fresh or a.cmd == "universe" or abs(now - uni.get("as_of", 0)) > 12 * T.H1)
        if stale:
            uni = build_universe(client, cfg, now)
            if not a.no_write:
                T.save_json(T.tpath("universe.json"), uni)
        if a.cmd == "universe":
            if a.json:
                print(T.json.dumps(uni, ensure_ascii=False, indent=1))
                return 0
            print("流動性過濾 %s（台灣）：全市場 %d 檔，留下 %d 檔" % (T.fmt(now), uni["total"], uni["kept"]))
            for why, d in uni["dropped"].items():
                print("  剔除 %-20s %3d 檔，例：%s" % (why, d["count"], ", ".join(d["examples"])))
            print("成交額前 10：" + ", ".join(r["symbol"] for r in uni["symbols"][:10]))
            print("來源：%s" % uni["source"])
            return 0 if uni["kept"] else 1
        syms = [s.strip().upper() for s in a.symbols.split(",")] if a.symbols else None
        hits, failed, last_close = scan(client, cfg, now, uni, syms)
    except T.DataError as e:
        print(str(e))
        return 1
    top_n = a.top or cfg["scan_top"]
    out = {"mode": "scan", "as_of": now, "as_of_local": T.fmt(now), "data_until": last_close,
           "source": client.source("/fapi/v1/klines 1d/4h/1h + premiumIndex + openInterestHist + fundingRate"),
           "universe": uni["kept"], "scanned": len(hits) + len(failed), "failed": failed,
           "hits": hits[:top_n], "all": hits}
    if not a.no_write:
        T.save_json(T.tpath("watchlist.json"), out)
    if a.json:
        print(T.json.dumps(out, ensure_ascii=False, indent=1))
    else:
        print_hits(out, cfg, now, uni)
    return 0 if out["hits"] else 1


if __name__ == "__main__":
    sys.exit(main())
