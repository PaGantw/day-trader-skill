"""trader-timemachine: replay the same rule on history, and simulate the plan 10,000 times.

    python3 timemachine.py run                       # symbol/setup/direction from trader/plan.json
    python3 timemachine.py run --symbol SOLUSDT --setup pullback --days 60
    python3 timemachine.py run --paths 10000 --seed 7 --write
    python3 timemachine.py run --oos 30              # last 30% of the window kept as out-of-sample check
"""

import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import trader_lib as T  # noqa: E402


def plan_exit(sig, cfg):
    """Same stop/target rule as trader-exit (structure stop, ATR fallback)."""
    d = sig["direction"]
    sgn = 1 if d == "long" else -1
    entry, a1 = sig["close"], sig["atr1h"] or 0
    stop = sig["stop"]
    if stop is None or (entry - stop) * sgn <= 0 or (a1 and not (0.5 * a1 <= abs(entry - stop) <= 3 * a1)):
        stop = entry - sgn * cfg["stop_atr_mult"] * a1
    risk = abs(entry - stop)
    return entry, stop, entry + sgn * cfg["target_r"] * risk, risk


def simulate(h1, i, d, entry, stop, target, bars, cfg, funding=None):
    """Walk bars after i. Stop wins a bar that touches both. Returns trade dict in R."""
    sgn = 1 if d == "long" else -1
    risk = abs(entry - stop)
    cost = cfg["taker_fee"] + cfg["slippage"]
    exit_px, reason, j = None, None, i
    for j in range(i + 1, min(len(h1), i + 1 + bars)):
        b = h1[j]
        hit_stop = b["l"] <= stop if d == "long" else b["h"] >= stop
        hit_tgt = b["h"] >= target if d == "long" else b["l"] <= target
        if hit_stop:
            gap = (b["o"] < stop) if d == "long" else (b["o"] > stop)
            exit_px, reason = (b["o"] if gap else stop), "stop"
            break
        if hit_tgt:
            exit_px, reason = target, "target"
            break
    if exit_px is None:
        if j - i < bars and j == len(h1) - 1:
            return None  # ran out of data, still open
        exit_px, reason = h1[j]["c"], "time"
    gross = (exit_px - entry) * sgn
    fees = (entry + exit_px) * cost
    fund = 0.0
    if funding:
        t0, t1 = h1[i]["T"], h1[j]["T"]
        for ft, rate in funding:
            if t0 < ft <= t1:
                fund += rate * entry * sgn  # longs pay positive funding, shorts receive
    r = (gross - fees - fund) / risk
    return {"open": h1[i]["T"], "close": h1[j]["T"], "entry": entry, "exit": exit_px, "reason": reason,
            "r": r, "fees_r": fees / risk, "funding_r": fund / risk, "bars": j - i}


def replay(m, setup, direction, cfg, start_idx=60):
    trades, i, n = [], max(start_idx, 60), len(m.h1)
    while i < n - 1:
        sig = m.at(i, setup)
        if sig["state"] == "trigger" and (direction is None or sig["direction"] == direction):
            entry, stop, target, risk = plan_exit(sig, cfg)
            sgn = 1 if sig["direction"] == "long" else -1
            entry_fill = entry * (1 + sgn * cfg["slippage"])
            t = simulate(m.h1, i, sig["direction"], entry_fill, stop, target, cfg["time_stop_bars"], cfg, m.funding)
            if t is None:
                break
            t["direction"] = sig["direction"]
            trades.append(t)
            i = i + t["bars"] + 1  # one trade at a time
            continue
        i += 1
    return trades


def stats(trades, cfg):
    n = len(trades)
    if not n:
        return {"n": 0}
    rs = [t["r"] for t in trades]
    wins = [r for r in rs if r > 0]
    losses = [r for r in rs if r <= 0]
    streak = worst = 0
    eq = peak = dd = 0.0
    for r in rs:
        streak = streak + 1 if r <= 0 else 0
        worst = max(worst, streak)
        eq += r
        peak = max(peak, eq)
        dd = min(dd, eq - peak)
    avg_w = sum(wins) / len(wins) if wins else 0.0
    avg_l = sum(losses) / len(losses) if losses else 0.0
    gl = -sum(losses)
    reasons = {}
    for t in trades:
        reasons[t["reason"]] = reasons.get(t["reason"], 0) + 1
    return {"n": n, "win_rate": len(wins) / float(n), "avg_win_r": avg_w, "avg_loss_r": avg_l,
            "payoff": (avg_w / -avg_l) if avg_l < 0 else None, "expectancy_r": sum(rs) / n,
            "profit_factor": (sum(wins) / gl) if gl > 0 else None, "max_losing_streak": worst,
            "max_drawdown_r": dd, "total_r": sum(rs), "exits": reasons,
            "total_usdt": sum(rs) * cfg["risk_per_trade_usdt"],
            "fees_r": sum(t["fees_r"] for t in trades) / n, "funding_r": sum(t["funding_r"] for t in trades) / n}


