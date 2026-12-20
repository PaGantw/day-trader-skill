import unittest

from _load import NOW, T, Base, entry, exit_


class Plan(Base):
    def test_plan_from_signal(self):
        self.run_main(entry, "check", "SOLUSDT")
        rc, out = self.run_main(exit_, "plan")
        self.assertEqual(rc, 0)
        p = self.tj("plan.json")
        self.assertEqual(p["entry"], 267.64)
        self.assertEqual(p["stop"], 264.27)  # structure stop, rounded down to the 0.01 tick
        self.assertAlmostEqual(p["target"], 274.38)  # 2R, rounded toward entry
        self.assertGreaterEqual(p["reward_risk"], 1.99)
        self.assertEqual(p["time_stop_local"], "2026-12-19 09:00")
        self.assertEqual(p["entry_valid_until_local"], "2026-12-18 22:00")
        self.assertIn("時間止損", out)

    def test_short_plan(self):
        self.run_main(entry, "check", "LINKUSDT")
        self.run_main(exit_, "plan", "--target-r", "2.5", "--time-bars", "8")
        p = self.tj("plan.json")
        self.assertGreater(p["stop"], p["entry"])
        self.assertLess(p["target"], p["entry"])
        self.assertAlmostEqual(p["reward_risk"], 2.5, places=1)
        self.assertEqual(p["time_stop_bars"], 8)

    def test_atr_fallback(self):
        cfg = T.load_config("/nonexistent.json")
        sig = {"symbol": "X", "direction": "long", "state": "triggered", "trigger_close": 100.0,
               "suggested_stop": 99.9, "atr1h": 1.0, "bar_close": T.parse_local(NOW)}
        p = exit_.make_plan(sig, cfg, {"tick": 0.01})
        self.assertEqual(p["stop_method"], "atr")
        self.assertAlmostEqual(p["stop"], 98.5)
        self.assertIn("太近", p["notes"][0])
        sig["suggested_stop"] = 90.0
        self.assertIn("太遠", exit_.make_plan(sig, cfg, {"tick": 0.01})["notes"][0])

    def test_refuses_expired_signal(self):
        self.wj({"symbol": "SOLUSDT", "state": "expired", "state_zh": "作廢", "reasons": ["x"]}, "signal.json")
        rc, out = self.run_main(exit_, "plan")
        self.assertEqual(rc, 2)

    def test_waiting_signal_preplans(self):
        self.run_main(entry, "check", "ETHUSDT", "--setup", "breakout")
        rc, out = self.run_main(exit_, "plan")
        self.assertEqual(rc, 0)
        self.assertIn("預先計畫", out)


class Trail(Base):
    POS = {"symbol": "SOLUSDT", "direction": "long", "stop": 264.27, "tick": 0.01}

    def test_rules(self):
        ok, msg = exit_.trail(dict(self.POS), 260.0)
        self.assertFalse(ok)
        self.assertIn("只能往上移", msg)
        ok, msg = exit_.trail(dict(self.POS), 270.0, mark=269.0)
        self.assertFalse(ok)
        self.assertIn("越過現價", msg)
        self.assertTrue(exit_.trail(dict(self.POS), 266.0, mark=269.0)[0])
        short = {"symbol": "X", "direction": "short", "stop": 19.0}
        self.assertFalse(exit_.trail(short, 19.5)[0])
        self.assertTrue(exit_.trail(short, 18.9, mark=18.5)[0])

    def test_cli_updates_position(self):
        pos = dict(self.POS, id="p1", entry=267.7, qty=1.0)
        self.wj({"open": [pos]}, "positions.json")
        rc, out = self.run_main(exit_, "trail", "--stop", "263", "--price", "268")
        self.assertEqual(rc, 2)
        self.assertEqual(self.tj("positions.json")["open"][0]["stop"], 264.27)
        rc, out = self.run_main(exit_, "trail", "--stop", "266.5", "--price", "268")
        self.assertEqual(rc, 0)
        p = self.tj("positions.json")["open"][0]
        self.assertEqual(p["stop"], 266.5)
        self.assertEqual(p["stop_history"][-1]["from"], 264.27)


if __name__ == "__main__":
    unittest.main()
