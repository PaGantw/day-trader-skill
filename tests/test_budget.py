import unittest

from _load import NOW, T, Base, size


PLAN = {"symbol": "SOLUSDT", "direction": "long", "entry": 267.64, "stop": 264.27, "target": 274.38,
        "time_stop": 0, "time_stop_local": "x", "setup": "pullback", "signal_bar_close": 1}
RULES = {"tick": 0.01, "step": 0.01, "min_qty": 0.01, "min_notional": 5.0}


class Size(unittest.TestCase):
    cfg = T.load_config("/nonexistent.json")

    def test_four_u_risk(self):
        o = size.size(dict(PLAN), RULES, self.cfg, 200.0)
        self.assertEqual(o["qty"], 1.06)
        self.assertLessEqual(o["est_loss_usdt"], 4.0)
        self.assertGreater(o["est_loss_usdt"], 3.6)
        self.assertEqual(o["leverage"], 3)  # lowest leverage with margin <= 50% of 200 U
        self.assertLessEqual(o["margin"], 100.0)
        self.assertGreaterEqual(o["liq_distance_x"], 2.0)
        self.assertEqual(o["side"], "BUY")
        self.assertEqual(o["problems"], [])

    def test_unit_too_big(self):
        o = size.size(dict(PLAN), dict(RULES, step=10, min_qty=10), self.cfg, 200.0)
        self.assertEqual(o["qty"], 0)
        self.assertIn("最小下單量", o["problems"][0])

    def test_tight_stop_needs_too_much_margin(self):
        p = dict(PLAN, stop=267.10)  # 0.2% stop -> ~1400 U notional
        o = size.size(p, RULES, self.cfg, 200.0)
        self.assertTrue(any("保證金" in x for x in o["problems"]))

    def test_liquidation_too_close(self):
        cfg = dict(self.cfg, max_margin_pct=5.0, mmr={}, mmr_default=0.08)
        p = dict(PLAN, stop=250.0)
        o = size.size(p, RULES, cfg, 200.0)
        self.assertTrue(any("強平" in x for x in o["problems"]))

    def test_short_side(self):
        p = dict(PLAN, direction="short", entry=18.667, stop=19.032, target=17.938)
        o = size.size(p, dict(RULES, tick=0.001), self.cfg, 200.0)
        self.assertEqual(o["side"], "SELL")
        self.assertGreater(o["liq_est"], o["stop"])


class Cli(Base):
    def test_writes_orders(self):
        self.wj(PLAN, "plan.json")
        rc, out = self.run_main(size)
        self.assertEqual(rc, 0)
        o = self.tj("orders.json")["orders"][0]
        self.assertEqual(o["qty"], 1.06)
        self.assertIn("逐倉", out)
        self.assertIn("估算", out)

    def test_balance_from_account(self):
        self.wj(PLAN, "plan.json")
        self.wj({"balance": 120.0}, "account.json")
        self.run_main(size)
        o = self.tj("orders.json")["orders"][0]
        self.assertLessEqual(o["margin"], 60.0)
        self.assertEqual(o["balance"], 120.0)


if __name__ == "__main__":
    unittest.main()
