import os
import unittest

from _load import FIX, NOW, T, Base


class Indicators(unittest.TestCase):
    def test_sma_ema(self):
        v = [1, 2, 3, 4, 5, 6]
        self.assertEqual(T.sma(v, 3)[:3], [None, None, 2.0])
        self.assertEqual(T.sma(v, 3)[-1], 5.0)
        e = T.ema(v, 3)
        self.assertEqual(e[2], 2.0)
        self.assertAlmostEqual(e[3], 3.0)
        self.assertEqual(T.ema([1, 2], 3), [None, None])

    def test_atr_wilder(self):
        bars = [{"h": 11, "l": 9, "c": 10}] * 20
        a = T.atr(bars, 14)
        self.assertIsNone(a[13])
        self.assertAlmostEqual(a[14], 2.0)
        self.assertAlmostEqual(a[-1], 2.0)


class Numbers(unittest.TestCase):
    def test_to_step(self):
        self.assertEqual(T.to_step(1.0699, 0.01), 1.06)
        self.assertEqual(T.to_step(120.69, 0.1), 120.6)
        self.assertEqual(T.to_step(264.2733, 0.01, "down"), 264.27)
        self.assertEqual(T.to_step(19.0313, 0.001, "up"), 19.032)
        self.assertEqual(T.decimals(0.0001), 4)
        self.assertEqual(T.fmt_price(267.6444, 0.01), "267.64")

    def test_liq_price(self):
        # long 3x, mmr 2%: liq = e*(1-1/3)/(1-0.02)
        self.assertAlmostEqual(T.liq_price(100, "long", 3, 0.02), 100 * (2 / 3.0) / 0.98)
        self.assertAlmostEqual(T.liq_price(100, "short", 2, 0.02), 100 * 1.5 / 1.02)
        self.assertLess(T.liq_price(100, "long", 10, 0.02), T.liq_price(100, "long", 20, 0.02))

    def test_loss_per_unit_includes_costs(self):
        cfg = T.load_config("/nonexistent.json")
        lpu = T.loss_per_unit(100.0, 99.0, cfg)
        self.assertAlmostEqual(lpu, 1.0 + 100 * 0.0007 + 99 * 0.0007)

    def test_r_multiple(self):
        self.assertAlmostEqual(T.r_multiple("long", 100, 98, 104), 2.0)
        self.assertAlmostEqual(T.r_multiple("short", 100, 102, 103), -1.5)


class Time(unittest.TestCase):
    def test_parse_and_fmt(self):
        ms = T.parse_local(NOW)
        self.assertEqual(T.fmt(ms), NOW)
        self.assertEqual(T.fmt_utc(ms), "2026-12-18 13:05 UTC")
        # Binance closeTime xx:59:59.999 shows as the round hour
        self.assertEqual(T.fmt(T.parse_local("2026-12-18 21:00") - 1), "2026-12-18 21:00")

    def test_session(self):
        cfg = T.load_config("/nonexistent.json")
        fri = T.session(T.parse_local("2026-12-18 21:05"), cfg)
        sat = T.session(T.parse_local("2026-12-19 21:05"), cfg)
        dawn = T.session(T.parse_local("2026-12-17 06:30"), cfg)
        self.assertFalse(fri["thin"])
        self.assertTrue(sat["weekend"])
        self.assertTrue(dawn["thin"])
        self.assertTrue(T.session(T.parse_local(NOW), cfg, quote_volume=5e7)["thin"])


