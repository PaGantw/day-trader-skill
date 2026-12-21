"""trader-regime: is the whole market leaning long, short, or neither? Binance data only.

    python3 regime.py            # -> trader/state/regime.json, read by trader-risk and trader-brief
    python3 regime.py --top 30   # breadth over the 30 most liquid perps (default 20)
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import trader_lib as T  # noqa: E402

NAMES = (("btc", "BTC 趨勢"), ("breadth", "寬度"), ("momentum", "動能"))
MEANING = {
    "bull": "做多照常；做空 trader-risk 會警告，只做最乾淨的型態。",
    "bear": "做空照常；做多 trader-risk 會警告，只做最乾淨的型態。",
    "neutral": "多空都可以，但大盤沒有給順風，型態要更挑。",
    "nodata": "資料不足，不判斷；trader-risk 會警告。",
}


def show(reg):
    if reg["zone"] == "nodata":
        print("大盤狀態：%s（%s 台灣）" % (T.NODATA, reg["as_of_local"]))
    else:
        print("大盤狀態：%s（%s/100）｜%s 台灣" % (reg["zone_zh"], reg["score"], reg["as_of_local"]))
    for k, name in NAMES:
        c = reg["components"].get(k)
        if c:
            print("  %s 分數 %3d（權重 %.0f%%）：%s｜%s 台灣 · %s" % (
                name, c["score"], c["weight"] * 100, c["msg"], c["time_local"], c["source"]))
        else:
            print("  %s：%s，權重分給其他項" % (name, T.NODATA))
    f = reg.get("funding")
    print("  資金費：%s" % ("平均 %s（%d 檔）· %s" % (T.pct(f["avg"], 4), f["n"], f["source"]) if f else T.NODATA))
    v = reg.get("volatility")
    print("  BTC 波動：%s" % ("1h ATR %s，近 30 天第 %d 百分位 · %s" % (
        T.pct(v["atr_pct"], 2), v["pct"], v["source"]) if v else T.NODATA))
    for fl in reg["flags"]:
        print("  ！ " + fl["msg"])
    for n in reg["notes"]:
        print("  注意：" + n)
    print("意思：" + MEANING[reg["zone"]])
    print("大盤狀態只描述現況，不預測漲跌；它只讓 trader-risk 警告，不會擋單。")


def main(argv=None):
    p = T.make_parser("大盤狀態濾網")
    p.add_argument("--top", type=int, help="寬度與動能用成交額前幾名（預設 20）")
    T.add_common_args(p)
    a = p.parse_args(argv)
    cfg = T.load_config(a.config)
    if a.top:
        cfg["regime_universe"] = max(5, a.top)
    client = T.client_from(a)
    now = T.now_ms(a.now)
    reg = T.market_regime(client, now, cfg)
    if not a.no_write:
        T.save_json(T.tpath("state", "regime.json"), reg)
    if a.json:
        print(T.json.dumps(reg, ensure_ascii=False, indent=1))
    else:
        show(reg)
    return 0 if reg["zone"] != "nodata" else 2


if __name__ == "__main__":
    sys.exit(main())
