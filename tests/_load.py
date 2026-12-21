"""Shared test helpers: load a skill script, run its main() offline in a temp trader/ folder."""

import contextlib
import importlib.util
import io
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIX = os.path.join(ROOT, "tests", "fixtures", "binance")
NOW = "2026-12-18 21:05"  # the fixtures' clock (Taiwan time, Friday)


def load(folder, name):
    path = os.path.join(ROOT, folder, name + ".py")
    sys.path.insert(0, os.path.join(ROOT, folder))
    try:
        spec = importlib.util.spec_from_file_location("trader_" + name.replace("-", "_"), path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    finally:
        sys.path.pop(0)
    return mod


T = load("common", "trader_lib")
scan = load("trader-scanner", "scan")
entry = load("trader-entry", "entry")
derivs = load("trader-derivs", "derivs")
exit_ = load("trader-exit", "exit")
tm = load("trader-timemachine", "timemachine")
size = load("trader-budget", "size")
risk = load("trader-risk", "check")
ticket = load("trader-ticket", "ticket")
alerts = load("trader-alerts", "alerts")
journal = load("trader-journal", "journal")
brief = load("trader-brief", "brief")
regime = load("trader-regime", "regime")


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="trader-test-")
        self._env = {k: os.environ.get(k) for k in ("TRADER_DIR", "TRADER_NOW")}
        os.environ["TRADER_DIR"] = self.tmp
        os.environ.pop("TRADER_NOW", None)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def run_main(self, mod, *args, offline=FIX, now=NOW):
        argv = list(args)
        if offline:
            argv += ["--offline", offline]
        if now:
            argv += ["--now", now]
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = mod.main(argv)
        return rc, buf.getvalue()

    def tj(self, *parts):
        with open(os.path.join(self.tmp, *parts), encoding="utf-8") as f:
            return json.load(f)

    def wj(self, obj, *parts):
        T.save_json(os.path.join(self.tmp, *parts), obj)

    def pipeline(self, symbol, now=NOW, upto="risk", extra_risk=()):
        steps = [(entry, ["check", symbol]), (derivs, []), (exit_, ["plan"]), (size, []),
                 (risk, list(extra_risk))]
        outs = {}
        for mod, args in steps:
            rc, out = self.run_main(mod, *args, now=now)
            outs[mod.__name__] = (rc, out)
            if mod is {"entry": entry, "derivs": derivs, "exit": exit_, "budget": size, "risk": risk}[upto]:
                break
        return outs
