"""trader-derivs: funding, open interest, long/short ratios, and the 5-point checklist.

    python3 derivs.py                    # symbol + direction from trader/signal.json
    python3 derivs.py SOLUSDT --direction long
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import trader_lib as T  # noqa: E402

MARK = {True: "✓", False: "✗", None: "？"}


def _hist(client, path, symbol, now, key, notes, tkey="timestamp", limit=48):
    try:
        rows = client.get(path, {"symbol": symbol, "period": "1h", "limit": limit, "endTime": now})
        return T.series(rows, key, tkey)
    except T.DataError as e:
        notes.append(str(e))
        return []


def gather(client, symbol, now, cfg):
    notes = []
    d = {"symbol": symbol, "as_of": now, "as_of_local": T.fmt(now), "items": {}}

    def item(name, value, ts, src, note=None):
        d["items"][name] = {"value": value, "time": ts, "time_local": T.fmt(ts) if ts else T.NODATA,
                            "source": client.source(src), "note": note}

    try:
        p = client.get("/fapi/v1/premiumIndex", {"symbol": symbol})
        item("mark_price", float(p["markPrice"]), int(p["time"]), "/fapi/v1/premiumIndex")
        item("funding_rate", float(p["lastFundingRate"]), int(p["time"]), "/fapi/v1/premiumIndex",
             "下次結算 %s" % T.fmt(int(p["nextFundingTime"])))
    except (T.DataError, KeyError, ValueError) as e:
        notes.append("premiumIndex：%s" % e)
    try:
        rows = client.get("/fapi/v1/fundingRate", {"symbol": symbol, "limit": 3, "endTime": now})
        if rows:
            last = rows[-1]
            item("funding_settled", float(last["fundingRate"]), int(last["fundingTime"]), "/fapi/v1/fundingRate")
    except T.DataError as e:
        notes.append(str(e))
    try:
        o = client.get("/fapi/v1/openInterest", {"symbol": symbol})
        item("open_interest", float(o["openInterest"]), int(o["time"]), "/fapi/v1/openInterest")
    except (T.DataError, KeyError, ValueError) as e:
        notes.append("openInterest：%s" % e)
    oi = _hist(client, "/futures/data/openInterestHist", symbol, now, "sumOpenInterest", notes)
    for h in (4, 12):
        a, b = T.value_at(oi, now), T.value_at(oi, now - h * T.H1)
        if a and b and b[1] and now - a[0] <= 2 * T.H1:
            item("oi_change_%dh" % h, a[1] / b[1] - 1, a[0], "/futures/data/openInterestHist")
    for name, path, key in (("top_position_ratio", "/futures/data/topLongShortPositionRatio", "longShortRatio"),
                            ("account_ratio", "/futures/data/globalLongShortAccountRatio", "longShortRatio"),
                            ("taker_buy_sell", "/futures/data/takerlongshortRatio", "buySellRatio")):
        ser = _hist(client, path, symbol, now, key, notes)
        v = T.value_at(ser, now)
        if v and now - v[0] <= 2 * T.H1:
            item(name, v[1], v[0], path)
    # contradiction: live OI vs the hourly history
    oi_now, oi_last = d["items"].get("open_interest"), T.value_at(oi, now)
    if oi_now and oi_last and oi_last[1] and abs(oi_now["value"] / oi_last[1] - 1) > 0.10:
        d["oi_conflict"] = "即時 OI %s 與 1h 歷史 %s 差超過 10%%" % (T.money(oi_now["value"]), T.money(oi_last[1]))
    d["not_available"] = {
        "liquidations": "爆倉：Binance 公開 REST 已不提供歷史爆倉單（只有 WebSocket 即時流），" + T.NODATA,
        "etf_flows": "ETF 流向：不在 Binance 公開接口內，" + T.NODATA,
    }
    d["notes"] = notes
    return d


def checklist(d, direction, setup, signal, trend, cfg):
    it = d["items"]
    fr = it.get("funding_rate", it.get("funding_settled"))
    fr = fr["value"] if fr else None
    res = []

    # 1 trend
    if trend is None or trend.get("day") is None:
        res.append((None, "趨勢一致", "日線／4h K 線" + T.NODATA))
    else:
        ok = trend["day"] == direction and trend["h4"] == direction
        res.append((ok, "趨勢一致", "日線%s、4h%s，這筆%s" % (
            T.DIR_ZH[trend["day"]], T.DIR_ZH[trend["h4"]], T.DIR_ZH[direction])))
    # 2 trigger on a closed bar
    if not signal or signal.get("symbol") != d["symbol"]:
        res.append((None, "型態觸發", "沒有這檔的 trader/signal.json，先跑 trader-entry"))
    else:
        ok = signal.get("state") == "triggered" and signal.get("direction") == direction
        res.append((ok, "型態觸發", "%s %s（%s 收盤）" % (
            signal.get("setup_zh", ""), signal.get("state_zh", ""), signal.get("bar_close_local", ""))))
    # 3 funding not crowded on our side
    if fr is None:
        res.append((None, "資金費率不擁擠", "資金費率" + T.NODATA))
    else:
        paid = fr if direction == "long" else -fr
        res.append((paid <= cfg["funding_crowded"], "資金費率不擁擠", "費率 %s；%s方每 8h 付 %s（上限 %s）" % (
            T.pct(fr, 4), T.DIR_ZH[direction], T.pct(max(paid, 0), 4), T.pct(cfg["funding_crowded"], 4))))
    # 4 open interest confirms
    oi4, oi12 = it.get("oi_change_4h"), it.get("oi_change_12h")
    if d.get("oi_conflict"):
        res.append((None, "未平倉量確認", "資料互相矛盾：" + d["oi_conflict"]))
    elif setup == "breakout":
        res.append((None, "未平倉量確認", "OI 4h " + T.NODATA) if not oi4 else
                   (oi4["value"] > 0, "未平倉量確認", "突破時 OI 4h %s（要 > 0，新資金進場）" % T.pct(oi4["value"], 1, True)))
    elif setup == "divergence":
        res.append((None, "未平倉量確認", "OI 12h " + T.NODATA) if not oi12 else
                   (oi12["value"] < 0, "未平倉量確認", "背離時 OI 12h %s（要 < 0，舊部位撤退）" % T.pct(oi12["value"], 1, True)))
    else:
        lim = cfg["oi_spike_pct"] / 100.0
        res.append((None, "未平倉量確認", "OI 4h " + T.NODATA) if not oi4 else
                   (abs(oi4["value"]) <= lim, "未平倉量確認", "回踩時 OI 4h %s（要在 ±%s 內，沒有暴增）" % (
                       T.pct(oi4["value"], 1, True), T.pct(lim, 0))))
    # 5 top traders not crowded
    r = it.get("top_position_ratio")
    if not r:
        res.append((None, "多空比不擁擠", "大戶持倉多空比" + T.NODATA))
    elif direction == "long":
        res.append((r["value"] <= cfg["ls_long_max"], "多空比不擁擠", "大戶持倉多空比 %.2f（做多要 ≤ %.1f）" % (r["value"], cfg["ls_long_max"])))
    else:
        res.append((r["value"] >= cfg["ls_short_min"], "多空比不擁擠", "大戶持倉多空比 %.2f（做空要 ≥ %.1f）" % (r["value"], cfg["ls_short_min"])))
    return [{"n": n, "name": name, "result": MARK[ok], "ok": ok, "detail": det} for n, (ok, name, det) in enumerate(res, 1)]


def run(client, cfg, now, symbol, direction=None, setup=None):
    sig = T.load_json(T.tpath("signal.json"))
    if sig and sig.get("symbol") == symbol:
        direction = direction or sig.get("direction")
        setup = setup or sig.get("setup")
    if direction not in ("long", "short"):
        raise T.DataError("不知道方向：先跑 trader-entry，或加 --direction long|short")
    d = gather(client, symbol, now, cfg)
    trend = None
    try:
        m, _ = T.build_market(client, symbol, now, cfg, h1_limit=60, derivs=False)
        _, trend = m.trend(len(m.h1) - 1)
    except T.DataError as e:
        d["notes"].append(str(e))
    checks = checklist(d, direction, setup or "pullback", sig, trend, cfg)
    yes = sum(1 for c in checks if c["ok"] is True)
    unknown = sum(1 for c in checks if c["ok"] is None)
    d.update({"direction": direction, "setup": setup, "checks": checks, "score": yes, "unknown": unknown,
              "need": cfg["min_checks"], "pass": yes >= cfg["min_checks"]})
    return d


def show(d):
    verdict = "可進場" if d["pass"] else "不可進場"
    print("%s %s 五項檢查：%d/5 ✓（要 %d）→ %s%s" % (
        d["symbol"], T.DIR_ZH[d["direction"]], d["score"], d["need"], verdict,
        "；%d 項資料不足不計分" % d["unknown"] if d["unknown"] else ""))
    for c in d["checks"]:
        print("  %s %d. %s：%s" % (c["result"], c["n"], c["name"], c["detail"]))
    print()
    print("參考（不計分）：")
    it = d["items"]
    for k, label in (("account_ratio", "散戶帳戶多空比"), ("taker_buy_sell", "主動買賣比")):
        if k in it:
            print("  %s %.2f（%s）" % (label, it[k]["value"], it[k]["time_local"]))
    for v in d["not_available"].values():
        print("  " + v)
    print()
    print("資料時間與來源：")
    for k, v in sorted(it.items()):
        print("  %-20s %s · %s" % (k, v["time_local"], v["source"]))
    for n in d["notes"]:
        print("  注意：" + n)


def main(argv=None):
    p = T.make_parser("衍生品數據與五項檢查表")
    p.add_argument("symbol", nargs="?")
    p.add_argument("--direction", choices=["long", "short"])
    p.add_argument("--setup", choices=list(T.SETUPS))
    T.add_common_args(p)
    a = p.parse_args(argv)
    cfg = T.load_config(a.config)
    client = T.client_from(a)
    now = T.now_ms(a.now)
    sym = (a.symbol or (T.load_json(T.tpath("signal.json"), {}) or {}).get("symbol") or "").upper()
    if not sym:
        print("要給幣種，或先跑 trader-entry 產生 trader/signal.json")
        return 1
    try:
        d = run(client, cfg, now, sym, a.direction, a.setup)
    except T.DataError as e:
        print(str(e))
        return 1
    if not a.no_write:
        T.save_json(T.tpath("derivs.json"), d)
    if a.json:
        print(T.json.dumps(d, ensure_ascii=False, indent=1))
    else:
        show(d)
    return 0 if d["pass"] else 2


if __name__ == "__main__":
    sys.exit(main())
