"""Tests for the three additions: market regime, cooldown / loss halts, out-of-sample replay."""

import os
import unittest

from _load import FIX, NOW, T, Base, brief, journal, regime, risk, tm

NOW_MS = T.parse_local(NOW)  # Friday 2026-12-18 21:05


def row(closed, pnl):
    return {"id": closed, "closed": closed, "symbol": "SOLUSDT", "setup": "pullback", "direction": "long",
            "entry": 100, "exit": 99, "qty": 1, "pnl_usdt": pnl, "r_multiple": pnl / 4.0, "followed_plan": "Y"}


class Regime(Base):
    def test_fixture_market_is_bullish(self):
        rc, out = self.run_main(regime)
        self.assertEqual(rc, 0, out)
        self.assertTrue(out.startswith("大盤狀態：偏多（83.2/100）"), out)
        reg = self.tj("state", "regime.json")
        self.assertEqual(reg["zone"], "bull")
        self.assertEqual(reg["components"]["btc"]["score"], 100)
        self.assertEqual(reg["components"]["breadth"]["score"], 83)  # LINK is the one under its EMA50
        self.assertEqual(reg["components"]["momentum"]["score"], 50)
        self.assertEqual(sorted(reg["symbols"]), ["BTCUSDT", "DOGEUSDT", "ETHUSDT", "LINKUSDT", "SOLUSDT", "XRPUSDT"])
        self.assertAlmostEqual(reg["funding"]["avg"], 0.000195, places=7)
        for k in ("btc", "breadth", "momentum"):
            self.assertIn("Binance /fapi/v1/klines", reg["components"][k]["source"])
            self.assertEqual(reg["components"][k]["time_local"], "2026-12-18 08:00")
        self.assertIn("不會擋單", out)

    def test_weights_sum_to_one(self):
        self.run_main(regime)
        reg = self.tj("state", "regime.json")
        self.assertAlmostEqual(sum(c["weight"] for c in reg["components"].values()), 1.0, places=3)

    def test_no_btc_data_is_nodata(self):
        empty = os.path.join(self.tmp, "empty-fix")
        os.makedirs(empty)
        rc, out = self.run_main(regime, offline=empty)
        self.assertEqual(rc, 2)
        self.assertIn("大盤狀態：資料不足", out)
        self.assertEqual(self.tj("state", "regime.json")["zone"], "nodata")

    def test_too_few_symbols_drops_breadth(self):
        self.wj({"regime_min_symbols": 10}, "config.json")
        self.run_main(regime)
        reg = self.tj("state", "regime.json")
        self.assertEqual(set(reg["components"]), {"btc"})
        self.assertEqual(reg["zone"], "nodata")  # BTC alone is only 40% of the weight

    def test_crowded_funding_flag(self):
        self.wj({"funding_crowded": 0.00015}, "config.json")
        self.run_main(regime)
        codes = [f["code"] for f in self.tj("state", "regime.json")["flags"]]
        self.assertIn("crowded_long", codes)


class RegimeCheck(unittest.TestCase):
    cfg = T.load_config("/nonexistent.json")

    def reg(self, zone, flags=(), age=0):
        return {"as_of": NOW_MS - age, "as_of_local": T.fmt(NOW_MS - age), "zone": zone, "score": 70,
                "flags": [{"code": c, "msg": c} for c in flags]}

    def test_never_blocks(self):
        for d in ("long", "short"):
            for z in ("bull", "bear", "neutral", "nodata"):
                ok, warn, msg = T.regime_check(d, self.reg(z, ("vol_high", "crowded_long")), NOW_MS, self.cfg)
                self.assertTrue(ok)
        self.assertTrue(T.regime_check("long", None, NOW_MS, self.cfg)[0])

    def test_against_the_market_warns(self):
        ok, warn, msg = T.regime_check("short", self.reg("bull"), NOW_MS, self.cfg)
        self.assertTrue(warn)
        self.assertIn("逆大盤", msg)
        ok, warn, msg = T.regime_check("long", self.reg("bull"), NOW_MS, self.cfg)
        self.assertFalse(warn)
        self.assertIn("順勢", msg)

    def test_crowding_warns_only_that_side(self):
        r = self.reg("neutral", ("crowded_long",))
        self.assertTrue(T.regime_check("long", r, NOW_MS, self.cfg)[1])
        self.assertFalse(T.regime_check("short", r, NOW_MS, self.cfg)[1])

    def test_stale_or_missing(self):
        ok, warn, msg = T.regime_check("long", self.reg("bull", age=5 * T.H1), NOW_MS, self.cfg)
        self.assertTrue(warn)
        self.assertIn("重跑 trader-regime", msg)
        self.assertIn("先跑 trader-regime", T.regime_check("long", None, NOW_MS, self.cfg)[2])


