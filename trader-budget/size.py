"""trader-budget: size the order so the stop costs about 4 U, pick leverage, check liquidation distance.

    python3 size.py                 # trader/plan.json -> trader/orders.json
    python3 size.py --balance 215   # override the account balance
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import trader_lib as T  # noqa: E402


def size(plan, rules, cfg, balance):
    d = plan["direction"]
    entry, stop, target = plan["entry"], plan["stop"], plan["target"]
    problems = []
    per_unit = T.loss_per_unit(entry, stop, cfg)
    risk = cfg["risk_per_trade_usdt"]
    raw_qty = risk / per_unit
    step = rules.get("step")
    qty = T.to_step(raw_qty, step, "down") if step else raw_qty
    min_qty = rules.get("min_qty") or 0
    if qty < min_qty or qty <= 0:
        need = max(min_qty, step or 0) * per_unit
        problems.append("最小下單量 %s 的預計虧損是 %.2f U，超過 %.1f U；止損太遠或這檔單位太大" % (
            T.fmt_price(min_qty), need, risk))
        qty = 0.0
    notional = qty * entry
    if qty and rules.get("min_notional") and notional < rules["min_notional"]:
        problems.append("名目價值 %.2f U 低於交易所最低 %.0f U" % (notional, rules["min_notional"]))
    mmr = cfg["mmr"].get(plan["symbol"], cfg["mmr_default"])
    cap = balance * cfg["max_margin_pct"] / 100.0
    lev = None
    for L in range(1, int(cfg["max_leverage"]) + 1):
        if notional / L <= cap:
            lev = L
            break
    if qty and lev is None:
        problems.append("名目 %.1f U 用最高 %dx 槓桿，保證金 %.1f U 仍超過可用上限 %.1f U（本金 %.0f%%）" % (
            notional, cfg["max_leverage"], notional / cfg["max_leverage"], cap, cfg["max_margin_pct"]))
        lev = int(cfg["max_leverage"])
    lev = lev or 1
    margin = notional / lev
    liq = T.liq_price(entry, d, lev, mmr)
    stop_dist = abs(entry - stop)
    liq_x = abs(entry - liq) / stop_dist if stop_dist else 0
    if qty and liq_x < cfg["liq_buffer_mult"]:
        problems.append("估算強平價 %s 離進場只有止損距離的 %.1f 倍（要 ≥ %.1f）" % (
            T.fmt_price(liq), liq_x, cfg["liq_buffer_mult"]))
    cost = cfg["taker_fee"] + cfg["slippage"]
    est_loss = qty * per_unit
    est_gain = qty * (abs(target - entry) - entry * cost - target * cost)
    side = "BUY" if d == "long" else "SELL"
    order = {"id": "%s-%s-%d" % (plan["symbol"], d, plan.get("signal_bar_close") or 0),
             "symbol": plan["symbol"], "direction": d, "side": side, "position_side": "BOTH",
             "entry_type": "LIMIT", "entry": entry, "qty": qty, "stop": stop, "target": target,
             "stop_trigger": "MARK_PRICE", "time_stop": plan["time_stop"], "time_stop_local": plan["time_stop_local"],
             "entry_valid_until": plan.get("entry_valid_until"),
             "entry_valid_until_local": plan.get("entry_valid_until_local"),
             "leverage": lev, "margin_mode": cfg["margin_mode"], "margin": margin, "notional": notional,
             "est_loss_usdt": est_loss, "est_gain_usdt": est_gain, "reward_risk": abs(target - entry) / stop_dist,
             "liq_est": liq, "liq_distance_x": liq_x, "mmr_assumed": mmr, "setup": plan.get("setup"),
             "atr1h": plan.get("atr1h"), "tick": rules.get("tick"), "step": step,
             "balance": balance, "problems": problems}
    return order


def show(o):
    t = o.get("tick")
    print("%s %s %s：數量 %s，槓桿 %dx（%s），保證金 %.2f U" % (
        o["symbol"], T.DIR_ZH[o["direction"]], "限價", T.fmt_price(o["qty"], o.get("step")) if o["qty"] else "0",
        o["leverage"], "逐倉" if o["margin_mode"] == "isolated" else "全倉", o["margin"]))
    print("  進場 %s｜止損 %s｜止盈 %s｜名目 %.2f U" % (
        T.fmt_price(o["entry"], t), T.fmt_price(o["stop"], t), T.fmt_price(o["target"], t), o["notional"]))
    print("  打到止損預計虧 %.2f U（含手續費與滑點）｜到止盈預計賺 %.2f U（%.1fR）" % (
        o["est_loss_usdt"], o["est_gain_usdt"], o["reward_risk"]))
    print("  估算強平價 %s，距離是止損的 %.1f 倍（維持保證金率假設 %s，為估算）" % (
        T.fmt_price(o["liq_est"], t), o["liq_distance_x"], T.pct(o["mmr_assumed"], 1)))
    for p in o["problems"]:
        print("  問題：" + p)
    print("  下一步：trader-risk 檢查，PASS 後 trader-ticket 出單據。")


def main(argv=None):
    p = T.make_parser("倉位、槓桿、保證金")
    p.add_argument("--balance", type=float, help="帳戶本金（預設 trader/account.json 或設定檔）")
    T.add_common_args(p)
    a = p.parse_args(argv)
    cfg = T.load_config(a.config)
    client = T.client_from(a)
    now = T.now_ms(a.now)
    plan = T.load_json(T.tpath("plan.json"))
    if not plan:
        print("沒有 trader/plan.json，先跑 trader-exit plan")
        return 1
    try:
        rules = T.get_rules(client, plan["symbol"])
    except T.DataError as e:
        print(str(e))
        return 1
    bal = a.balance if a.balance is not None else T.account(cfg)["balance"]
    o = size(plan, rules, cfg, bal)
    o["created"], o["created_local"] = now, T.fmt(now)
    out = {"as_of": now, "as_of_local": T.fmt(now), "orders": [o]}
    if not a.no_write:
        T.save_json(T.tpath("orders.json"), out)
    if a.json:
        print(T.json.dumps(out, ensure_ascii=False, indent=1))
    else:
        show(o)
    return 0 if not o["problems"] else 2


if __name__ == "__main__":
    sys.exit(main())