def split_oos(trades, split_t):
    """Trades opened before split_t are in-sample, the rest out-of-sample."""
    return [t for t in trades if t["open"] < split_t], [t for t in trades if t["open"] >= split_t]


def stability(ins, oos):
    """Plain verdict comparing in-sample and out-of-sample expectancy (walk-forward idea, agiprolabs, MIT)."""
    if not oos["n"] or oos["n"] < 5 or not ins["n"] or ins["n"] < 5:
        return "unknown", "樣本內 %d 筆、樣本外 %d 筆，任一段少於 5 筆，無法判斷穩定度" % (ins["n"], oos["n"])
    a, b = ins["expectancy_r"], oos["expectancy_r"]
    if a > 0.05 and b < 0:
        return "overfit", "樣本內 %+.2fR、樣本外 %+.2fR：樣本外轉負，可能過度擬合或行情已改變" % (a, b)
    if abs(a - b) > 0.3:
        return "unstable", "樣本內 %+.2fR、樣本外 %+.2fR：前後差 %.2fR，結果不穩定" % (a, b, abs(a - b))
    return "stable", "樣本內 %+.2fR、樣本外 %+.2fR：前後一致" % (a, b)


REGIME_TAG = {"with": "順大盤", "against": "逆大盤", "unclear": "大盤不明"}


def tag_regimes(trades, btc):
    """Label each trade by BTC's trend when it opened (daily close vs EMA50 and 4h EMA20/50 agree)."""
    for t in trades:
        d, _ = btc.trend_at(t["open"])
        t["regime"] = "unclear" if d is None else ("with" if d == t["direction"] else "against")
    return trades


def by_regime(trades, cfg):
    out = {}
    for k in REGIME_TAG:
        sub = [t for t in trades if t.get("regime") == k]
        if sub:
            out[k] = stats(sub, cfg)
    return out


def sample_note(n):
    if n < 10:
        return "樣本太少（%d 筆），不能下結論" % n
    if n < 30:
        return "樣本偏少（%d 筆，少於 30），結果只能參考" % n
    return "樣本 %d 筆" % n


def monte_carlo(h1, plan, cfg, paths=10000, seed=7, lookback=500):
    """Bootstrap the next bars from the symbol's own recent 1h bars (shape relative to open)."""
    src = h1[-lookback:]
    shapes = [(b["h"] / b["o"], b["l"] / b["o"], b["c"] / b["o"]) for b in src if b["o"] > 0]
    rng = random.Random(seed)
    d, e, s, tg = plan["direction"], plan["entry"], plan["stop"], plan["target"]
    bars = plan.get("time_stop_bars") or cfg["time_stop_bars"]
    out = {"target": 0, "stop": 0, "time": 0}
    rsum = 0.0
    for _ in range(paths):
        px = e
        res = None
        for _k in range(bars):
            hr, lr, cr = shapes[rng.randrange(len(shapes))]
            hi, lo, cl = px * hr, px * lr, px * cr
            if (d == "long" and lo <= s) or (d == "short" and hi >= s):
                res = "stop"
                rsum -= 1
                break
            if (d == "long" and hi >= tg) or (d == "short" and lo <= tg):
                res = "target"
                rsum += abs(tg - e) / abs(e - s)
                break
            px = cl
        if res is None:
            res = "time"
            rsum += T.r_multiple(d, e, s, px)
        out[res] += 1
    return {"paths": paths, "seed": seed, "bars": bars, "lookback_bars": len(shapes),
            "target_pct": out["target"] / float(paths), "stop_pct": out["stop"] / float(paths),
            "time_pct": out["time"] / float(paths), "avg_r_before_costs": rsum / paths}