class Data(Base):
    def test_fixture_key(self):
        self.assertEqual(T.fixture_key("/fapi/v1/klines", {"symbol": "BTCUSDT", "interval": "1h", "limit": 5}),
                         "klines_BTCUSDT_1h.json")
        self.assertEqual(T.fixture_key("/fapi/v1/ticker/24hr", {}), "ticker_24hr.json")
        self.assertEqual(T.fixture_key("/futures/data/openInterestHist", {"symbol": "X", "period": "1h"}),
                         "openInterestHist_X_1h.json")

    def test_offline_filters_like_binance(self):
        c = T.Client(offline=FIX)
        now = T.parse_local(NOW)
        rows = c.get("/fapi/v1/klines", {"symbol": "SOLUSDT", "interval": "1h", "limit": 5, "endTime": now})
        self.assertEqual(len(rows), 5)
        self.assertLessEqual(rows[-1][0], now)
        bars = T.fetch_bars(c, "SOLUSDT", "1h", 3000, now)
        self.assertTrue(all(b["T"] < now for b in bars))  # the forming bar is dropped
        self.assertEqual(T.fmt(bars[-1]["T"]), "2026-12-18 21:00")
        self.assertGreater(len(bars), 1500)  # paged past 1500

    def test_symbol_fallback_and_missing(self):
        c = T.Client(offline=FIX)
        p = c.get("/fapi/v1/premiumIndex", {"symbol": "SOLUSDT"})
        self.assertEqual(p["symbol"], "SOLUSDT")
        with self.assertRaises(T.DataError) as e:
            c.get("/fapi/v1/klines", {"symbol": "NOPEUSDT", "interval": "1h"})
        self.assertIn("資料不足", str(e.exception))

    def test_record_then_offline(self):
        rec = os.path.join(self.tmp, "rec")
        c = T.Client(offline=FIX)
        c.record = rec
        T.save_json(os.path.join(rec, "x.json"), [1])
        self.assertTrue(os.path.exists(os.path.join(rec, "x.json")))

    def test_config_merge(self):
        self.wj({"risk_per_trade_usdt": 3.0, "mmr": {"SOLUSDT": 0.01}, "_comment": "x"}, "config.json")
        cfg = T.load_config()
        self.assertEqual(cfg["risk_per_trade_usdt"], 3.0)
        self.assertEqual(cfg["mmr"]["SOLUSDT"], 0.01)
        self.assertEqual(cfg["mmr"]["BTCUSDT"], 0.004)
        self.assertNotIn("_comment", cfg)

    def test_fingerprint_and_table(self):
        self.assertEqual(T.fingerprint({"a": 1, "b": 2}), T.fingerprint({"b": 2, "a": 1}))
        self.assertNotEqual(T.fingerprint({"a": 1}), T.fingerprint({"a": 2}))
        self.assertEqual(T.width("做多A"), 5)
        lines = T.table([["做多", "1"]], ["方向", "n"]).splitlines()
        self.assertEqual(lines[1], "做多  1")


class Setups(Base):
    def market(self, sym, now=NOW):
        cfg = T.load_config("/nonexistent.json")
        m, meta = T.build_market(T.Client(offline=FIX), sym, T.parse_local(now), cfg)
        return m, len(m.h1) - 1

    def test_each_setup_fires_on_its_fixture(self):
        m, i = self.market("SOLUSDT")
        self.assertEqual(m.at(i, "pullback")["state"], "trigger")
        m, i = self.market("XRPUSDT")
        s = m.at(i, "breakout")
        self.assertEqual((s["state"], s["direction"]), ("trigger", "long"))
        m, i = self.market("LINKUSDT")
        s = m.at(i, "divergence")
        self.assertEqual((s["state"], s["direction"]), ("trigger", "short"))
        self.assertLess(s["oi_12h"], 0)

    def test_only_past_data(self):
        # one hour earlier the SOL pullback had not reclaimed yet
        m, i = self.market("SOLUSDT", "2026-12-18 20:05")
        self.assertNotEqual(m.at(i, "pullback")["state"], "trigger")

    def test_trend_filter(self):
        m, i = self.market("DOGEUSDT")
        d, info = m.trend(i)
        self.assertIsNone(d)
        self.assertNotEqual(info["day"], info["h4"])


if __name__ == "__main__":
    unittest.main()
