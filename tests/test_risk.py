import unittest

from _load import NOW, T, Base, risk, ticket


class Gate(Base):
    def verdict(self):
        return self.tj("state", "risk.json")["verdicts"][0]

    def test_sol_passes(self):
        outs = self.pipeline("SOLUSDT")
        rc, out = outs[risk.__name__]
        self.assertEqual(rc, 0, out)
        v = self.verdict()
        self.assertEqual(v["verdict"], "PASS")
        self.assertEqual(v["fingerprint"], T.fingerprint(self.tj("orders.json")["orders"][0]))
        self.assertIn("不代表會獲利", out)

    def test_one_position_only(self):
        self.wj({"open": [{"symbol": "BTCUSDT", "direction": "long"}]}, "positions.json")
        rc, out = self.pipeline("SOLUSDT")[risk.__name__]
        self.assertEqual(rc, 2)
        self.assertIn("同時只有一單", out)

    def test_no_adding_same_symbol(self):
        self.wj({"open": [{"symbol": "SOLUSDT", "direction": "long"}]}, "positions.json")
        rc, out = self.pipeline("SOLUSDT")[risk.__name__]
        self.assertIn("不加倉、不攤平", out)

    def test_balance_under_190_blocks(self):
        self.wj({"balance": 189.5}, "account.json")
        rc, out = self.pipeline("SOLUSDT")[risk.__name__]
        self.assertEqual(rc, 2)
        self.assertIn("停一週", out)

    def test_lock_blocks(self):
        self.wj({"balance": 195.0, "locked_until": T.parse_local(NOW) + T.D1}, "account.json")
        rc, out = self.pipeline("SOLUSDT")[risk.__name__]
        self.assertEqual(rc, 2)
        self.assertIn("停止交易到", out)

    def test_eth_not_triggered_and_3_checks(self):
        self.pipeline("ETHUSDT", upto="budget")
        rc, out = self.run_main(risk)
        self.assertEqual(rc, 2)
        reasons = " ".join(self.verdict()["reasons"])
        self.assertIn("3/5", reasons)
        self.assertIn("不是做多觸發", reasons)

    def test_loss_over_4u(self):
        self.pipeline("SOLUSDT", upto="budget")
        of = self.tj("orders.json")
        of["orders"][0]["qty"] = 2.0
        self.wj(of, "orders.json")
        rc, out = self.run_main(risk)
        self.assertEqual(rc, 2)
        self.assertIn("單筆風險", " ".join(c["check"] for c in self.verdict()["checks"] if not c["ok"]))

    def test_chase_blocked_when_thin(self):
        self.wj({"weekend_days": [4]}, "config.json")  # Friday counts as weekend here
        self.pipeline("SOLUSDT", upto="budget")
        rc, out = self.run_main(risk, "--price", "269.5")
        self.assertEqual(rc, 2)
        self.assertIn("不追價", " ".join(self.verdict()["reasons"]))

    def test_chase_only_warns_on_weekday(self):
        self.pipeline("SOLUSDT", upto="budget")
        rc, out = self.run_main(risk, "--price", "269.5")
        self.assertEqual(rc, 0)
        self.assertIn("！ 不追價", out)

    def test_stale_signal(self):
        self.pipeline("SOLUSDT", upto="budget")
        rc, out = self.run_main(risk, now="2026-12-18 22:10")
        self.assertEqual(rc, 2)
        self.assertIn("重跑 trader-entry", out)

    def test_rules_cannot_be_loosened(self):
        self.wj({"risk_per_trade_usdt": 10, "min_checks": 2, "min_balance_usdt": 100}, "config.json")
        self.pipeline("SOLUSDT", upto="budget")
        rc, out = self.run_main(risk)
        notes = self.tj("state", "risk.json")["config_notes"]
        self.assertEqual(len(notes), 3)
        self.assertIn("比硬規則寬", out)
        self.assertEqual(rc, 2)  # sized to 10 U, the hard 4 U rule blocks it

    def test_missing_checklist(self):
        self.pipeline("SOLUSDT", upto="budget")
        import os
        os.remove(os.path.join(self.tmp, "derivs.json"))
        rc, out = self.run_main(risk)
        self.assertIn("trader-derivs", out)


class Ticket(Base):
    def test_slip(self):
        self.pipeline("SOLUSDT")
        rc, out = self.run_main(ticket)
        self.assertEqual(rc, 0)
        for s in ("逐倉", "3x", "限價 開多", "267.64", "1.06", "止盈 274.38", "止損 264.27", "標記價格",
                  "2026-12-19 09:00", "不會替你下單"):
            self.assertIn(s, out)
        import os
        self.assertTrue(os.path.exists(os.path.join(self.tmp, "ticket.txt")))

    def test_short_slip(self):
        self.pipeline("LINKUSDT")
        rc, out = self.run_main(ticket)
        self.assertIn("限價 開空", out)

    def test_blocked_no_slip(self):
        self.wj({"open": [{"symbol": "BTCUSDT", "direction": "long"}]}, "positions.json")
        self.pipeline("SOLUSDT")
        rc, out = self.run_main(ticket)
        self.assertEqual(rc, 2)
        self.assertIn("不出單", out)
        self.assertNotIn("限價 開多", out)

    def test_edited_after_risk(self):
        self.pipeline("SOLUSDT")
        of = self.tj("orders.json")
        of["orders"][0]["stop"] = 250.0
        self.wj(of, "orders.json")
        rc, out = self.run_main(ticket)
        self.assertEqual(rc, 2)
        self.assertIn("被改過", out)

    def test_old_risk_result(self):
        self.pipeline("SOLUSDT")
        rc, out = self.run_main(ticket, now="2026-12-18 21:40")
        self.assertIn("超過 30 分鐘", out)


if __name__ == "__main__":
    unittest.main()
