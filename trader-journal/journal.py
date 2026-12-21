"""trader-journal: record fills and exits, keep the position table, review what went right or wrong.

    python3 journal.py init --balance 200
    python3 journal.py open --fill 267.70             # after the order filled on Binance
    python3 journal.py close --price 274.38 --reason target
    python3 journal.py status
    python3 journal.py review --last 20
"""

import csv
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import trader_lib as T  # noqa: E402

COLS = ["id", "opened", "closed", "symbol", "setup", "direction", "entry", "exit", "qty", "stop_plan",
        "stop_final", "target", "reason", "pnl_usdt", "fees_usdt", "funding_usdt", "risk_usdt", "r_multiple",
        "checks_score", "followed_plan", "balance_after", "note"]
REASON_ZH = {"stop": "止損", "target": "止盈", "time": "時間止損", "manual": "手動"}


def journal_path():
    return T.tpath("journal.csv")


def read_rows():
    p = journal_path()
    if not os.path.exists(p):
        return []
    with open(p, "r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def append_row(row):
    p = journal_path()
    new = not os.path.exists(p)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    # utf-8-sig so Excel on Windows shows the Chinese correctly
    with open(p, "a", encoding="utf-8-sig" if new else "utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS)
        if new:
            w.writeheader()
        w.writerow({k: row.get(k, "") for k in COLS})


def save_account(acct):
    a = {k: v for k, v in acct.items() if k != "source"}
    T.save_json(T.tpath("account.json"), a)


def cmd_init(a, cfg, now):
    if T.load_json(T.tpath("account.json")) and not a.force:
        print("trader/account.json 已存在；要重設請加 --force")
        return 1
    bal = a.balance if a.balance is not None else cfg["account_usdt"]
    save_account({"balance": bal, "start_balance": bal, "locked_until": None, "created": now,
                  "history": [{"time": now, "event": "init", "balance": bal}]})
    print("帳戶本金設為 %.2f U。低於 %.0f U 會自動停一週。" % (bal, cfg["min_balance_usdt"]))
    return 0


def find_passed_order(now):
    of = T.load_json(T.tpath("orders.json"), {}) or {}
    risk = T.load_json(T.tpath("state", "risk.json"), {}) or {}
    for o in of.get("orders", []):
        for v in risk.get("verdicts", []):
            if v["order_id"] == o["id"] and v["fingerprint"] == T.fingerprint(o) and v["verdict"] == "PASS":
                return o, None
    return None, "找不到通過風控的單（trader/orders.json + trader/state/risk.json）。只記錄 PASS 的單。"


def cmd_open(a, cfg, now):
    acct = T.account(cfg)
    if acct.get("locked_until") and now < acct["locked_until"]:
        print("帳戶停到 %s，不能開新單。" % T.fmt(acct["locked_until"]))
        return 2
    if T.open_position():
        print("已有持倉：同時只有一單，不加倉、不攤平。")
        return 2
    o, why = find_passed_order(now)
    if not o:
        print(why)
        return 2
    fill = a.fill
    qty = a.qty if a.qty is not None else o["qty"]
    if qty > o["qty"] + 1e-12:
        print("成交數量 %s 大於單據的 %s：不能加倉" % (qty, o["qty"]))
        return 2
    sgn = 1 if o["direction"] == "long" else -1
    if (fill - o["stop"]) * sgn <= 0:
        print("成交價 %s 已在止損外，請檢查。" % fill)
        return 2
    t = T.parse_local(a.time) if a.time else now
    derivs = T.load_json(T.tpath("derivs.json"), {}) or {}
    pos = {"id": "%s-%d" % (o["symbol"], t), "order_id": o["id"], "symbol": o["symbol"], "direction": o["direction"],
           "setup": o.get("setup"), "entry": fill, "qty": qty, "stop": o["stop"], "stop_plan": o["stop"],
           "target": o["target"], "time_stop": o["time_stop"], "time_stop_local": o["time_stop_local"],
           "leverage": o["leverage"], "margin": qty * fill / o["leverage"], "tick": o.get("tick"),
           "opened": t, "opened_local": T.fmt(t), "risk_usdt": qty * T.loss_per_unit(fill, o["stop"], cfg),
           "checks_score": derivs.get("score") if derivs.get("symbol") == o["symbol"] else None,
           "stop_history": [{"time": t, "time_local": T.fmt(t), "from": None, "to": o["stop"]}]}
    T.save_json(T.tpath("positions.json"), {"open": [pos], "updated": now})
    print("已記錄持倉：%s %s %s @ %s，止損 %s，止盈 %s，時間止損 %s" % (
        pos["symbol"], T.DIR_ZH[pos["direction"]], T.fmt_price(qty, o.get("step")), T.fmt_price(fill, pos["tick"]),
        T.fmt_price(pos["stop"], pos["tick"]), T.fmt_price(pos["target"], pos["tick"]), pos["time_stop_local"]))
    if abs(fill - o["entry"]) / o["entry"] > 0.002:
        print("注意：成交價和單據價差 %s，風險變成 %.2f U" % (T.pct(fill / o["entry"] - 1, 2, True), pos["risk_usdt"]))
    return 0


def judge(pos, exit_px, reason, pnl, r):
    """Was the plan followed? One line, plain."""
    notes = []
    followed = True
    if reason == "manual":
        followed = False
        notes.append("沒等止損／止盈／時間止損，手動出場")
    if reason == "stop" and r < -1.15:
        notes.append("虧損 %.2fR 超過計畫 1R（滑點或跳空）" % r)
    if pos.get("stop") != pos.get("stop_plan"):
        notes.append("止損移動過 %d 次（只往盈利方向）" % (len(pos.get("stop_history", [])) - 1))
    if reason == "target":
        notes.append("照計畫止盈")
    elif reason == "time":
        notes.append("照計畫時間止損")
    elif reason == "stop" and r >= -1.15:
        notes.append("照計畫止損，虧在預期內")
    return followed, "；".join(notes)


def cmd_close(a, cfg, now):
    pf = T.load_json(T.tpath("positions.json"), {}) or {}
    if not pf.get("open"):
        print("沒有持倉可以平。")
        return 1
    pos = pf["open"][0]
    sgn = 1 if pos["direction"] == "long" else -1
    px = a.price
    gross = (px - pos["entry"]) * sgn * pos["qty"]
    fees = a.fees if a.fees is not None else (pos["entry"] + px) * pos["qty"] * cfg["taker_fee"]
    funding = a.funding or 0.0
    pnl = gross - fees - funding
    plan_risk = abs(pos["entry"] - pos["stop_plan"]) * pos["qty"]
    r = pnl / plan_risk if plan_risk else 0.0
    followed, why = judge(pos, px, a.reason, pnl, r)
    acct = T.account(cfg)
    acct["balance"] = round(acct["balance"] + pnl, 4)
    acct.setdefault("history", []).append({"time": now, "event": "close", "symbol": pos["symbol"], "pnl": pnl,
                                           "balance": acct["balance"]})
    locked = False
    if acct["balance"] < cfg["min_balance_usdt"]:
        acct["locked_until"] = now + int(cfg["lock_days"]) * T.D1
        locked = True
    append_row({"id": pos["id"], "opened": pos["opened_local"], "closed": T.fmt(now), "symbol": pos["symbol"],
                "setup": pos.get("setup") or "", "direction": pos["direction"], "entry": pos["entry"], "exit": px,
                "qty": pos["qty"], "stop_plan": pos["stop_plan"], "stop_final": pos["stop"], "target": pos["target"],
                "reason": a.reason, "pnl_usdt": round(pnl, 4), "fees_usdt": round(fees, 4),
                "funding_usdt": round(funding, 4), "risk_usdt": round(plan_risk, 4), "r_multiple": round(r, 3),
                "checks_score": pos.get("checks_score") if pos.get("checks_score") is not None else "",
                "followed_plan": "Y" if followed else "N", "balance_after": acct["balance"],
                "note": (a.note or "") + ("｜" if a.note and why else "") + why})
    save_account(acct)
    T.save_json(T.tpath("positions.json"), {"open": [], "updated": now})
    print("已平倉 %s：%s @ %s，損益 %+.2f U（%+.2fR），本金 %.2f U" % (
        pos["symbol"], REASON_ZH.get(a.reason, a.reason), T.fmt_price(px, pos.get("tick")), pnl, r, acct["balance"]))
    print("復盤：" + why)
    if locked:
        print("本金低於 %.0f U：停止交易一週，到 %s。" % (cfg["min_balance_usdt"], T.fmt(acct["locked_until"])))
    for b in T.breakers(read_rows(), now, cfg)["active"]:
        print("停止開新單：" + b["msg"])
    return 0


def cmd_status(a, cfg, now):
    acct = T.account(cfg)
    print("本金 %.2f U（%s）｜離停一週線 %.0f U 還有 %.2f U" % (
        acct["balance"], acct["source"], cfg["min_balance_usdt"], acct["balance"] - cfg["min_balance_usdt"]))
    if acct.get("locked_until") and now < acct["locked_until"]:
        print("停止交易中，到 %s" % T.fmt(acct["locked_until"]))
    br = T.breakers(read_rows(), now, cfg)
    for b in br["active"]:
        print("停止開新單：" + b["msg"])
    if not br["active"]:
        print("冷靜期與熔斷：未觸發｜連虧 %d 筆｜今天 %+.2f U｜本週 %+.2f U" % (br["streak"], br["today_pnl"], br["week_pnl"]))
    pos = T.open_position()
    if pos:
        print("持倉：%s %s %s @ %s｜止損 %s｜止盈 %s｜時間止損 %s" % (
            pos["symbol"], T.DIR_ZH[pos["direction"]], pos["qty"], T.fmt_price(pos["entry"], pos.get("tick")),
            T.fmt_price(pos["stop"], pos.get("tick")), T.fmt_price(pos["target"], pos.get("tick")), pos["time_stop_local"]))
    else:
        print("持倉：無")
    return 0


def review(rows):
    n = len(rows)
    if not n:
        return None
    rs = [float(r["r_multiple"]) for r in rows]
    pnl = [float(r["pnl_usdt"]) for r in rows]
    wins = [x for x in rs if x > 0]
    losses = [x for x in rs if x <= 0]
    streak = worst = 0
    for x in rs:
        streak = streak + 1 if x <= 0 else 0
        worst = max(worst, streak)
    by = {}
    for r in rows:
        k = r.get("setup") or "?"
        b = by.setdefault(k, {"n": 0, "wins": 0, "r": 0.0})
        b["n"] += 1
        b["wins"] += 1 if float(r["r_multiple"]) > 0 else 0
        b["r"] += float(r["r_multiple"])
    off = [r for r in rows if r.get("followed_plan") == "N"]
    return {"n": n, "win_rate": len(wins) / float(n), "avg_r": sum(rs) / n,
            "payoff": (sum(wins) / len(wins)) / (-sum(losses) / len(losses)) if wins and losses and sum(losses) < 0 else None,
            "pnl": sum(pnl), "max_losing_streak": worst, "by_setup": by, "off_plan": len(off),
            "off_plan_r": sum(float(r["r_multiple"]) for r in off)}


def cmd_review(a, cfg, now):
    rows = read_rows()[-a.last:] if a.last else read_rows()
    rv = review(rows)
    if not rv:
        print("還沒有已平倉的交易。")
        return 1
    print("最近 %d 筆：勝率 %s｜平均 %+.2fR｜盈虧比 %s｜合計 %+.2f U｜最大連虧 %d" % (
        rv["n"], T.pct(rv["win_rate"], 1), rv["avg_r"], "%.2f" % rv["payoff"] if rv["payoff"] else "—",
        rv["pnl"], rv["max_losing_streak"]))
    if rv["n"] < 30:
        print("樣本 %d 筆，少於 30，勝率還不穩定。" % rv["n"])
    for k, b in sorted(rv["by_setup"].items()):
        print("  %s：%d 筆，勝 %d，合計 %+.2fR" % (T.SETUP_ZH.get(k, k), b["n"], b["wins"], b["r"]))
    if rv["off_plan"]:
        print("沒照計畫的 %d 筆，合計 %+.2fR：這是最該檢討的。" % (rv["off_plan"], rv["off_plan_r"]))
    print()
    for r in rows[-10:]:
        print("  %s %s %s %s %+.2fR｜%s" % (r["closed"], r["symbol"], T.DIR_ZH.get(r["direction"], ""),
                                          REASON_ZH.get(r["reason"], r["reason"]), float(r["r_multiple"]), r["note"]))
    return 0


def main(argv=None):
    p = T.make_parser("交易紀錄與復盤")
    sub = p.add_subparsers(dest="cmd")
    s = sub.add_parser("init")
    s.add_argument("--balance", type=float)
    s.add_argument("--force", action="store_true")
    s = sub.add_parser("open")
    s.add_argument("--fill", type=float, required=True, help="Binance 上的成交均價")
    s.add_argument("--qty", type=float, help="成交數量（預設單據數量）")
    s.add_argument("--time", help="成交時間（台灣），預設現在")
    s = sub.add_parser("close")
    s.add_argument("--price", type=float, required=True, help="出場均價")
    s.add_argument("--reason", required=True, choices=list(REASON_ZH))
    s.add_argument("--fees", type=float, help="實際手續費 U（預設按吃單費率估）")
    s.add_argument("--funding", type=float, help="持倉期間付出的資金費 U（收到用負數）")
    s.add_argument("--note")
    sub.add_parser("status")
    s = sub.add_parser("review")
    s.add_argument("--last", type=int, default=0)
    for sp in sub.choices.values():
        sp.add_argument("--now", help="指定現在時間（台灣）")
        sp.add_argument("--config")
    a = p.parse_args(argv)
    if not a.cmd:
        p.print_help()
        return 1
    cfg, _ = T.strict_config(T.load_config(a.config))
    now = T.now_ms(a.now)
    return {"init": cmd_init, "open": cmd_open, "close": cmd_close, "status": cmd_status,
            "review": cmd_review}[a.cmd](a, cfg, now)


if __name__ == "__main__":
    sys.exit(main())