def lock_risk(trades, cfg, balance, k=10, paths=10000, seed=7):
    """Chance the next k trades push the balance under the lock line, resampling past results."""
    if not trades:
        return None
    rng = random.Random(seed)
    cushion = balance - cfg["min_balance_usdt"]
    risk = cfg["risk_per_trade_usdt"]
    hit = 0
    for _ in range(paths):
        eq = 0.0
        for _k in range(k):
            eq += trades[rng.randrange(len(trades))]["r"] * risk
            if eq < -cushion:
                hit += 1
                break
    return {"trades": k, "cushion_usdt": cushion, "prob": hit / float(paths),
            "losses_to_lock": int(cushion // risk) + 1 if cushion >= 0 else 0}


def main(argv=None):
    p = T.make_parser("歷史重播與模擬")
    p.add_argument("cmd", nargs="?", default="run", choices=["run"])
    p.add_argument("--symbol")
    p.add_argument("--setup", choices=list(T.SETUPS))
    p.add_argument("--direction", choices=["long", "short", "both"])
    p.add_argument("--days", type=int, default=60, help="重播幾天的 1h K 線（最多約 400）")
    p.add_argument("--paths", type=int, default=10000)
    p.add_argument("--seed", type=int, default=7)
    p.add_argument("--oos", type=int, help="最後幾 %% 的期間留作樣本外驗證（預設 30，0 = 不分）")
    p.add_argument("--write", action="store_true", help="寫 trader/state/timemachine.json")
    T.add_common_args(p, write=False)
    a = p.parse_args(argv)
    cfg = T.load_config(a.config)
    client = T.client_from(a)
    now = T.now_ms(a.now)
    plan = T.load_json(T.tpath("plan.json")) or {}
    sym = (a.symbol or plan.get("symbol") or "").upper()
    setup = a.setup or plan.get("setup")
    if not sym or not setup:
        print("要給 --symbol 和 --setup，或先跑 trader-exit 產生 trader/plan.json")
        return 1
    direction = None if a.direction == "both" else (a.direction or plan.get("direction"))
    days = max(10, min(a.days, 400))
    try:
        m, meta = T.build_market(client, sym, now, cfg, h1_limit=days * 24 + 60,
                                 h4_limit=days * 6 + 60, d1_limit=days + 60, derivs=False)
        rows = client.get("/futures/data/openInterestHist", {"symbol": sym, "period": "1h", "limit": 500, "endTime": now})
        m.oi = T.series(rows, "sumOpenInterest")
        frows = client.get("/fapi/v1/fundingRate", {"symbol": sym, "limit": 1000, "endTime": now})
        m.funding = T.series(frows, "fundingRate", "fundingTime")
    except T.DataError as e:
        print(str(e))
        return 1
    start = max(60, len(m.h1) - days * 24)
    trades = replay(m, setup, direction, cfg, start)
    st = stats(trades, cfg)
    oos_pct = cfg["oos_pct"] if a.oos is None else a.oos
    oos_pct = max(0, min(int(oos_pct), 50))
    oos = None
    if oos_pct and len(m.h1) - start > 10:
        k = start + int((len(m.h1) - start) * (100 - oos_pct) / 100.0)
        ins, outs = split_oos(trades, m.h1[k]["T"])
        sti, sto = stats(ins, cfg), stats(outs, cfg)
        code, note = stability(sti, sto)
        oos = {"pct": oos_pct, "split_local": T.fmt(m.h1[k]["T"]), "in_sample": sti, "out_of_sample": sto,
               "verdict": code, "note": note}
    regimes, regime_note = None, None
    if trades:
        try:
            if sym == "BTCUSDT":
                btc = m
            else:
                btc, _ = T.build_market(client, "BTCUSDT", now, cfg, h1_limit=1, h4_limit=days * 6 + 60,
                                        d1_limit=days + 60, derivs=False)
            regimes = by_regime(tag_regimes(trades, btc), cfg)
        except T.DataError as e:
            regime_note = "BTC K 線%s，無法按大盤分組（%s）" % (T.NODATA, str(e)[:60])
    acct = T.account(cfg)
    res = {"symbol": sym, "setup": setup, "direction": direction, "as_of": now, "as_of_local": T.fmt(now),
           "from_local": T.fmt(m.h1[start]["T"]), "to_local": T.fmt(m.h1[-1]["T"]), "bars": len(m.h1) - start,
           "source": meta["source"], "costs": {"taker_fee": cfg["taker_fee"], "slippage": cfg["slippage"],
                                                "funding": "Binance /fapi/v1/fundingRate 實際費率"},
           "stats": st, "sample_note": sample_note(st["n"]), "trades": trades, "oos": oos,
           "by_regime": regimes, "regime_note": regime_note,
           "lock_risk": lock_risk(trades, cfg, acct["balance"]) if trades else None}
    if setup == "divergence":
        res["oi_note"] = "Binance 的 OI 歷史只保留約 30 天，背離型態最多只能重播這段"
    if plan.get("symbol") == sym and plan.get("entry"):
        res["monte_carlo"] = monte_carlo(m.h1, plan, cfg, a.paths, a.seed)
    if a.write:
        T.save_json(T.tpath("state", "timemachine.json"), res)
    if a.json:
        print(T.json.dumps(res, ensure_ascii=False, indent=1))
        return 0
    show(res, cfg)
    return 0


def show(res, cfg):
    st = res["stats"]
    d = T.DIR_ZH.get(res["direction"], "多空都算")
    print("%s %s %s 歷史重播：%s → %s（%d 根 1h）" % (
        res["symbol"], T.SETUP_ZH[res["setup"]], d, res["from_local"], res["to_local"], res["bars"]))
    print("結論先講：" + verdict(res))
    if st["n"]:
        print("  觸發 %d 次｜勝率 %s｜盈虧比 %s｜每筆期望 %+.2fR（約 %+.2f U）" % (
            st["n"], T.pct(st["win_rate"], 1), "%.2f" % st["payoff"] if st["payoff"] else "—",
            st["expectancy_r"], st["expectancy_r"] * cfg["risk_per_trade_usdt"]))
        print("  最大連虧 %d 筆｜最大回撤 %.1fR｜合計 %+.1fR（約 %+.1f U）" % (
            st["max_losing_streak"], st["max_drawdown_r"], st["total_r"], st["total_usdt"]))
        print("  出場：止盈 %d、止損 %d、時間止損 %d｜平均手續費+滑點 %.2fR、資金費 %.2fR" % (
            st["exits"].get("target", 0), st["exits"].get("stop", 0), st["exits"].get("time", 0),
            st["fees_r"], st["funding_r"]))
    print("  " + res["sample_note"])
    oos = res.get("oos")
    if oos and st["n"]:
        print("  樣本外驗證（最後 %d%%，%s 之後）：%s" % (oos["pct"], oos["split_local"], oos["note"]))
    rg = res.get("by_regime")
    if rg:
        parts = []
        for k, name in REGIME_TAG.items():
            g = rg.get(k)
            if g:
                parts.append("%s %d 筆 勝率 %s 每筆 %+.2fR" % (name, g["n"], T.pct(g["win_rate"], 0), g["expectancy_r"]))
        print("  按大盤（進場時 BTC 日線＋4h 趨勢）：" + "｜".join(parts))
        if any(g["n"] < 10 for g in rg.values()):
            print("    分組後每組樣本更少，少於 10 筆的組別只能參考")
    if res.get("regime_note"):
        print("  注意：" + res["regime_note"])
    lr = res.get("lock_risk")
    if lr:
        print("  本金停一週線：離 %.0fU 還有 %.1f U，約連虧 %d 筆就會碰到；照這段歷史，接下來 %d 筆碰到的機率 %s" % (
            cfg["min_balance_usdt"], lr["cushion_usdt"], lr["losses_to_lock"], lr["trades"], T.pct(lr["prob"], 1)))
    mc = res.get("monte_carlo")
    if mc:
        print()
        print("目前計畫模擬 %d 次（種子 %d，用最近 %d 根 1h K 線重抽，%d 根內）：" % (
            mc["paths"], mc["seed"], mc["lookback_bars"], mc["bars"]))
        print("  先到止盈 %s｜先到止損 %s｜時間止損 %s｜平均 %+.2fR（未扣成本）" % (
            T.pct(mc["target_pct"], 1), T.pct(mc["stop_pct"], 1), T.pct(mc["time_pct"], 1), mc["avg_r_before_costs"]))
    if res.get("oi_note"):
        print("  注意：" + res["oi_note"])
    print("模擬不是預測：歷史沒出現過的消息、插針、交易所事件都不在裡面。")


def verdict(res):
    st = res["stats"]
    if not st["n"]:
        return "這段期間規則一次都沒觸發，沒有可參考的歷史。"
    if st["n"] < 10:
        return "樣本太少（%d 筆），看不出優勢，不要把這當成證據。" % st["n"]
    e = st["expectancy_r"]
    if e > 0.15:
        tone = "扣掉手續費、滑點、資金費後仍為正"
    elif e > -0.05:
        tone = "扣完成本後接近打平，等同擲硬幣"
    else:
        tone = "扣完成本後為負，這段歷史不支持這個規則"
    tail = "；樣本少於 30 筆" if st["n"] < 30 else ""
    if (res.get("oos") or {}).get("verdict") == "overfit":
        tail += "；但樣本外轉負，不要只看整段結果"
    return "%s（每筆 %+.2fR）%s。" % (tone, e, tail)


if __name__ == "__main__":
    sys.exit(main())