class Breakers(unittest.TestCase):
    cfg = T.load_config("/nonexistent.json")

    def b(self, rows, now=NOW):
        return T.breakers(rows, T.parse_local(now), self.cfg)

    def rules(self, res):
        return sorted(x["rule"] for x in res["active"])

    def test_clean(self):
        res = self.b([row("2026-12-18 10:00", -3.9), row("2026-12-18 15:00", 8.0)])
        self.assertEqual(res["active"], [])
        self.assertEqual(res["streak"], 0)
        self.assertAlmostEqual(res["today_pnl"], 4.1)

    def test_two_losses_cool_down_24h(self):
        rows = [row("2026-12-17 10:00", -3.9), row("2026-12-17 15:00", -3.9)]
        res = self.b(rows, now="2026-12-18 14:59")
        self.assertEqual(self.rules(res), ["cooldown"])
        self.assertEqual(res["active"][0]["until"], T.parse_local("2026-12-18 15:00"))
        self.assertIn("報復性交易", res["active"][0]["msg"])
        self.assertEqual(self.b(rows, now="2026-12-18 15:00")["active"], [])

    def test_win_resets_streak(self):
        rows = [row("2026-12-17 09:00", -3.9), row("2026-12-17 10:00", 2.0), row("2026-12-17 15:00", -3.9)]
        res = self.b(rows, now="2026-12-17 16:00")
        self.assertEqual(res["streak"], 1)
        self.assertEqual(res["active"], [])

    def test_daily_halt_until_midnight(self):
        rows = [row("2026-12-18 09:00", -4.2), row("2026-12-18 12:00", 5.0), row("2026-12-18 15:00", -8.8)]
        res = self.b(rows, now="2026-12-18 16:00")
        self.assertIn("daily", self.rules(res))
        daily = [x for x in res["active"] if x["rule"] == "daily"][0]
        self.assertEqual(daily["until"], T.parse_local("2026-12-19 00:00"))
        self.assertNotIn("daily", self.rules(self.b(rows, now="2026-12-19 00:00")))

    def test_daily_limit_includes_equality(self):
        res = self.b([row("2026-12-18 09:00", -8.0)], now="2026-12-18 10:00")
        self.assertIn("daily", self.rules(res))

    def test_weekly_halt_until_monday(self):
        rows = [row("2026-12-14 10:00", -4.0), row("2026-12-15 10:00", 1.0), row("2026-12-16 10:00", -4.0),
                row("2026-12-17 10:00", 1.0), row("2026-12-18 10:00", -4.0)]
        res = self.b(rows, now="2026-12-18 12:00")
        self.assertEqual(self.rules(res), ["weekly"])
        self.assertEqual(res["active"][0]["until"], T.parse_local("2026-12-21 00:00"))  # Monday
        self.assertEqual(self.b(rows, now="2026-12-21 00:00")["active"], [])

    def test_last_week_does_not_count(self):
        rows = [row("2026-12-13 10:00", -9.5), row("2026-12-14 10:00", 1.0)]  # Sunday, then Monday
        self.assertEqual(self.b(rows, now="2026-12-14 12:00")["active"], [])

    def test_unreadable_row_fails_closed(self):
        res = self.b([row("2026-12-18 10:00", -1.0), {"closed": "昨天", "pnl_usdt": "-3"}])
        self.assertEqual(self.rules(res), ["journal"])
        self.assertIn("第 3 列", res["active"][0]["msg"])

    def test_future_rows_ignored(self):
        res = self.b([row("2026-12-19 10:00", -9.0)])
        self.assertEqual(res["active"], [])


