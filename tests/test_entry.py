import unittest

from _load import NOW, T, Base, entry


class Entry(Base):
    def test_triggered_on_closed_bar(self):
        rc, out = self.run_main(entry, "check", "SOLUSDT")
        self.assertEqual(rc, 0)
        s = self.tj("signal.json")
        self.assertEqual((s["state"], s["setup"], s["direction"]), ("triggered", "pullback", "long"))
        self.assertEqual(s["bar_close_local"], "2026-12-18 21:00")  # not the 21:00-22:00 bar still forming
        self.assertLess(s["suggested_stop"], s["trigger_close"])
        self.assertIn("觸發", out)
        self.assertIn("正在走的那根不算", out)

    def test_waiting(self):
        rc, out = self.run_main(entry, "check", "ETHUSDT", "--setup", "breakout")
        self.assertEqual(rc, 3)
        s = self.tj("signal.json")
        self.assertEqual(s["state"], "waiting")
        self.assertEqual(s["next_close_local"], "2026-12-18 22:00")

    def test_earlier_trigger_still_near(self):
        # one bar later: the 21:00 trigger is still within chase distance
        rc, out = self.run_main(entry, "check", "SOLUSDT", "--setup", "pullback", now="2026-12-18 22:05")
        s = self.tj("signal.json")
        self.assertEqual(s["state"], "triggered")
        self.assertEqual(s["bar_close_local"], "2026-12-18 21:00")
        self.assertIn("已觸發", s["reasons"][0])

    def test_missed_trigger_is_not_chased(self):
        m_cfg = T.load_config("/nonexistent.json")
        m_cfg["chase_atr"] = 0.0001
        m, _ = T.build_market(T.Client(offline=__import__("_load").FIX), "SOLUSDT",
                              T.parse_local("2026-12-18 22:05"), m_cfg)
        sig = entry.judge(m, "pullback", m_cfg)
        self.assertEqual(sig["state"], "expired")  # moved 0.21 ATR past a 0.0001 ATR limit
        self.assertIn("錯過不追", sig["reasons"][0])

    def test_stale_data(self):
        rc, out = self.run_main(entry, "check", "SOLUSDT", now="2026-12-18 23:30")
        s = self.tj("signal.json")
        self.assertEqual(s["state"], "nodata")
        self.assertIn("沒有更新", s["reasons"][0])

    def test_expiry_after_scan(self):
        armed = T.parse_local(NOW) - 13 * T.H1
        self.wj({"as_of": armed, "hits": [{"symbol": "ETHUSDT", "setup": "breakout", "direction": "long"}]},
                "watchlist.json")
        rc, out = self.run_main(entry, "check", "ETHUSDT")
        self.assertEqual(rc, 2)
        self.assertIn("逾時作廢", self.tj("signal.json")["reasons"][0])


if __name__ == "__main__":
    unittest.main()
