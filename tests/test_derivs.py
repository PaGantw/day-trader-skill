import os
import shutil
import unittest

from _load import FIX, Base, derivs, entry


class Derivs(Base):
    def test_sol_five_of_five(self):
        self.run_main(entry, "check", "SOLUSDT")
        rc, out = self.run_main(derivs)
        self.assertEqual(rc, 0)
        d = self.tj("derivs.json")
        self.assertEqual((d["score"], d["pass"]), (5, True))
        self.assertEqual([c["result"] for c in d["checks"]], ["✓"] * 5)
        for k, it in d["items"].items():
            self.assertTrue(it["time_local"] and it["source"].endswith(it["source"].split()[-1]), k)
        self.assertIn("爆倉", out)
        self.assertIn("ETF", out)
        self.assertIn("資料不足", out)

    def test_xrp_crowded_ratio_still_passes_4(self):
        self.run_main(entry, "check", "XRPUSDT")
        rc, out = self.run_main(derivs)
        d = self.tj("derivs.json")
        self.assertEqual(d["score"], 4)
        self.assertEqual(d["checks"][4]["result"], "✗")
        self.assertEqual(rc, 0)

    def test_eth_fails(self):
        self.run_main(entry, "check", "ETHUSDT", "--setup", "breakout")
        rc, out = self.run_main(derivs)
        d = self.tj("derivs.json")
        self.assertEqual(rc, 2)
        self.assertFalse(d["pass"])
        self.assertEqual(d["checks"][2]["result"], "✗")  # funding 0.04% crowded for longs
        self.assertIn("不可進場", out)

    def test_link_short_counter_trend(self):
        self.run_main(entry, "check", "LINKUSDT")
        self.run_main(derivs)
        d = self.tj("derivs.json")
        self.assertEqual(d["direction"], "short")
        self.assertEqual(d["checks"][0]["result"], "✗")
        self.assertEqual(d["score"], 4)

    def test_missing_data_is_unknown_not_scored(self):
        fx = os.path.join(self.tmp, "fx")
        shutil.copytree(FIX, fx)
        os.remove(os.path.join(fx, "topLongShortPositionRatio_SOLUSDT_1h.json"))
        self.run_main(entry, "check", "SOLUSDT", offline=fx)
        rc, out = self.run_main(derivs, offline=fx)
        d = self.tj("derivs.json")
        self.assertEqual(d["checks"][4]["result"], "？")
        self.assertEqual((d["score"], d["unknown"]), (4, 1))
        self.assertIn("資料不足不計分", out)

    def test_needs_direction(self):
        rc, out = self.run_main(derivs, "BTCUSDT")
        self.assertEqual(rc, 1)
        self.assertIn("方向", out)


if __name__ == "__main__":
    unittest.main()
