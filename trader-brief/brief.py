"""trader-brief: the daily brief. What matters first: can you trade today, and what is on the list.

    python3 brief.py            # prints Markdown
    python3 brief.py --write    # also saves trader/briefs/YYYY-MM-DD.md
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import trader_lib as T  # noqa: E402

MAJORS = ("BTCUSDT", "ETHUSDT")


def market_line(client, sym, now, cfg):
    try:
        m, _ = T.build_market(client, sym, now, cfg, h1_limit=60, derivs=False)
        i = len(m.h1) - 1
        d, info = m.trend(i)
        t = client.get("/fapi/v1/ticker/24hr", {"symbol": sym})
        p = client.get("/fapi/v1/premiumIndex", {"symbol": sym})
        word = {"long": "多頭", "short": "空頭"}.get(d, "方向不一（日線%s、4h%s）" % (
            T.DIR_ZH.get(info.get("day"), "?"), T.DIR_ZH.get(info.get("h4"), "?")))
        return "| %s | %s | %s | %s%% | %s | %s |" % (
            sym, T.fmt_price(m.h1[i]["c"]), word, "%+.2f" % float(t["priceChangePercent"]),
            T.pct(float(p["lastFundingRate"]), 4), T.fmt(m.h1[i]["T"]))
    except (T.DataError, KeyError, ValueError) as e:
        return "| %s | %s | | | | %s |" % (sym, T.NODATA, str(e)[:40])


def regime(client, cfg, now):
    """Fresh trader/state/regime.json if there is one, else work it out now (not saved)."""
    reg = T.load_json(T.tpath("state", "regime.json"))
    if reg and 0 <= now - reg.get("as_of", 0) <= cfg["regime_max_age_hours"] * T.H1:
        return reg
    return T.market_regime(client, now, cfg)


def regime_lines(reg):
    if reg["zone"] == "nodata":
        out = ["- 大盤狀態：%s（%s）" % (T.NODATA, "；".join(reg["notes"][:2]) or "BTC 資料抓不到")]
    else:
        out = ["- 大盤狀態：**%s**（%s/100，%s）" % (reg["zone_zh"], reg["score"], reg["as_of_local"])]
        for k, name in (("btc", "BTC 趨勢"), ("breadth", "寬度"), ("momentum", "動能")):
            c = reg["components"].get(k)
            out.append("  - %s %s：%s" % (name, c["score"] if c else "—", c["msg"] if c else T.NODATA))
    for f in reg.get("flags", []):
        out.append("- 注意：" + f["msg"])
    return out


def build(client, cfg, now):
    acct = T.account(cfg)
    pos = T.open_position()
    wl = T.load_json(T.tpath("watchlist.json"))
    sess = T.session(now, cfg)
    locked = acct.get("locked_until") and now < acct["locked_until"]
    cushion = acct["balance"] - cfg["min_balance_usdt"]
    br = T.breakers(T.journal_rows(), now, cfg)
    reg = regime(client, cfg, now)
    out = ["# 每日簡報 %s（台灣）" % T.fmt(now), ""]

    # the point first
    if locked:
        head = "今天不能交易：本金曾低於 %.0f U，停到 %s。" % (cfg["min_balance_usdt"], T.fmt(acct["locked_until"]))
    elif acct["balance"] < cfg["min_balance_usdt"]:
        head = "今天不能交易：本金 %.2f U 低於 %.0f U，要停一週。" % (acct["balance"], cfg["min_balance_usdt"])
    elif br["active"]:
        head = "今天不能開新單：%s。" % "；".join(b["msg"] for b in br["active"])
    elif pos:
        head = "已有持倉 %s %s，今天只管理這一單，不開新單。" % (pos["symbol"], T.DIR_ZH[pos["direction"]])
    else:
        trig = [h for h in (wl or {}).get("hits", []) if h.get("state") == "trigger"]
        if wl and now - wl.get("as_of", 0) <= 4 * T.H1 and trig:
            h = trig[0]
            head = "可以交易。首選 %s %s %s（分數 %.0f），先跑 trader-entry 確認仍是收盤觸發。" % (
                h["symbol"], h["setup_zh"], T.DIR_ZH.get(h["direction"], ""), h["score"])
        else:
            head = "可以交易，但目前沒有已觸發的型態：先跑 trader-scanner，等收盤觸發。"
        if reg["zone"] in ("bull", "bear"):
            head += "大盤%s，%s要更挑。" % (reg["zone_zh"], "做空" if reg["zone"] == "bull" else "做多")
    out += ["**重點：%s**" % head, ""]
    if sess["thin"]:
        out += ["- 注意：%s，不追價，只用觸發價掛限價單。" % "、".join(sess["why"]), ""]

    out += ["## 大盤", "", "| 幣種 | 價格 | 趨勢 | 24h | 資金費率 | 資料時間 |", "| --- | --- | --- | --- | --- | --- |"]
    for s in MAJORS:
        out.append(market_line(client, s, now, cfg))
    out += [""] + regime_lines(reg)
    out += ["", "來源：Binance /fapi/v1/klines、ticker/24hr、bookTicker、premiumIndex、exchangeInfo", ""]

    out += ["## 持倉", ""]
    if pos:
        tick = pos.get("tick")
        try:
            mark, mt = T.mark_price(client, pos["symbol"])
        except T.DataError:
            mark, mt = None, None
        risk = abs(pos["entry"] - pos["stop_plan"])
        r = T.r_multiple(pos["direction"], pos["entry"], pos["stop_plan"], mark) if mark and risk else None
        left = (pos["time_stop"] - now) / float(T.H1)
        out += ["- %s %s %s @ %s（%s 開）" % (pos["symbol"], T.DIR_ZH[pos["direction"]], pos["qty"],
                                            T.fmt_price(pos["entry"], tick), pos["opened_local"]),
                "- 現價 %s（%s）→ 浮動 %s" % (T.fmt_price(mark, tick), T.fmt(mt) if mt else T.NODATA,
                                          "%+.2fR" % r if r is not None else T.NODATA),
                "- 止損 %s｜止盈 %s｜時間止損 %s（還有 %.1f 小時）" % (
                    T.fmt_price(pos["stop"], tick), T.fmt_price(pos["target"], tick), pos["time_stop_local"], left),
                ""]
    else:
        out += ["- 無", ""]

    out += ["## 今日候選", ""]
    if not wl:
        out += ["- 還沒掃描：跑 trader-scanner", ""]
    else:
        age = (now - wl["as_of"]) / float(T.H1)
        out.append("掃描時間 %s%s" % (wl["as_of_local"], "（%.1f 小時前，已過期，請重跑）" % age if age > 4 else ""))
        out += ["", "| # | 幣種 | 型態 | 方向 | 狀態 | 分數 | 理由 |", "| --- | --- | --- | --- | --- | --- | --- |"]
        for n, h in enumerate(wl.get("hits", []), 1):
            out.append("| %d | %s | %s | %s | %s | %.0f | %s |" % (
                n, h["symbol"], h["setup_zh"], T.DIR_ZH.get(h["direction"], "—"), h["state_zh"], h["score"],
                (h["reasons"] or [""])[0]))
        out.append("")

    out += ["## 風控狀態", "",
            "- 本金 %.2f U（%s）；離停一週線 %.0f U 還有 %.2f U，約 %d 筆 %.0f U 的虧損" % (
                acct["balance"], acct["source"], cfg["min_balance_usdt"], cushion,
                max(0, int(cushion // cfg["risk_per_trade_usdt"]) + (1 if cushion > 0 else 0)), cfg["risk_per_trade_usdt"]),
            "- 冷靜期與熔斷：連虧 %d 筆｜今天 %+.2f U（-%.0f U 停）｜本週 %+.2f U（-%.0f U 停）%s" % (
                br["streak"], br["today_pnl"], cfg["daily_loss_usdt"], br["week_pnl"], cfg["weekly_loss_usdt"],
                "" if not br["active"] else "｜**觸發中**"),
            "- 規則：同時一單｜每筆約 %.0f U｜五項至少 %d 項 ✓｜連虧 %d 筆冷靜 %d 小時｜週末或流動性薄不追價" % (
                cfg["risk_per_trade_usdt"], cfg["min_checks"], cfg["cooldown_losses"], cfg["cooldown_hours"])]
    jr = T.tpath("journal.csv")
    if os.path.exists(jr):
        import csv
        with open(jr, "r", encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
        week = [r for r in rows if r.get("closed", "") >= T.fmt(now - 7 * T.D1)]
        if week:
            out.append("- 近 7 天 %d 筆，合計 %+.2f U" % (len(week), sum(float(r["pnl_usdt"]) for r in week)))
    out += ["", "_條件式分析，不保證獲利，不替你下單。_"]
    return "\n".join(out)


def main(argv=None):
    p = T.make_parser("每日簡報")
    p.add_argument("--write", action="store_true", help="存到 trader/briefs/日期.md")
    T.add_common_args(p, write=False)
    a = p.parse_args(argv)
    cfg, _ = T.strict_config(T.load_config(a.config))
    client = T.client_from(a)
    now = T.now_ms(a.now)
    md = build(client, cfg, now)
    print(md)
    if a.write:
        path = T.tpath("briefs", T.local_dt(now).strftime("%Y-%m-%d") + ".md")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(md + "\n")
        print("\n已存：%s" % path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
