"""trader-alerts: ring when the open position hits its stop, target or time stop, or a price you set.

    python3 alerts.py check                    # rings what hit, once each
    python3 alerts.py add BTCUSDT --above 100000 --note "整數關卡"
    python3 alerts.py list
    python3 alerts.py clear
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import trader_lib as T  # noqa: E402


def state():
    return T.load_json(T.tpath("state", "alerts.json"), {"custom": [], "fired": []}) or {"custom": [], "fired": []}


def position_alerts(pos, bars, mark, now, cfg):
    """Look at every closed 1h bar since entry plus the mark price."""
    out = []
    d = pos["direction"]
    sgn = 1 if d == "long" else -1
    tick = pos.get("tick")
    after = [b for b in bars if b["T"] > pos["opened"]]
    lo = min([b["l"] for b in after] + ([mark] if mark else []) or [None])
    hi = max([b["h"] for b in after] + ([mark] if mark else []) or [None])
    if lo is not None:
        if (d == "long" and lo <= pos["stop"]) or (d == "short" and hi >= pos["stop"]):
            out.append(("stop", "止損 %s 已被觸及：確認 Binance 止損單已成交，再用 journal close --reason stop" % T.fmt_price(pos["stop"], tick)))
        if (d == "long" and hi >= pos["target"]) or (d == "short" and lo <= pos["target"]):
            out.append(("target", "止盈 %s 已被觸及：確認成交，再用 journal close --reason target" % T.fmt_price(pos["target"], tick)))
    if now >= pos["time_stop"]:
        out.append(("time", "時間止損 %s 到了：還沒出場就市價平倉" % pos["time_stop_local"]))
    elif pos["time_stop"] - now <= T.H1:
        out.append(("time_soon", "時間止損 %s 不到 1 小時" % pos["time_stop_local"]))
    if mark is not None and not any(k in ("stop", "target") for k, _ in out):
        risk = abs(pos["entry"] - pos["stop_plan"])
        r = (mark - pos["entry"]) * sgn / risk if risk else 0
        if r <= -0.7:
            out.append(("near_stop", "現價 %s，浮虧 %.2fR，接近止損；止損不往虧損方向移" % (T.fmt_price(mark, tick), r)))
        if r >= 1.0 and pos["stop"] == pos["stop_plan"]:
            out.append(("one_r", "浮盈 %.2fR：可考慮用 exit.py trail 把止損移到進場價（保本）" % r))
    return out


def main(argv=None):
    p = T.make_parser("價格提醒")
    p.add_argument("cmd", choices=["check", "add", "list", "clear"])
    p.add_argument("symbol", nargs="?")
    p.add_argument("--above", type=float)
    p.add_argument("--below", type=float)
    p.add_argument("--note", default="")
    p.add_argument("--price", type=float, help="check：指定現價（預設抓標記價格）")
    T.add_common_args(p)
    a = p.parse_args(argv)
    cfg = T.load_config(a.config)
    client = T.client_from(a)
    now = T.now_ms(a.now)
    st = state()

    if a.cmd == "add":
        if not a.symbol or (a.above is None and a.below is None):
            print("用法：alerts.py add SYMBOL --above 價格 或 --below 價格")
            return 1
        al = {"id": len(st["custom"]) + 1, "symbol": a.symbol.upper(), "above": a.above, "below": a.below,
              "note": a.note, "created": now, "done": False}
        st["custom"].append(al)
        if not a.no_write:
            T.save_json(T.tpath("state", "alerts.json"), st)
        print("已加提醒 #%d：%s %s %s %s" % (al["id"], al["symbol"], "≥" if a.above is not None else "≤",
                                        a.above if a.above is not None else a.below, a.note))
        return 0
    if a.cmd == "list":
        live = [x for x in st["custom"] if not x["done"]]
        for x in live:
            print("#%d %s %s %s %s" % (x["id"], x["symbol"], "≥" if x["above"] is not None else "≤",
                                      x["above"] if x["above"] is not None else x["below"], x["note"]))
        if not live:
            print("沒有自訂提醒。")
        return 0
    if a.cmd == "clear":
        st = {"custom": [], "fired": []}
        if not a.no_write:
            T.save_json(T.tpath("state", "alerts.json"), st)
        print("提醒已清空。")
        return 0

    rang = []
    pos = T.open_position()
    if pos:
        try:
            mark = a.price if a.price is not None else T.mark_price(client, pos["symbol"])[0]
        except T.DataError:
            mark = None
        try:
            bars = T.fetch_bars(client, pos["symbol"], "1h", 48, now)
        except T.DataError:
            bars = []
        for key, msg in position_alerts(pos, bars, mark, now, cfg):
            fid = "%s:%s" % (pos["id"], key)
            if fid in st["fired"]:
                continue
            st["fired"].append(fid)
            rang.append("%s %s：%s" % (pos["symbol"], T.DIR_ZH[pos["direction"]], msg))
        if mark is None:
            print("注意：%s 現價%s，只用已收盤 K 線判斷" % (pos["symbol"], T.NODATA))
    for x in st["custom"]:
        if x["done"]:
            continue
        try:
            px = a.price if (a.price is not None and x["symbol"] == a.symbol) else T.mark_price(client, x["symbol"])[0]
        except T.DataError:
            continue
        if (x["above"] is not None and px >= x["above"]) or (x["below"] is not None and px <= x["below"]):
            x["done"] = True
            rang.append("%s 現價 %s %s %s %s" % (x["symbol"], T.fmt_price(px), "≥" if x["above"] is not None else "≤",
                                              x["above"] if x["above"] is not None else x["below"], x["note"]))
    if not a.no_write:
        T.save_json(T.tpath("state", "alerts.json"), st)
    if a.json:
        print(T.json.dumps({"as_of": now, "rang": rang}, ensure_ascii=False, indent=1))
    else:
        print("提醒檢查 %s（台灣，標記價格）" % T.fmt(now))
        for r in rang:
            print("  ！ " + r)
        if not rang:
            print("  沒有新提醒。" + ("" if pos else "目前沒有持倉。"))
    return 0 if rang else 1


if __name__ == "__main__":
    sys.exit(main())
