import unittest

from _load import NOW, T, Base, scan


class Universe(Base):
    def test_liquidity_filter(self):
        rc, out = self.run_main(scan, "universe")
        self.assertEqual(rc, 0)
        u = self.tj("universe.json")
        self.assertEqual(u["total"], 11)
        self.assertEqual(u["kept"], 6)
        dropped = {ex for d in u["dropped"].values() for ex in d["examples"]}
        self.assertEqual(dropped, {"THINUSDT", "WIDEUSDT", "NEWUSDT", "BTCUSDT_261225", "OLDUSDT"})
        self.assertIn("上市未滿 30 天", out)
        sol = [r for r in u["symbols"] if r["symbol"] == "SOLUSDT"][0]
        self.assertEqual(sol["rules"]["step"], 0.01)
        self.assertEqual(sol["rules"]["tick"], 0.01)

    def test_blocked_list(self):
        self.wj({"blocked": ["DOGEUSDT"]}, "config.json")
        self.run_main(scan, "universe")
        self.assertNotIn("DOGEUSDT", [r["symbol"] for r in self.tj("universe.json")["symbols"]])


class Scan(Base):
    def test_top5_ranked_with_reasons(self):
        rc, out = self.run_main(scan, "scan")
        self.assertEqual(rc, 0)
        wl = self.tj("watchlist.json")
        top = [(h["symbol"], h["setup"], h["state"]) for h in wl["hits"]]
        self.assertEqual(len(top), 5)
        self.assertEqual(top[0], ("XRPUSDT", "breakout", "trigger"))
        self.assertEqual(top[1], ("SOLUSDT", "pullback", "trigger"))
        self.assertEqual(top[2], ("LINKUSDT", "divergence", "trigger"))
        self.assertNotIn("DOGEUSDT", [h["symbol"] for h in wl["hits"]])  # 6 scanned, 5 listed
        self.assertEqual(len(wl["all"]), 6)
        self.assertTrue(all(h["reasons"] for h in wl["hits"]))
        self.assertEqual(T.fmt(wl["data_until"]), "2026-12-18 21:00")
        self.assertIn("1h 收盤", out)
        self.assertIn("不是買賣建議", out)
        scores = [h["score"] for h in wl["hits"]]
        self.assertEqual(scores, sorted(scores, reverse=True))

    def test_symbols_subset_and_no_write(self):
        rc, out = self.run_main(scan, "scan", "--symbols", "SOLUSDT,ETHUSDT", "--no-write")
        self.assertEqual(rc, 0)
        self.assertIn("SOLUSDT", out)
        import os
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "watchlist.json")))

    def test_weekend_warning(self):
        self.wj({"weekend_days": [4]}, "config.json")  # pretend Friday is weekend
        rc, out = self.run_main(scan, "scan")
        self.assertIn("不追價", out)


if __name__ == "__main__":
    unittest.main()
