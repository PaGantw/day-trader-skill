"""trader-risk: the gate. Any failed check = BLOCK, with the reason. Rules cannot be loosened here.

    python3 check.py                 # trader/orders.json -> PASS / BLOCK, writes trader/state/risk.json
    python3 check.py --price 268.1   # current price for the chase check (default: Binance mark price)
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import trader_lib as T  # noqa: E402

# Hard rules live in trader_lib (HARD_RULES). config.json may make them stricter, never looser.
HARD = T.HARD


def effective(cfg):
    return T.strict_config(cfg)


def check_order(o, ctx, cfg, now):
    res = []

    def add(name, ok, msg, warn=False):
        res.append({"check": name, "ok": ok, "warn": warn, "msg": msg})

    d = o.get("direction")
    sgn = 1 if d == "long" else -1
    e, s, t, q = o.get("entry"), o.get("stop"), o.get("target"), o.get("qty") or 0
    # format
    fmt_ok = d in ("long", "short") and all(isinstance(x, (int, float)) for x in (e, s, t)) and q > 0
    if fmt_ok:
        fmt_ok = (e - s) * sgn > 0 and (t - e) * sgn > 0
    add("格式", fmt_ok, "數量、方向、止損止盈位置正確" if fmt_ok else
        "單據不完整：數量要 > 0，%s止損要在進場%s、止盈在%s" % (T.DIR_ZH.get(d, ""), "下方" if d == "long" else "上方",
                                                    "上方" if d == "long" else "下方"))
    for prob in o.get("problems", []):
        add("倉位計算", False, prob)
    # account lock
    acct = ctx["account"]
    lu = acct.get("locked_until")
    if lu and now < lu:
        add("本金鎖", False, "本金曾低於 %.0f U，停止交易到 %s" % (cfg["min_balance_usdt"], T.fmt(lu)))
    elif acct["balance"] < cfg["min_balance_usdt"]:
        add("本金鎖", False, "本金 %.2f U 低於 %.0f U：停一週（用 trader-journal 記錄後自動上鎖）" % (
            acct["balance"], cfg["min_balance_usdt"]))
    else:
        add("本金鎖", True, "本金 %.2f U（%s），高於 %.0f U" % (acct["balance"], acct["source"], cfg["min_balance_usdt"]))
    # losing-streak cooldown, daily and weekly loss halts
    br = ctx["breakers"]
    if br["active"]:
        for b in br["active"]:
            add({"cooldown": "連虧冷靜", "daily": "單日熔斷", "weekly": "單週熔斷"}.get(b["rule"], "交易紀錄"), False, b["msg"])
    else:
        add("冷靜期與熔斷", True, "連虧 %d 筆（%d 筆冷靜）｜今天 %+.2f U（-%.0f U 停）｜本週 %+.2f U（-%.0f U 停）" % (
            br["streak"], cfg["cooldown_losses"], br["today_pnl"], cfg["daily_loss_usdt"], br["week_pnl"],
            cfg["weekly_loss_usdt"]))
    # one position, no adding, no averaging down
    pos = ctx["position"]
    if pos:
        same = pos.get("symbol") == o.get("symbol")
        add("單一持倉", False, "已有持倉 %s %s；同時只有一單%s" % (
            pos.get("symbol"), T.DIR_ZH.get(pos.get("direction"), ""), "，不加倉、不攤平" if same else ""))
    else:
        add("單一持倉", True, "目前沒有持倉")
    if o.get("symbol") in cfg["blocked"]:
        add("禁止名單", False, "%s 在 blocked 名單" % o.get("symbol"))
    # loss per trade
    cap = cfg["risk_per_trade_usdt"] * (1 + cfg["risk_tolerance_pct"] / 100.0)
    loss = o.get("est_loss_usdt") or 0
    if q > 0 and fmt_ok:
        loss = max(loss, q * T.loss_per_unit(e, s, cfg))
    add("單筆風險", loss <= cap, "打到止損預計虧 %.2f U（上限約 %.1f U，最多 %.2f U）" % (
        loss, cfg["risk_per_trade_usdt"], cap))
    # 5-point checklist
    dv = ctx["derivs"]
    if not dv or dv.get("symbol") != o.get("symbol") or dv.get("direction") != d:
        add("五項檢查", False, "沒有這筆的五項檢查（先跑 trader-derivs）")
    else:
        age = now - dv.get("as_of", 0)
        if age > T.H1:
            add("五項檢查", False, "五項檢查是 %s 做的，超過 1 小時，請重跑 trader-derivs" % T.fmt(dv["as_of"]))
        else:
            add("五項檢查", dv["score"] >= cfg["min_checks"], "%d/5 ✓（要 %d；？不計分）" % (dv["score"], cfg["min_checks"]))
    # reward:risk
    rr = abs(t - e) / abs(e - s) if fmt_ok else 0
    add("盈虧比", rr >= cfg["min_reward_risk"], "%.2fR（要 ≥ %.1fR）" % (rr, cfg["min_reward_risk"]))
    # liquidation distance
    lx = o.get("liq_distance_x") or 0
    add("強平距離", lx >= cfg["liq_buffer_mult"], "估算強平價距離是止損的 %.1f 倍（要 ≥ %.1f）" % (lx, cfg["liq_buffer_mult"]))
    if o.get("margin", 0) > acct["balance"]:
        add("保證金", False, "保證金 %.2f U 超過本金 %.2f U" % (o["margin"], acct["balance"]))
    # signal must be a closed-bar trigger, still fresh
    sig = ctx["signal"]
    if not sig or sig.get("symbol") != o.get("symbol"):
        add("收盤觸發", False, "沒有這檔的訊號（先跑 trader-entry）")
    elif sig.get("state") != "triggered" or sig.get("direction") != d:
        add("收盤觸發", False, "訊號是「%s」，不是%s觸發" % (sig.get("state_zh"), T.DIR_ZH.get(d, "")))
    else:
        age = now - sig["bar_close"]
        lim = (cfg["max_data_age_bars"]) * T.H1
        add("收盤觸發", age <= lim, "%s 收盤觸發%s" % (
            sig.get("bar_close_local"), "" if age <= lim else "，但之後又收了新 K 線，請重跑 trader-entry"))
    # time stop and entry window
    if o.get("time_stop") and o["time_stop"] <= now:
        add("時間止損", False, "時間止損 %s 已經過了" % T.fmt(o["time_stop"]))
    if o.get("entry_valid_until") and now > o["entry_valid_until"]:
        add("進場時效", False, "限價單只在 %s 前有效，已過期" % o.get("entry_valid_until_local"))
    # chase / weekend / thin liquidity
    sess = T.session(now, cfg, ctx.get("quote_volume"))
    px, a1 = ctx.get("price"), o.get("atr1h")
    if px is None:
        if sess["thin"]:
            add("不追價", False, "%s，且現價%s，無法確認沒有追價" % ("、".join(sess["why"]), T.NODATA))
        else:
            add("不追價", True, "現價%s；只用觸發價掛限價單" % T.NODATA, warn=True)
    else:
        run = (px - e) * sgn
        far = a1 and run > cfg["chase_atr"] * a1
        if far and sess["thin"]:
            add("不追價", False, "%s：現價 %s 已離觸發價 %.2f ATR（上限 %.2f），不追價" % (
                "、".join(sess["why"]), T.fmt_price(px), run / a1, cfg["chase_atr"]))
        elif far:
            add("不追價", True, "現價 %s 已離觸發價 %.2f ATR；只掛觸發價限價單，沒成交就算了" % (
                T.fmt_price(px), run / a1), warn=True)
        else:
            add("不追價", True, "現價 %s 在觸發價附近%s" % (
                T.fmt_price(px), "（%s，只掛限價）" % "、".join(sess["why"]) if sess["thin"] else ""))
    # market regime: warns, never blocks
    ok, warn, msg = T.regime_check(d, ctx.get("regime"), now, cfg)
    add("大盤狀態", ok, msg, warn=warn)
    return res


def context(client, cfg, orders, a, now):
    ctx = {"account": T.account(cfg), "position": T.open_position(),
           "derivs": T.load_json(T.tpath("derivs.json")), "signal": T.load_json(T.tpath("signal.json")),
           "price": a.price, "quote_volume": None, "breakers": T.breakers(T.journal_rows(), now, cfg),
           "regime": T.load_json(T.tpath("state", "regime.json"))}
    sym = orders[0]["symbol"] if orders else None
    if sym and ctx["price"] is None:
        try:
            ctx["price"], _ = T.mark_price(client, sym)
        except T.DataError:
            ctx["price"] = None
    uni = T.load_json(T.tpath("universe.json"), {}) or {}
    for r in uni.get("symbols", []):
        if r["symbol"] == sym:
            ctx["quote_volume"] = r.get("quote_volume")
    return ctx


def main(argv=None):
    p = T.make_parser("風控閘門")
    p.add_argument("orders", nargs="?", help="預設 trader/orders.json")
    p.add_argument("--price", type=float, help="現價（不給就抓 Binance 標記價格）")
    T.add_common_args(p)
    a = p.parse_args(argv)
    cfg, cfg_notes = effective(T.load_config(a.config))
    client = T.client_from(a)
    now = T.now_ms(a.now)
    of = T.load_json(a.orders or T.tpath("orders.json"))
    orders = (of or {}).get("orders", [])
    if not orders:
        print("沒有單可以檢查（trader/orders.json 是空的，先跑 trader-budget）")
        return 1
    ctx = context(client, cfg, orders, a, now)
    verdicts = []
    for o in orders:
        checks = check_order(o, ctx, cfg, now)
        blocked = [c for c in checks if not c["ok"]]
        verdicts.append({"order_id": o["id"], "symbol": o["symbol"], "fingerprint": T.fingerprint(o),
                         "verdict": "BLOCK" if blocked else "PASS", "checks": checks,
                         "reasons": [c["msg"] for c in blocked]})
    out = {"as_of": now, "as_of_local": T.fmt(now), "config_notes": cfg_notes, "verdicts": verdicts}
    if not a.no_write:
        T.save_json(T.tpath("state", "risk.json"), out)
    if a.json:
        print(T.json.dumps(out, ensure_ascii=False, indent=1))
    else:
        for v in verdicts:
            print("%s：%s %s" % (v["verdict"], v["symbol"], "；".join(v["reasons"][:1]) if v["reasons"] else "全部通過"))
            for c in v["checks"]:
                mark = "✓" if c["ok"] and not c["warn"] else ("！" if c["ok"] else "✗")
                print("  %s %s：%s" % (mark, c["check"], c["msg"]))
        for n in cfg_notes:
            print("注意：" + n)
        print("風控通過也只代表符合你的規則，不代表會獲利。")
    return 0 if all(v["verdict"] == "PASS" for v in verdicts) else 2


if __name__ == "__main__":
    sys.exit(main())