class StrictConfig(unittest.TestCase):
    def test_new_rules_cannot_be_loosened(self):
        cfg = T.load_config("/nonexistent.json")
        cfg.update({"cooldown_losses": 5, "cooldown_hours": 2, "daily_loss_usdt": 20, "weekly_loss_usdt": 50})
        c, notes = T.strict_config(cfg)
        self.assertEqual((c["cooldown_losses"], c["cooldown_hours"], c["daily_loss_usdt"], c["weekly_loss_usdt"]),
                         (2, 24, 8.0, 10.0))
        self.assertEqual(len(notes), 4)

    def test_stricter_is_kept(self):
        cfg = T.load_config("/nonexistent.json")
        cfg.update({"cooldown_losses": 1, "cooldown_hours": 48, "daily_loss_usdt": 4, "weekly_loss_usdt": 8})
        c, notes = T.strict_config(cfg)
        self.assertEqual(notes, [])
        self.assertEqual(c["cooldown_losses"], 1)

    def test_zero_losses_is_not_allowed(self):
        cfg = T.load_config("/nonexistent.json")
        cfg["cooldown_losses"] = 0
        self.assertEqual(T.strict_config(cfg)[0]["cooldown_losses"], 2)


class Gate(Base):
    def journal_rows(self, *rows):
        for r in rows:
            journal.append_row(r)

    def test_cooldown_blocks_the_trade(self):
        self.journal_rows(row("2026-12-18 09:00", -3.9), row("2026-12-18 13:00", -3.9))
        rc, out = self.pipeline("SOLUSDT")[risk.__name__]
        self.assertEqual(rc, 2, out)
        self.assertIn("✗ 連虧冷靜", out)
        self.assertIn("2026-12-19 13:00", out)

    def test_weekly_halt_blocks(self):
        self.journal_rows(row("2026-12-15 09:00", -4.0), row("2026-12-16 09:00", 1.0),
                          row("2026-12-17 09:00", -3.5), row("2026-12-17 12:00", 0.5), row("2026-12-18 09:00", -4.0))
        rc, out = self.pipeline("SOLUSDT")[risk.__name__]
        self.assertEqual(rc, 2, out)
        self.assertIn("✗ 單週熔斷", out)

    def test_clean_journal_shows_status(self):
        self.journal_rows(row("2026-12-18 09:00", 8.0))
        rc, out = self.pipeline("SOLUSDT")[risk.__name__]
        self.assertEqual(rc, 0, out)
        self.assertIn("✓ 冷靜期與熔斷：連虧 0 筆", out)

    def test_regime_warns_but_passes(self):
        self.run_main(regime)
        reg = self.tj("state", "regime.json")
        reg["zone"], reg["zone_zh"], reg["score"] = "bear", "偏空", 30.0
        self.wj(reg, "state", "regime.json")
        rc, out = self.pipeline("SOLUSDT")[risk.__name__]
        self.assertEqual(rc, 0, out)
        self.assertIn("！ 大盤狀態：逆大盤（偏空 30.0 分）做多", out)

    def test_no_regime_only_warns(self):
        rc, out = self.pipeline("SOLUSDT")[risk.__name__]
        self.assertEqual(rc, 0, out)
        self.assertIn("！ 大盤狀態：沒有大盤狀態（先跑 trader-regime）", out)


