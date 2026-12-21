import ast
import filecmp
import json
import os
import re
import unittest
import zipfile

from _load import ROOT, T

SKILLS = sorted(d for d in os.listdir(ROOT) if d.startswith("trader-"))
STDLIB = {"argparse", "bisect", "copy", "csv", "contextlib", "datetime", "decimal", "gzip", "hashlib", "io",
          "json", "math", "os", "random", "re", "shutil", "subprocess", "sys", "tempfile", "time", "unicodedata",
          "unittest", "urllib", "zipfile", "importlib", "ast", "filecmp", "trader_lib", "_load"}


class Repo(unittest.TestCase):
    def test_twelve_skills(self):
        self.assertEqual(SKILLS, ["trader-alerts", "trader-brief", "trader-budget", "trader-derivs", "trader-entry",
                                  "trader-exit", "trader-journal", "trader-regime", "trader-risk", "trader-scanner", "trader-ticket",
                                  "trader-timemachine"])

    def test_skill_md_frontmatter(self):
        for s in SKILLS:
            with open(os.path.join(ROOT, s, "SKILL.md"), encoding="utf-8") as f:
                txt = f.read()
            m = re.match(r"^---\nname: (\S+)\ndescription: >-\n((?:  .+\n)+)", txt)
            self.assertTrue(m, s)
            self.assertEqual(m.group(1), s)
            self.assertLess(len(m.group(2)), 1024, s)
            self.assertIn("${CLAUDE_SKILL_DIR}", txt, s)

    def test_lib_copies_identical(self):
        src = os.path.join(ROOT, "common", "trader_lib.py")
        for s in SKILLS:
            self.assertTrue(filecmp.cmp(src, os.path.join(ROOT, s, "trader_lib.py"), shallow=False),
                            "%s/trader_lib.py is stale: run tools/sync_lib.py" % s)

    def test_python38_and_stdlib_only(self):
        for base, dirs, names in os.walk(ROOT):
            if any(p in base for p in (".git", "fixtures", "__pycache__")):
                continue
            for n in names:
                if not n.endswith(".py"):
                    continue
                path = os.path.join(base, n)
                with open(path, encoding="utf-8") as f:
                    tree = ast.parse(f.read(), path, feature_version=(3, 8))
                for node in ast.walk(tree):
                    mods = []
                    if isinstance(node, ast.Import):
                        mods = [a.name for a in node.names]
                    elif isinstance(node, ast.ImportFrom) and node.module:
                        mods = [node.module]
                    for mname in mods:
                        self.assertIn(mname.split(".")[0], STDLIB, "%s imports %s" % (path, mname))

    def test_file_names(self):
        ok = re.compile(r"^[\w .\-\u4e00-\u9fff]+$")
        for base, dirs, names in os.walk(ROOT):
            if ".git" in base or "__pycache__" in base:
                continue
            for n in names + dirs:
                if n in (".git", ".claude-plugin", ".gitignore"):
                    continue
                self.assertRegex(n, ok, os.path.join(base, n))

    def test_config_example_matches_defaults(self):
        with open(os.path.join(ROOT, "trader-budget", "config.example.json"), encoding="utf-8") as f:
            cfg = json.load(f)
        self.assertEqual({k for k in cfg if not k.startswith("_")}, set(T.DEFAULTS))
        self.assertEqual(cfg["risk_per_trade_usdt"], 4.0)
        self.assertEqual(cfg["min_balance_usdt"], 190.0)

    def test_dist_packages(self):
        dist = os.path.join(ROOT, "dist")
        if not os.path.isdir(dist):
            self.skipTest("run tools/build_skills.py")
        for s in SKILLS:
            with zipfile.ZipFile(os.path.join(dist, s + ".skill")) as z:
                names = z.namelist()
            self.assertIn(s + "/SKILL.md", names)
            self.assertIn(s + "/trader_lib.py", names)

    def test_no_order_placement(self):
        # nothing here may send an order or ask for keys
        for s in SKILLS:
            for n in os.listdir(os.path.join(ROOT, s)):
                if n.endswith(".py"):
                    with open(os.path.join(ROOT, s, n), encoding="utf-8") as f:
                        src = f.read()
                    for bad in ("/fapi/v1/order", "X-MBX-APIKEY", "signature=", "method=\"POST\""):
                        self.assertNotIn(bad, src, "%s/%s" % (s, n))


if __name__ == "__main__":
    unittest.main()
