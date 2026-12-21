"""Live check against Binance. Skipped unless LIVE=1 (run it on your own computer):

    LIVE=1 python3 -m unittest discover -s tests -p test_live.py -v        (Windows: set LIVE=1)
"""
import os
import unittest

from _load import T


@unittest.skipUnless(os.environ.get("LIVE") == "1", "set LIVE=1 to hit Binance")
class Live(unittest.TestCase):
    def setUp(self):
        self.c = T.Client()
        self.now = T.now_ms()

    def test_exchange_info_and_rules(self):
        info = self.c.get("/fapi/v1/exchangeInfo")
        perps = [s for s in info["symbols"] if s["contractType"] == "PERPETUAL" and s["quoteAsset"] == "USDT"]
        self.assertGreater(len(perps), 100)
        r = T.symbol_rules([s for s in perps if s["symbol"] == "BTCUSDT"][0])
        self.assertTrue(r["tick"] and r["step"] and r["min_notional"])

    def test_klines_closed_only(self):
        bars = T.fetch_bars(self.c, "BTCUSDT", "1h", 200, self.now)
        self.assertEqual(len(bars), 200)
        self.assertTrue(all(b["T"] < self.now for b in bars))
        self.assertLess(self.now - bars[-1]["T"], 2 * T.H1)

    def test_derivs_endpoints(self):
        p = {"symbol": "BTCUSDT", "period": "1h", "limit": 5}
        for path, key in (("/futures/data/openInterestHist", "sumOpenInterest"),
                          ("/futures/data/topLongShortPositionRatio", "longShortRatio"),
                          ("/futures/data/globalLongShortAccountRatio", "longShortRatio"),
                          ("/futures/data/takerlongshortRatio", "buySellRatio")):
            rows = self.c.get(path, p)
            self.assertTrue(rows and key in rows[-1], path)
        self.assertIn("lastFundingRate", self.c.get("/fapi/v1/premiumIndex", {"symbol": "BTCUSDT"}))
        self.assertIn("openInterest", self.c.get("/fapi/v1/openInterest", {"symbol": "BTCUSDT"}))

    def test_market_rules_run(self):
        cfg = T.load_config("/nonexistent.json")
        m, meta = T.build_market(self.c, "BTCUSDT", self.now, cfg)
        i = len(m.h1) - 1
        for s in T.SETUPS:
            self.assertIn(m.at(i, s)["state"], ("trigger", "armed", "none", "invalid", "nodata"))

    def test_market_regime(self):
        cfg = T.load_config("/nonexistent.json")
        reg = T.market_regime(self.c, self.now, cfg)
        self.assertIn(reg["zone"], ("bull", "neutral", "bear"), reg["notes"])
        self.assertGreaterEqual(len(reg["symbols"]), cfg["regime_min_symbols"])
        self.assertIsNotNone(reg["funding"])


if __name__ == "__main__":
    unittest.main()
