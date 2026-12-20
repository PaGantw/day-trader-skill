import unittest

from _load import NOW, T, Base, entry, exit_, tm


def bar(o, h, l, c, t):
    return {"o": o, "h": h, "l": l, "c": c, "T": t}


class Simulate(unittest.TestCase):
    cfg = T.load_config("/nonexistent.json")

    def test_stop_wins_a_bar_that_hits_both(self):
        h1 = [bar(100, 100, 100, 100, 0), bar(100, 105, 97, 101, 1)]
        t = tm.simulate(h1, 0, "long", 100, 98, 104, 12, self.cfg)
        self.assertEqual(t["reason"], "stop")
        self.assertLess(t["r"], -1)  # costs make it worse than -1R

    def test_gap_fills_at_open(self):
        h1 = [bar(100, 100, 100, 100, 0), bar(96, 97, 95, 96, 1)]
        t = tm.simulate(h1, 0, "long", 100, 98, 104, 12, self.cfg)
        self.assertEqual(t["exit"], 96)
        self.assertLess(t["r"], -2)

    def test_time_stop_and_funding_sign(self):
        h1 = [bar(100, 100, 100, 100, 0)] + [bar(100, 101, 99, 100.5, k) for k in range(1, 6)]
        fund = [(2, 0.001)]
        lt = tm.simulate(h1, 0, "long", 100, 98, 104, 3, self.cfg, fund)
        st = tm.simulate(h1, 0, "short", 100, 102, 96, 3, self.cfg, fund)
        self.assertEqual(lt["reason"], "time")
        self.assertGreater(lt["funding_r"], 0)  # longs pay
        self.assertLess(st["funding_r"], 0)  # shorts receive

    def test_stats(self):
        trades = [{"r": x, "fees_r": 0, "funding_r": 0, "reason": "stop" if x < 0 else "target"}
                  for x in (2, -1, -1, -1, 2, -1)]
        s = tm.stats(trades, self.cfg)
        self.assertEqual(s["n"], 6)
        self.assertEqual(s["max_losing_streak"], 3)
        self.assertAlmostEqual(s["win_rate"], 2 / 6.0)
        self.assertAlmostEqual(s["payoff"], 2.0)
        self.assertAlmostEqual(s["max_drawdown_r"], -3.0)
        self.assertIn("樣本太少", tm.sample_note(6))
        self.assertIn("少於 30", tm.sample_note(20))


class Run(Base):
    def test_replay_and_monte_carlo(self):
        self.run_main(entry, "check", "SOLUSDT")
        self.run_main(exit_, "plan")
        rc, out = self.run_main(tm, "run", "--write", "--paths", "2000")
        self.assertEqual(rc, 0)
        r = self.tj("state", "timemachine.json")
        self.assertGreaterEqual(r["stats"]["n"], 30)
        self.assertEqual(r["bars"], 1440)
        mc = r["monte_carlo"]
        self.assertAlmostEqual(mc["target_pct"] + mc["stop_pct"] + mc["time_pct"], 1.0)
        self.assertIn("勝率", out)
        self.assertIn("盈虧比", out)
        self.assertIn("最大連虧", out)
        self.assertIn("模擬不是預測", out)
        # same seed, same answer
        rc, out2 = self.run_main(tm, "run", "--paths", "2000")
        self.assertEqual(out.split("模擬")[0], out2.split("模擬")[0])

    def test_no_triggers_says_so(self):
        rc, out = self.run_main(tm, "run", "--symbol", "XRPUSDT", "--setup", "breakout", "--direction", "both")
        self.assertIn("一次都沒觸發", out)
        self.assertIn("樣本太少", out)

    def test_divergence_notes_oi_window(self):
        rc, out = self.run_main(tm, "run", "--symbol", "LINKUSDT", "--setup", "divergence")
        self.assertIn("30 天", out)


if __name__ == "__main__":
    unittest.main()
