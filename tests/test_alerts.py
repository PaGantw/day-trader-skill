import unittest

from _load import NOW, T, Base, alerts, brief, scan

POS = {"id": "p1", "symbol": "SOLUSDT", "direction": "long", "entry": 267.7, "qty": 1.06, "stop": 264.27,
       "stop_plan": 264.27, "target": 274.38, "tick": 0.01, "opened": T.parse_local(NOW),
       "opened_local": NOW, "time_stop": T.parse_local("2026-12-19 09:00"), "time_stop_local": "2026-12-19 09:00"}


class Alerts(Base):
    def test_quiet_then_stop_once(self):
        self.wj({"open": [POS]}, "positions.json")
        rc, out = self.run_main(alerts, "check")
        self.assertEqual(rc, 1)
        self.assertIn("沒有新提醒", out)
        rc, out = self.run_main(alerts, "check", "--price", "264.0")
        self.assertEqual(rc, 0)
        self.assertIn("止損 264.27 已被觸及", out)
        rc, out = self.run_main(alerts, "check", "--price", "264.0")
        self.assertEqual(rc, 1)  # rings once

    def test_target_and_time(self):
        self.wj({"open": [POS]}, "positions.json")
        rc, out = self.run_main(alerts, "check", "--price", "275", now="2026-12-19 09:10")
        self.assertIn("止盈", out)
        self.assertIn("時間止損", out)

    def test_near_stop_and_breakeven_hint(self):
        self.assertTrue(any(k == "near_stop" for k, _ in alerts.position_alerts(POS, [], 265.0, T.parse_local(NOW), {})))
        self.assertTrue(any(k == "one_r" for k, _ in alerts.position_alerts(POS, [], 271.2, T.parse_local(NOW), {})))

    def test_custom(self):
        self.run_main(alerts, "add", "BTCUSDT", "--above", "90000", "--note", "關卡")
        rc, out = self.run_main(alerts, "list")
        self.assertIn("關卡", out)
        rc, out = self.run_main(alerts, "check")
        self.assertEqual(rc, 0)
        self.assertIn("BTCUSDT 現價", out)
        rc, out = self.run_main(alerts, "check")
        self.assertEqual(rc, 1)


class Brief(Base):
    def test_brief_after_scan(self):
        self.run_main(scan, "scan")
        rc, out = self.run_main(brief, "--write")
        self.assertEqual(rc, 0)
        lines = [l for l in out.splitlines() if l.strip()]
        self.assertTrue(lines[1].startswith("**重點：可以交易。首選 XRPUSDT"))
        for s in ("## 大盤", "BTCUSDT", "## 持倉", "## 今日候選", "## 風控狀態", "約 3 筆 4 U"):
            self.assertIn(s, out)
        import os
        self.assertTrue(os.path.exists(os.path.join(self.tmp, "briefs", "2026-12-18.md")))

    def test_brief_with_position(self):
        self.wj({"open": [POS]}, "positions.json")
        rc, out = self.run_main(brief)
        self.assertIn("只管理這一單", out)
        self.assertIn("浮動 +", out)

    def test_brief_without_scan(self):
        rc, out = self.run_main(brief)
        self.assertIn("先跑 trader-scanner", out)


if __name__ == "__main__":
    unittest.main()
