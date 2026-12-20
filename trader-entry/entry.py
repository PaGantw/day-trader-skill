"""trader-entry: judge a setup bar by bar, only on closed 1h bars.

    python3 entry.py check SOLUSDT                  # 等待 / 觸發 / 作廢 -> trader/signal.json
    python3 entry.py check SOLUSDT --setup breakout
    python3 entry.py watch SOLUSDT --every 60       # re-check after every 1h close until it fires or dies
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import trader_lib as T  # noqa: E402

STATE_ZH = {"triggered": "觸發", "waiting": "等待", "expired": "作廢", "nodata": T.NODATA}


def watch_hit(symbol):
    wl = T.load_json(T.tpath("watchlist.json"), {}) or {}
    for h in wl.get("all", wl.get("hits", [])):
        if h.get("symbol") == symbol:
            return h, wl
    return None, wl


def judge(m, setup, cfg, armed_at=None, want_dir=None):
    """Look at the last closed 1h bar. Returns the signal dict (state in STATE_ZH)."""
    i = len(m.h1) - 1
    sig = m.at(i, setup)
    out = {"setup": setup, "setup_zh": T.SETUP_ZH[setup], "direction": sig["direction"],
           "bar_close": m.h1[i]["T"], "bar_close_local": T.fmt(m.h1[i]["T"]), "close": sig["close"],
           "level": sig["level"], "suggested_stop": sig["stop"], "atr1h": sig["atr1h"],
           "reasons": list(sig["reasons"]), "raw_state": sig["state"]}
    if want_dir and sig["direction"] and sig["direction"] != want_dir:
        out["state"] = "expired"
        out["reasons"].insert(0, "方向已從%s變成%s" % (T.DIR_ZH[want_dir], T.DIR_ZH[sig["direction"]]))
        return out
    if sig["state"] == "nodata":
        out["state"] = "nodata"
        return out
    if sig["state"] == "invalid":
        out["state"] = "expired"
        return out
    if sig["state"] == "trigger":
        out["state"] = "triggered"
        out["trigger_close"] = sig["close"]
        return out
    # not firing on this bar: did it fire earlier since it was armed?
    start = armed_at or (m.h1[i]["T"] - cfg["expiry_bars"][setup] * T.H1)
    for j in range(i - 1, 30, -1):
        if m.h1[j]["T"] < start:
            break
        prev = m.at(j, setup)
        if prev["state"] == "trigger" and (not want_dir or prev["direction"] == want_dir):
            run = (sig["close"] - prev["close"]) * (1 if prev["direction"] == "long" else -1)
            a1 = sig["atr1h"] or 1
            if run > cfg["chase_atr"] * a1:
                out["state"] = "expired"
                out["reasons"].insert(0, "%s 已觸發（收 %s），現在已走 %.2f ATR，錯過不追" % (
                    T.fmt(prev["time"]), T.fmt_price(prev["close"]), run / a1))
                return out
            out["state"] = "triggered"
            out["trigger_close"] = prev["close"]
            out["bar_close"], out["bar_close_local"] = prev["time"], T.fmt(prev["time"])
            out["level"], out["suggested_stop"] = prev["level"], prev["stop"]
            out["reasons"].insert(0, "%s 已觸發，價格仍在觸發價 %.2f ATR 內" % (T.fmt(prev["time"]), run / a1))
            return out
    if armed_at and (m.h1[i]["T"] - armed_at) > cfg["expiry_bars"][setup] * T.H1:
        out["state"] = "expired"
        out["reasons"].insert(0, "掃描後已過 %d 根 1h 未觸發，逾時作廢" % cfg["expiry_bars"][setup])
        return out
    out["state"] = "waiting"
    return out


def check(client, cfg, now, symbol, setup=None):
    hit, wl = watch_hit(symbol)
    armed_at = wl.get("as_of") if hit else None
    want_dir = hit.get("direction") if hit else None
    m, meta = T.build_market(client, symbol, now, cfg)
    if len(m.h1) < 60:
        raise T.DataError("%s：%s 1h K 線不足" % (T.NODATA, symbol))
    if not setup or setup == "auto":
        if hit:
            setup = hit["setup"]
        else:
            best, _ = m.best(len(m.h1) - 1)
            setup = best["setup"]
    sig = judge(m, setup, cfg, armed_at, want_dir if setup == (hit or {}).get("setup") else None)
    last = m.h1[-1]
    sig.update({"symbol": symbol, "state_zh": STATE_ZH[sig["state"]], "as_of": now, "as_of_local": T.fmt(now),
                "next_close_local": T.fmt(last["T"] + T.H1), "data_age_min": round((now - last["T"]) / 60000.0, 1),
                "source": meta["source"], "notes": meta["notes"]})
    if (now - last["T"]) > cfg["max_data_age_bars"] * T.H1:
        sig["state"], sig["state_zh"] = "nodata", T.NODATA
        sig["reasons"].insert(0, "最後一根已收盤 K 線是 %s，超過 %d 根沒有更新" % (T.fmt(last["T"]), cfg["max_data_age_bars"]))
    return sig


def show(sig):
    d = T.DIR_ZH.get(sig["direction"], "")
    print("%s %s %s：%s" % (sig["symbol"], sig["setup_zh"], d, sig["state_zh"]))
    for r in sig["reasons"]:
        print("  · " + r)
    if sig["state"] == "triggered":
        print("  觸發收盤價 %s，建議止損 %s（交給 trader-exit 定案）" % (
            T.fmt_price(sig["trigger_close"]), T.fmt_price(sig["suggested_stop"])))
    elif sig["state"] == "waiting":
        print("  觸發價位 %s；下一根 1h 於 %s 收盤後再判斷" % (T.fmt_price(sig["level"]), sig["next_close_local"]))
    print("  資料：%s 收盤的 1h K 線（%s）；只用已收盤 K 線，正在走的那根不算。" % (sig["bar_close_local"], sig["source"]))


def main(argv=None):
    p = T.make_parser("逐根 K 線判斷 等待／觸發／作廢")
    p.add_argument("cmd", choices=["check", "watch"])
    p.add_argument("symbol")
    p.add_argument("--setup", default="auto", choices=["auto"] + list(T.SETUPS))
    p.add_argument("--every", type=int, default=60, help="watch：幾秒檢查一次")
    p.add_argument("--max-hours", type=float, default=12, help="watch：最多看幾小時")
    T.add_common_args(p)
    a = p.parse_args(argv)
    cfg = T.load_config(a.config)
    client = T.client_from(a)
    sym = a.symbol.upper()
    deadline = time.time() + a.max_hours * 3600
    last_bar = None
    while True:
        now = T.now_ms(a.now)
        try:
            sig = check(client, cfg, now, sym, a.setup)
        except T.DataError as e:
            print(str(e))
            return 1
        if sig["bar_close"] != last_bar or a.cmd == "check":
            if not a.no_write:
                T.save_json(T.tpath("signal.json"), sig)
            if a.json:
                print(T.json.dumps(sig, ensure_ascii=False, indent=1))
            else:
                show(sig)
            last_bar = sig["bar_close"]
        if a.cmd == "check" or sig["state"] != "waiting" or a.offline or a.now or time.time() > deadline:
            break
        time.sleep(max(5, a.every))
    return {"triggered": 0, "waiting": 3, "expired": 2}.get(sig["state"], 1)


if __name__ == "__main__":
    sys.exit(main())
