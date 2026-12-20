"""trader-ticket: print the manual Binance order slip for an order that passed trader-risk.

Never places an order. Prints steps you follow by hand in the Binance app.

    python3 ticket.py               # -> prints and writes trader/ticket.txt
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import trader_lib as T  # noqa: E402


def verdict_for(o, risk, now):
    if not risk:
        return None, "還沒跑 trader-risk"
    if now - risk.get("as_of", 0) > 30 * 60 * 1000:
        return None, "風控結果是 %s 的，超過 30 分鐘，請重跑 trader-risk" % T.fmt(risk["as_of"])
    fp = T.fingerprint(o)
    for v in risk.get("verdicts", []):
        if v["order_id"] == o["id"]:
            if v["fingerprint"] != fp:
                return None, "單據在風控之後被改過，請重跑 trader-risk"
            if v["verdict"] != "PASS":
                return None, "風控 BLOCK：" + "；".join(v["reasons"])
            return v, None
    return None, "這張單沒有風控紀錄，請重跑 trader-risk"


def slip(o, v, risk_time):
    t = o.get("tick")
    step = o.get("step")
    d = o["direction"]
    act = "開多" if d == "long" else "開空"
    lines = [
        "Binance 手動下單單據（風控 PASS · %s）" % T.fmt(risk_time),
        "%s 永續｜%s｜%s" % (o["symbol"], T.DIR_ZH[d], T.SETUP_ZH.get(o.get("setup"), "")),
        "",
        "1. 保證金模式選「%s」，槓桿調成 %dx" % ("逐倉" if o["margin_mode"] == "isolated" else "全倉", o["leverage"]),
        "2. 限價 %s：價格 %s，數量 %s（名目 %.2f U，保證金約 %.2f U）" % (
            act, T.fmt_price(o["entry"], t), T.fmt_price(o["qty"], step), o["notional"], o["margin"]),
        "3. 勾選「止盈/止損」，觸發價格類型選「標記價格」：",
        "   止盈 %s｜止損 %s" % (T.fmt_price(o["target"], t), T.fmt_price(o["stop"], t)),
        "4. 限價單只等到 %s；沒成交就撤單，不改市價追" % o.get("entry_valid_until_local", "下一根 1h 收盤"),
        "5. 時間止損：%s 還沒出場，就市價平倉" % o["time_stop_local"],
        "",
        "打到止損預計虧 %.2f U（含手續費與滑點）｜到止盈預計賺 %.2f U（%.1fR）" % (
            o["est_loss_usdt"], o["est_gain_usdt"], o["reward_risk"]),
        "估算強平價 %s（距離是止損的 %.1f 倍；維持保證金率用假設值，屬估算）" % (
            T.fmt_price(o["liq_est"], t), o["liq_distance_x"]),
        "成交後記錄：python3 trader-journal/journal.py open --fill <成交價>",
        "",
        "這是條件式分析，不保證獲利；本工具不會替你下單。",
    ]
    warns = [c["msg"] for c in v["checks"] if c.get("warn")]
    for w in warns:
        lines.insert(-2, "提醒：" + w)
    return "\n".join(lines)


def main(argv=None):
    p = T.make_parser("Binance 手動下單單據")
    p.add_argument("cmd", nargs="?", default="show", choices=["show"])
    T.add_common_args(p)
    a = p.parse_args(argv)
    now = T.now_ms(a.now)
    of = T.load_json(T.tpath("orders.json"), {}) or {}
    risk = T.load_json(T.tpath("state", "risk.json"))
    orders = of.get("orders", [])
    if not orders:
        print("沒有單：先跑 trader-budget 與 trader-risk")
        return 1
    rc = 0
    texts = []
    for o in orders:
        v, why = verdict_for(o, risk, now)
        if not v:
            print("不出單：%s %s" % (o["symbol"], why))
            rc = 2
            continue
        txt = slip(o, v, risk["as_of"])
        texts.append(txt)
        print(txt)
    if texts and not a.no_write:
        with open(T.tpath("ticket.txt"), "w", encoding="utf-8") as f:
            f.write("\n\n".join(texts) + "\n")
    return rc


if __name__ == "__main__":
    sys.exit(main())
