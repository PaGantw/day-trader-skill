"""trader-exit: set stop, target and time stop before entering; stops only move toward profit.

    python3 exit.py plan                          # from trader/signal.json -> trader/plan.json
    python3 exit.py plan --stop atr --target-r 2.5 --time-bars 8
    python3 exit.py trail --stop 271.5            # move the open position's stop (profit side only)
    python3 exit.py show
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import trader_lib as T  # noqa: E402


def make_plan(sig, cfg, rules, method="structure", target_r=None, time_bars=None, entry=None):
    d = sig["direction"]
    if d not in ("long", "short"):
        raise ValueError("訊號沒有方向")
    sgn = 1 if d == "long" else -1
    if entry is None:
        entry = sig.get("trigger_close") if sig.get("state") == "triggered" else sig.get("level")
    if entry is None:
        raise ValueError("沒有進場價：訊號沒有觸發價")
    a1 = sig.get("atr1h") or 0
    notes = []
    struct = sig.get("suggested_stop")
    atr_stop = entry - sgn * cfg["stop_atr_mult"] * a1 if a1 else None
    stop, used = None, method
    if method == "structure" and struct is not None and (entry - struct) * sgn > 0:
        dist = abs(entry - struct)
        if a1 and dist < 0.5 * a1:
            notes.append("結構止損只有 %.2f ATR，太近，改用 %.1f ATR" % (dist / a1, cfg["stop_atr_mult"]))
            stop, used = atr_stop, "atr"
        elif a1 and dist > 3 * a1:
            notes.append("結構止損 %.2f ATR 太遠，改用 %.1f ATR" % (dist / a1, cfg["stop_atr_mult"]))
            stop, used = atr_stop, "atr"
        else:
            stop = struct
    elif method == "structure":
        notes.append("沒有可用的結構止損，改用 %.1f ATR" % cfg["stop_atr_mult"])
        stop, used = atr_stop, "atr"
    else:
        stop = atr_stop
    if stop is None or (entry - stop) * sgn <= 0:
        raise ValueError("算不出止損（ATR %s）" % T.NODATA)
    tick = rules.get("tick")
    # round the stop away from entry (risk a hair more, never less than computed)
    stop = T.to_step(stop, tick, "down" if d == "long" else "up") if tick else stop
    entry_r = T.to_step(entry, tick, "near") if tick else entry
    risk = abs(entry_r - stop)
    tr = target_r or cfg["target_r"]
    target = entry_r + sgn * tr * risk
    target = T.to_step(target, tick, "down" if d == "long" else "up") if tick else target
    bars = time_bars or cfg["time_stop_bars"]
    base_t = sig.get("bar_close") or sig.get("as_of")
    tstop = base_t + bars * T.H1
    return {"symbol": sig["symbol"], "setup": sig.get("setup"), "setup_zh": sig.get("setup_zh"),
            "direction": d, "entry": entry_r, "stop": stop, "target": target,
            "risk_per_unit": risk, "risk_pct": risk / entry_r, "reward_risk": abs(target - entry_r) / risk,
            "stop_method": used, "time_stop": tstop, "time_stop_local": T.fmt(tstop), "time_stop_bars": bars,
            "entry_valid_until": base_t + T.H1, "entry_valid_until_local": T.fmt(base_t + T.H1),
            "signal_state": sig.get("state"), "signal_bar_close": sig.get("bar_close"),
            "atr1h": a1, "tick": tick, "notes": notes}


def trail(pos, new_stop, mark=None):
    """Return (ok, message). Only toward profit; never through the current price."""
    d, old = pos["direction"], pos["stop"]
    tk = pos.get("tick")
    if d == "long" and new_stop <= old:
        return False, "拒絕：做多止損只能往上移（現在 %s，新的 %s 會加大虧損）" % (T.fmt_price(old, tk), T.fmt_price(new_stop, tk))
    if d == "short" and new_stop >= old:
        return False, "拒絕：做空止損只能往下移（現在 %s，新的 %s 會加大虧損）" % (T.fmt_price(old, tk), T.fmt_price(new_stop, tk))
    if mark is not None and ((d == "long" and new_stop >= mark) or (d == "short" and new_stop <= mark)):
        return False, "拒絕：新止損 %s 已越過現價 %s，等於立刻出場；要出場請直接平倉" % (
            T.fmt_price(new_stop, tk), T.fmt_price(mark, tk))
    return True, "止損 %s → %s" % (T.fmt_price(old, tk), T.fmt_price(new_stop, tk))


def show_plan(pl):
    d = T.DIR_ZH[pl["direction"]]
    print("%s %s %s 出場計畫（進場前先定好）" % (pl["symbol"], pl["setup_zh"] or "", d))
    print("  進場  %s（%s 前有效）" % (T.fmt_price(pl["entry"], pl["tick"]), pl["entry_valid_until_local"]))
    print("  止損  %s（%s，距離 %s）" % (T.fmt_price(pl["stop"], pl["tick"]),
                                     "結構" if pl["stop_method"] == "structure" else "ATR", T.pct(pl["risk_pct"])))
    print("  止盈  %s（%.1fR）" % (T.fmt_price(pl["target"], pl["tick"]), pl["reward_risk"]))
    print("  時間止損  %s（%d 根 1h 後仍未出場就平倉）" % (pl["time_stop_local"], pl["time_stop_bars"]))
    print("  規則：止損只能往盈利方向移，用 exit.py trail；不加倉、不攤平。")
    for n in pl["notes"]:
        print("  注意：" + n)


def main(argv=None):
    p = T.make_parser("止損／止盈／時間止損")
    p.add_argument("cmd", choices=["plan", "trail", "show"])
    p.add_argument("--stop", help="plan：structure 或 atr；trail：新的止損價")
    p.add_argument("--target-r", type=float)
    p.add_argument("--time-bars", type=int)
    p.add_argument("--entry", type=float, help="指定進場價（預設用觸發收盤價）")
    p.add_argument("--price", type=float, help="trail：現價（不給就抓標記價格）")
    T.add_common_args(p)
    a = p.parse_args(argv)
    cfg = T.load_config(a.config)
    client = T.client_from(a)
    now = T.now_ms(a.now)

    if a.cmd == "show":
        pl = T.load_json(T.tpath("plan.json"))
        if not pl:
            print("還沒有 trader/plan.json")
            return 1
        show_plan(pl)
        return 0

    if a.cmd == "plan":
        sig = T.load_json(T.tpath("signal.json"))
        if not sig:
            print("沒有 trader/signal.json，先跑 trader-entry")
            return 1
        if sig.get("state") in ("expired", "nodata"):
            print("%s 訊號是「%s」，不做計畫：%s" % (sig.get("symbol"), sig.get("state_zh"), "；".join(sig.get("reasons", [])[:1])))
            return 2
        try:
            rules = T.get_rules(client, sig["symbol"])
        except T.DataError as e:
            print(str(e))
            rules = {}
        method = a.stop if a.stop in ("structure", "atr") else "structure"
        try:
            pl = make_plan(sig, cfg, rules, method, a.target_r, a.time_bars, a.entry)
        except ValueError as e:
            print("不能做計畫：%s" % e)
            return 1
        pl["created"], pl["created_local"] = now, T.fmt(now)
        if sig.get("state") != "triggered":
            pl["notes"].append("訊號還在「%s」，這是預先計畫；觸發後重跑一次" % sig.get("state_zh"))
        if not a.no_write:
            T.save_json(T.tpath("plan.json"), pl)
        if a.json:
            print(T.json.dumps(pl, ensure_ascii=False, indent=1))
        else:
            show_plan(pl)
        return 0

    # trail
    pos_file = T.load_json(T.tpath("positions.json"), {}) or {}
    opens = pos_file.get("open", [])
    if not opens:
        print("沒有持倉。止損移動只用在已成交的單（trader-journal open 之後）。")
        return 1
    try:
        new = float(a.stop)
    except (TypeError, ValueError):
        print("trail 要給 --stop 新止損價")
        return 1
    pos = opens[0]
    mark = a.price
    if mark is None:
        try:
            mark, _ = T.mark_price(client, pos["symbol"])
        except T.DataError:
            mark = None
    ok, msg = trail(pos, new, mark)
    print(msg)
    if not ok:
        return 2
    pos.setdefault("stop_history", []).append({"time": now, "time_local": T.fmt(now), "from": pos["stop"], "to": new})
    pos["stop"] = new
    if not a.no_write:
        T.save_json(T.tpath("positions.json"), pos_file)
    print("記得在 Binance 把止損單改成 %s（觸發：標記價格）。" % T.fmt_price(new, pos.get("tick")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
