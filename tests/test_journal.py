import os
import unittest

from _load import NOW, T, Base, brief, journal, risk


class Journal(Base):
    def j(self, *args, now=NOW):
        return self.run_main(journal, *args, offline=None, now=now)

    def opened(self, balance=200):
        self.j("init", "--balance", str(balance), "--force")
        self.pipeline("SOLUSDT")
        return self.j("open", "--fill", "267.70")

    def test_open_requires_pass(self):
        self.j("init", "--balance", "200")
        rc, out = self.j("open", "--fill", "267.70")
        self.assertEqual(rc, 2)
        self.assertIn("只記錄 PASS 的單", out)

    def test_open_close_win(self):
        rc, out = self.opened()
        self.assertEqual(rc, 0, out)
        pos = self.tj("positions.json")["open"][0]
        self.assertEqual((pos["symbol"], pos["qty"], pos["stop"]), ("SOLUSDT", 1.06, 264.27))
        self.assertEqual(pos["checks_score"], 5)
        rc, out = self.j("open", "--fill", "267.70")
        self.assertEqual(rc, 2)
        self.assertIn("不加倉", out)
        rc, out = self.j("close", "--price", "274.38", "--reason", "target", now="2026-12-19 02:00")
        self.assertEqual(rc, 0)
        acct = self.tj("account.json")
        self.assertGreater(acct["balance"], 206)
        rows = journal.read_rows()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["followed_plan"], "Y")
        self.assertGreater(float(rows[0]["r_multiple"]), 1.8)
        with open(os.path.join(self.tmp, "journal.csv"), "rb") as f:
            self.assertTrue(f.read(3) == b"\xef\xbb\xbf")  # Excel-friendly
        self.assertEqual(self.tj("positions.json")["open"], [])

    def test_qty_cannot_grow(self):
        self.j("init", "--balance", "200")
        self.pipeline("SOLUSDT")
        rc, out = self.j("open", "--fill", "267.70", "--qty", "2")
        self.assertEqual(rc, 2)

    def test_lock_under_190(self):
        self.opened(balance=192)
        rc, out = self.j("close", "--price", "264.27", "--reason", "stop", now="2026-12-19 02:00")
        self.assertIn("停止交易一週", out)
        acct = self.tj("account.json")
        self.assertLess(acct["balance"], 190)
        self.assertEqual(acct["locked_until"], T.parse_local("2026-12-19 02:00") + 7 * T.D1)
        rc, out = self.j("status", now="2026-12-20 10:00")
        self.assertIn("停止交易中", out)
        rc, out = self.run_main(brief, now="2026-12-20 10:00")
        self.assertIn("今天不能交易", out)

    def test_manual_exit_is_flagged(self):
        self.opened()
        self.j("close", "--price", "268.5", "--reason", "manual", "--note", "怕了", now="2026-12-19 01:00")
        rows = journal.read_rows()
        self.assertEqual(rows[0]["followed_plan"], "N")
        self.assertIn("怕了", rows[0]["note"])
        rc, out = self.j("review")
        self.assertIn("沒照計畫的 1 筆", out)
        self.assertIn("少於 30", out)

    def test_review_stats(self):
        rows = []
        for k, r in enumerate([2.0, -1.0, -1.0, 2.0]):
            journal.append_row({"id": k, "closed": "2026-12-1%d 10:00" % k, "symbol": "X", "setup": "pullback",
                                "direction": "long", "reason": "target" if r > 0 else "stop",
                                "pnl_usdt": r * 4, "r_multiple": r, "followed_plan": "Y", "note": ""})
        rv = journal.review(journal.read_rows())
        self.assertEqual(rv["n"], 4)
        self.assertAlmostEqual(rv["win_rate"], 0.5)
        self.assertAlmostEqual(rv["payoff"], 2.0)
        self.assertEqual(rv["max_losing_streak"], 2)
        self.assertAlmostEqual(rv["pnl"], 8.0)


if __name__ == "__main__":
    unittest.main()