class JournalAndBrief(Base):
    def j(self, *args, now=NOW):
        return self.run_main(journal, *args, offline=None, now=now)

    def test_second_loss_starts_cooldown(self):
        journal.append_row(row("2026-12-18 09:00", -3.9))
        self.j("init", "--balance", "200", "--force")
        self.pipeline("SOLUSDT")
        self.j("open", "--fill", "267.70")
        rc, out = self.j("close", "--price", "264.27", "--reason", "stop", now="2026-12-18 23:00")
        self.assertIn("停止開新單：連虧 2 筆，冷靜到 2026-12-19 23:00", out)
        rc, out = self.j("status", now="2026-12-19 08:00")
        self.assertIn("冷靜到", out)
        rc, out = self.run_main(brief, now="2026-12-19 08:00")
        self.assertIn("**重點：今天不能開新單：連虧 2 筆", out)
        self.assertIn("**觸發中**", out)

    def test_brief_shows_regime(self):
        rc, out = self.run_main(brief)
        self.assertIn("大盤狀態：**偏多**（83.2/100", out)
        self.assertIn("BTC 趨勢 100", out)
        self.assertIn("做空要更挑", out)
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "state", "regime.json")))  # brief only reads

    def test_brief_uses_fresh_regime_file(self):
        self.run_main(regime)
        reg = self.tj("state", "regime.json")
        reg["zone"], reg["zone_zh"], reg["score"] = "neutral", "中性", 55.0
        self.wj(reg, "state", "regime.json")
        rc, out = self.run_main(brief)
        self.assertIn("大盤狀態：**中性**（55.0/100", out)


class OutOfSample(Base):
    def stats(self, *rs):
        return tm.stats([{"r": r, "fees_r": 0, "funding_r": 0, "reason": "time"} for r in rs], T.DEFAULTS)

    def test_stability_verdicts(self):
        good, bad = self.stats(*[0.5, -1, 1, 0.5, 0.2]), self.stats(*[-1, -1, 0.5, -1, -0.5])
        self.assertEqual(tm.stability(good, bad)[0], "overfit")
        self.assertEqual(tm.stability(good, good)[0], "stable")
        self.assertEqual(tm.stability(good, self.stats(0.5, 2, 2, 1, 1))[0], "unstable")
        self.assertEqual(tm.stability(good, self.stats(1, 1))[0], "unknown")

    def test_split_by_open_time(self):
        trades = [{"open": t} for t in (1, 5, 9, 10, 12)]
        ins, oos = tm.split_oos(trades, 10)
        self.assertEqual(([t["open"] for t in ins], [t["open"] for t in oos]), ([1, 5, 9], [10, 12]))

    def test_replay_reports_oos_and_regime(self):
        rc, out = self.run_main(tm, "run", "--symbol", "SOLUSDT", "--setup", "pullback", "--direction", "both",
                                "--json")
        self.assertEqual(rc, 0)
        res = T.json.loads(out)
        o = res["oos"]
        self.assertEqual(o["pct"], 30)
        self.assertEqual(o["in_sample"]["n"] + o["out_of_sample"]["n"], res["stats"]["n"])
        self.assertEqual(o["verdict"], "stable")
        rg = res["by_regime"]
        self.assertEqual(sum(g["n"] for g in rg.values()), res["stats"]["n"])
        self.assertTrue(set(rg) <= {"with", "against", "unclear"})

    def test_text_output(self):
        rc, out = self.run_main(tm, "run", "--symbol", "SOLUSDT", "--setup", "pullback", "--direction", "both")
        self.assertIn("樣本外驗證（最後 30%", out)
        self.assertIn("按大盤（進場時 BTC 日線＋4h 趨勢）：順大盤", out)

    def test_oos_off(self):
        rc, out = self.run_main(tm, "run", "--symbol", "SOLUSDT", "--setup", "pullback", "--oos", "0", "--json")
        self.assertIsNone(T.json.loads(out)["oos"])

    def test_btc_itself(self):
        rc, out = self.run_main(tm, "run", "--symbol", "BTCUSDT", "--setup", "pullback", "--direction", "both",
                                "--json")
        self.assertEqual(rc, 0)
        res = T.json.loads(out)
        if res["stats"]["n"]:  # a BTC pullback needs BTC's own trend, so every trade is with the market
            self.assertEqual(set(res["by_regime"]), {"with"})


if __name__ == "__main__":
    unittest.main()
