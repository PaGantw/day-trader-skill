"""trader_lib: shared core for the Binance USDT-M perpetual day-trader skills.

Vendored file. The source of truth is common/trader_lib.py; tools/sync_lib.py
copies it into every trader-* folder so each skill folder works on its own.
Do not edit the copies.

Standard library only, Python 3.8+. Reads Binance's public USDT-M futures
market data (fapi.binance.com), no API key. Every number it hands out carries
the endpoint it came from and a timestamp.
"""

import argparse
import bisect
import copy
import csv
import hashlib
import json
import math
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from decimal import ROUND_DOWN, ROUND_HALF_UP, ROUND_UP, Decimal

VERSION = "1.1.0"
TZ = timezone(timedelta(hours=8))  # Taiwan, no daylight saving
FAPI = "https://fapi.binance.com"
H1 = 3600 * 1000
H4 = 4 * H1
D1 = 24 * H1
INTERVAL_MS = {"1h": H1, "4h": H4, "1d": D1}
NODATA = "資料不足"

DEFAULTS = {
    "account_usdt": 200.0,
    "risk_per_trade_usdt": 4.0,
    "risk_tolerance_pct": 10.0,
    "min_balance_usdt": 190.0,
    "lock_days": 7,
    "min_checks": 4,
    "min_reward_risk": 1.5,
    "target_r": 2.0,
    "max_leverage": 10,
    "max_margin_pct": 50.0,
    "margin_mode": "isolated",
    "liq_buffer_mult": 2.0,
    "mmr_default": 0.02,
    "mmr": {"BTCUSDT": 0.004, "ETHUSDT": 0.005},
    "taker_fee": 0.0005,
    "maker_fee": 0.0002,
    "slippage": 0.0002,
    "min_quote_volume_usdt": 50000000.0,
    "thin_quote_volume_usdt": 100000000.0,
    "max_spread_pct": 0.05,
    "min_listing_days": 30,
    "scan_candidates": 40,
    "scan_top": 5,
    "blocked": [],
    "funding_crowded": 0.0003,
    "div_funding": 0.0002,
    "oi_spike_pct": 5.0,
    "ls_long_max": 2.5,
    "ls_short_min": 0.6,
    "chase_atr": 0.25,
    "weekend_days": [5, 6],
    "thin_hours": [5, 6, 7],
    "pb_lookback": 6,
    "pb_zone_atr": 0.5,
    "bo_lookback": 20,
    "bo_volume_mult": 1.5,
    "div_lookback": 20,
    "stop_atr_mult": 1.5,
    "time_stop_bars": 12,
    "expiry_bars": {"pullback": 12, "breakout": 6, "divergence": 8},
    "max_data_age_bars": 1,
    "cooldown_losses": 2,
    "cooldown_hours": 24,
    "daily_loss_usdt": 8.0,
    "weekly_loss_usdt": 10.0,
    "regime_universe": 20,
    "regime_min_symbols": 5,
    "regime_bull": 60,
    "regime_bear": 40,
    "regime_vol_high_pct": 90,
    "regime_max_age_hours": 4,
    "oos_pct": 30,
}

# Hard rules. config.json may make them stricter, never looser.
# (key, "max" = value may not exceed the limit | "min" = value may not go below it, limit)
HARD_RULES = (
    ("risk_per_trade_usdt", "max", 4.0),
    ("risk_tolerance_pct", "max", 10.0),
    ("min_balance_usdt", "min", 190.0),
    ("lock_days", "min", 7),
    ("min_checks", "min", 4),
    ("cooldown_losses", "max", 2),
    ("cooldown_hours", "min", 24),
    ("daily_loss_usdt", "max", 8.0),
    ("weekly_loss_usdt", "max", 10.0),
)
HARD = {k: v for k, _, v in HARD_RULES}

SETUPS = ("pullback", "breakout", "divergence")
SETUP_ZH = {"pullback": "趨勢回踩", "breakout": "區間突破", "divergence": "費率/OI 背離"}
DIR_ZH = {"long": "做多", "short": "做空"}


# ---------------------------------------------------------------- console

def setup_stdout():
    """Windows consoles default to cp950; make ✓ ✗ and Chinese print."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass


def width(text):
    import unicodedata
    return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in str(text))


def pad(text, w):
    text = str(text)
    return text + " " * max(0, w - width(text))


def table(rows, header):
    """Plain-text table that lines up Chinese (double-width) characters."""
    rows = [[str(c) for c in r] for r in rows]
    ws = [max(width(r[i]) for r in rows + [header]) for i in range(len(header))]
    out = ["  ".join(pad(h, ws[i]) for i, h in enumerate(header)).rstrip()]
    for r in rows:
        out.append("  ".join(pad(c, ws[i]) for i, c in enumerate(r)).rstrip())
    return "\n".join(out)


def die(msg, code=1):
    print(msg)
    sys.exit(code)


# ---------------------------------------------------------------- time

def parse_local(s):
    """'2026-12-18 21:05' (Taiwan time) -> epoch ms."""
    s = s.strip().replace("T", " ")
    for f in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            d = datetime.strptime(s, f).replace(tzinfo=TZ)
            return int(d.timestamp() * 1000)
        except ValueError:
            continue
    raise ValueError("時間格式要像 2026-12-18 21:05（台灣時間）：%s" % s)


def now_ms(arg=None):
    if arg:
        return parse_local(arg)
    env = os.environ.get("TRADER_NOW")
    if env:
        return parse_local(env)
    return int(time.time() * 1000)


def fmt(ms, seconds=False):
    if ms is None:
        return NODATA
    if ms % 1000 == 999:  # Binance closeTime xx:59:59.999 -> show the round close time
        ms += 1
    d = datetime.fromtimestamp(ms / 1000.0, TZ)
    return d.strftime("%Y-%m-%d %H:%M:%S" if seconds else "%Y-%m-%d %H:%M")


def fmt_utc(ms):
    return datetime.fromtimestamp(ms / 1000.0, timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def stamp(ms, source):
    """'2026-12-18 21:00 台灣 · Binance /fapi/v1/klines'"""
    return "%s 台灣 · %s" % (fmt(ms), source)


def local_dt(ms):
    return datetime.fromtimestamp(ms / 1000.0, TZ)


def session(now, cfg, quote_volume=None):
    """Weekend / thin-liquidity flags, in Taiwan time."""
    d = local_dt(now)
    weekend = d.weekday() in cfg["weekend_days"]
    thin_hour = d.hour in cfg["thin_hours"]
    thin_vol = quote_volume is not None and quote_volume < cfg["thin_quote_volume_usdt"]
    why = []
    if weekend:
        why.append("週末")
    if thin_hour:
        why.append("清晨 %02d 點流動性薄" % d.hour)
    if thin_vol:
        why.append("24h 成交額 %s 低於 %s" % (money(quote_volume), money(cfg["thin_quote_volume_usdt"])))
    return {"weekend": weekend, "thin": bool(why), "why": why}


# ---------------------------------------------------------------- files

def trader_dir():
    return os.environ.get("TRADER_DIR") or os.path.join(os.getcwd(), "trader")


def tpath(*parts):
    return os.path.join(trader_dir(), *parts)


def load_json(path, default=None):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default
    except ValueError as e:
        die("讀不懂 %s：%s" % (path, e))


def save_json(path, obj):
    d = os.path.dirname(path)
    if d:
        os.makedirs(d, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, path)


def load_config(path=None):
    cfg = copy.deepcopy(DEFAULTS)
    user = load_json(path or tpath("config.json"), {}) or {}
    for k, v in user.items():
        if k.startswith("_"):
            continue
        if isinstance(v, dict) and isinstance(cfg.get(k), dict):
            cfg[k].update(v)
        else:
            cfg[k] = v
    return cfg


def strict_config(cfg):
    """Pull any setting looser than a hard rule back to the rule. Returns (cfg, notes)."""
    c = dict(cfg)
    notes = []
    for k, side, lim in HARD_RULES:
        v = c.get(k)
        bad = not isinstance(v, (int, float)) or isinstance(v, bool) or (v > lim if side == "max" else v < lim)
        if k == "cooldown_losses" and not bad and v < 1:
            bad = True
        if bad:
            notes.append("設定 %s=%s 比硬規則寬，改用 %s" % (k, v, lim))
            c[k] = lim
    return c, notes


def fingerprint(obj):
    raw = json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


# ---------------------------------------------------------------- numbers

def money(x):
    if x is None:
        return NODATA
    if abs(x) >= 1e9:
        return "%.2fB" % (x / 1e9)
    if abs(x) >= 1e6:
        return "%.1fM" % (x / 1e6)
    return "%.2f" % x


def pct(x, digits=2, sign=False):
    if x is None:
        return NODATA
    f = "%+.*f%%" if sign else "%.*f%%"
    return f % (digits, x * 100)


def decimals(step):
    s = ("%s" % step)
    if "e-" in s:
        return int(s.split("e-")[1])
    s = s.rstrip("0")
    return len(s.split(".")[1]) if "." in s else 0


def to_step(x, step, mode="down"):
    if not step or float(step) == 0:
        return x
    d = Decimal(str(x)) / Decimal(str(step))
    r = {"down": ROUND_DOWN, "up": ROUND_UP, "near": ROUND_HALF_UP}[mode]
    return float(d.quantize(Decimal(1), rounding=r) * Decimal(str(step)))


def fmt_price(x, tick=None):
    if x is None:
        return NODATA
    if tick:
        return "%.*f" % (decimals(tick), to_step(x, tick, "near"))
    if x >= 1000:
        return "%.2f" % x
    if x >= 1:
        return "%.4f" % x
    return "%.6g" % x


# ---------------------------------------------------------------- data client

class DataError(Exception):
    pass


def fixture_key(path, params):
    base = re.sub(r"^(fapi/v\d+|futures/data)/", "", path.strip("/")).replace("/", "_")
    parts = [base]
    for k in ("symbol", "pair", "interval", "period"):
        if params.get(k):
            parts.append(str(params[k]))
    return re.sub(r"[^A-Za-z0-9._-]", "_", "_".join(parts)) + ".json"


def _row_time(row):
    if isinstance(row, list):
        return int(row[0])
    for k in ("timestamp", "fundingTime", "time"):
        if k in row:
            return int(row[k])
    return None


def _offline_filter(rows, params):
    if not isinstance(rows, list) or not rows or _row_time(rows[0]) is None:
        return rows
    start = params.get("startTime")
    end = params.get("endTime")
    out = [r for r in rows
           if (start is None or _row_time(r) >= int(start)) and (end is None or _row_time(r) <= int(end))]
    out.sort(key=_row_time)
    lim = params.get("limit")
    if lim:
        lim = int(lim)
        out = out[:lim] if (start is not None and end is None) else out[-lim:]
    return out


class Client:
    """GET Binance public endpoints, or read saved copies (--offline DIR).

    --record DIR saves every live response under the same names --offline
    reads, so a live run can be turned into a fixed test set.
    """

    def __init__(self, offline=None, record=None, base=FAPI, pause=0.12, timeout=15, retries=2):
        self.offline = offline
        self.record = record
        self.base = base
        self.pause = pause
        self.timeout = timeout
        self.retries = retries
        self.calls = 0

    def source(self, path):
        return ("離線 " if self.offline else "") + "Binance " + path

    def get(self, path, params=None):
        params = {k: v for k, v in (params or {}).items() if v is not None}
        if self.offline:
            return self._offline(path, params)
        data = self._fetch(path, params)
        if self.record:
            save_json(os.path.join(self.record, fixture_key(path, params)), data)
        return data

    def _offline(self, path, params):
        fp = os.path.join(self.offline, fixture_key(path, params))
        data = load_json(fp)
        if data is None and os.path.exists(fp + ".gz"):
            import gzip
            with gzip.open(fp + ".gz", "rt", encoding="utf-8") as f:
                data = json.load(f)
        if data is None and params.get("symbol"):
            whole = load_json(os.path.join(self.offline, fixture_key(path, {})))
            if isinstance(whole, list):
                for row in whole:
                    if isinstance(row, dict) and row.get("symbol") == params["symbol"]:
                        return row
        if data is None:
            raise DataError("%s：離線資料沒有 %s" % (NODATA, os.path.basename(fp)))
        return _offline_filter(data, params)

    def _fetch(self, path, params):
        url = self.base + path
        if params:
            url += "?" + urllib.parse.urlencode(params)
        last = None
        for attempt in range(self.retries + 1):
            if self.calls and self.pause:
                time.sleep(self.pause)
            self.calls += 1
            req = urllib.request.Request(url, headers={"User-Agent": "day-trader-skill/" + VERSION,
                                                       "Accept": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as r:
                    return json.loads(r.read().decode("utf-8"))
            except urllib.error.HTTPError as e:
                body = e.read().decode("utf-8", "replace")
                try:
                    msg = json.loads(body).get("msg", body)
                except ValueError:
                    msg = body[:200]
                last = "HTTP %s %s" % (e.code, msg)
                if e.code in (418, 429) or e.code >= 500:
                    time.sleep(1.5 * (attempt + 1))
                    continue
                break
            except (urllib.error.URLError, OSError, ValueError) as e:
                last = str(e)
                time.sleep(1.0 * (attempt + 1))
        raise DataError("%s：%s 抓不到（%s）" % (NODATA, path, last))


def add_common_args(p, write=True):
    p.add_argument("--offline", metavar="DIR", help="讀固定資料，不連網")
    p.add_argument("--record", metavar="DIR", help="把抓到的原始回應存成固定資料")
    p.add_argument("--now", help="指定現在時間（台灣），例 '2026-12-18 21:05'")
    p.add_argument("--json", action="store_true", help="輸出 JSON")
    if write:
        p.add_argument("--no-write", action="store_true", help="只看，不寫 trader/ 檔案")
    p.add_argument("--config", help="設定檔，預設 trader/config.json")
    return p


def client_from(args):
    return Client(offline=getattr(args, "offline", None), record=getattr(args, "record", None))


def make_parser(desc):
    setup_stdout()
    return argparse.ArgumentParser(description=desc)


# ---------------------------------------------------------------- bars

def parse_bars(rows):
    out = []
    for r in rows:
        out.append({"t": int(r[0]), "o": float(r[1]), "h": float(r[2]), "l": float(r[3]),
                    "c": float(r[4]), "v": float(r[5]), "T": int(r[6]), "qv": float(r[7])})
    return out


def closed(bars, now):
    return [b for b in bars if b["T"] < now]


def fetch_bars(client, symbol, interval, limit, now):
    """Closed bars only, oldest first, at most `limit`, pages past 1500."""
    out = []
    end = now
    need = limit + 1
    while need > 0:
        n = min(need, 1500)
        rows = client.get("/fapi/v1/klines", {"symbol": symbol, "interval": interval,
                                              "limit": n, "endTime": end})
        page = parse_bars(rows)
        if not page:
            break
        out = page + [b for b in out if b["t"] > page[-1]["t"]]
        need -= len(page)
        if len(page) < n:
            break
        end = page[0]["t"] - 1
    return closed(out, now)[-limit:]


def series(rows, key, tkey="timestamp"):
    """[(ms, float)] from Binance list-of-dict history, oldest first."""
    out = []
    for r in rows or []:
        try:
            out.append((int(r[tkey]), float(r[key])))
        except (KeyError, TypeError, ValueError):
            continue
    out.sort()
    return out


def value_at(ser, t):
    """Last (ms, value) at or before t."""
    if not ser:
        return None
    i = bisect.bisect_right([s[0] for s in ser], t) - 1
    return ser[i] if i >= 0 else None


# ---------------------------------------------------------------- indicators

def sma(vals, n):
    out = [None] * len(vals)
    s = 0.0
    for i, v in enumerate(vals):
        s += v
        if i >= n:
            s -= vals[i - n]
        if i >= n - 1:
            out[i] = s / n
    return out


def ema(vals, n):
    out = [None] * len(vals)
    if len(vals) < n:
        return out
    e = sum(vals[:n]) / n
    out[n - 1] = e
    k = 2.0 / (n + 1)
    for i in range(n, len(vals)):
        e = vals[i] * k + e * (1 - k)
        out[i] = e
    return out


def atr(bars, n=14):
    out = [None] * len(bars)
    if len(bars) <= n:
        return out
    tr = [bars[0]["h"] - bars[0]["l"]]
    for i in range(1, len(bars)):
        pc = bars[i - 1]["c"]
        tr.append(max(bars[i]["h"] - bars[i]["l"], abs(bars[i]["h"] - pc), abs(bars[i]["l"] - pc)))
    a = sum(tr[1:n + 1]) / n
    out[n] = a
    for i in range(n + 1, len(bars)):
        a = (a * (n - 1) + tr[i]) / n
        out[i] = a
    return out


# ---------------------------------------------------------------- setups

class Market:
    """One symbol's 1d / 4h / 1h closed bars plus OI and funding history.

    at(i, setup) judges the 1h bar i the moment it closed, using only data
    that existed then. scanner, entry, derivs and timemachine all call the
    same rules, so a replay tests exactly what the live tools say.
    """

    def __init__(self, d1, h4, h1, oi=None, funding=None, cfg=None):
        self.cfg = cfg or copy.deepcopy(DEFAULTS)
        self.d1, self.h4, self.h1 = d1, h4, h1
        self.d1T = [b["T"] for b in d1]
        self.h4T = [b["T"] for b in h4]
        self.d1_ema50 = ema([b["c"] for b in d1], 50)
        c4 = [b["c"] for b in h4]
        self.h4_ema20 = ema(c4, 20)
        self.h4_ema50 = ema(c4, 50)
        self.h4_atr = atr(h4, 14)
        self.h1_atr = atr(h1, 14)
        self.h1_atr5 = atr(h1, 5)
        self.h1_atr20 = atr(h1, 20)
        self.oi = oi or []
        self.funding = funding or []

    def _k(self, T, t):
        return bisect.bisect_right(T, t) - 1

    def trend(self, i):
        """('long'|'short'|None, details). Day close vs EMA50, 4h EMA20 vs EMA50."""
        return self.trend_at(self.h1[i]["T"])

    def trend_at(self, t):
        """Same as trend(), at any time t (ms): uses the last closed 1d and 4h bars."""
        j, k = self._k(self.d1T, t), self._k(self.h4T, t)
        if j < 0 or k < 0 or self.d1_ema50[j] is None or self.h4_ema50[k] is None:
            return None, {"day": None, "h4": None, "why": "K 線不足以算 EMA50"}
        day = "long" if self.d1[j]["c"] > self.d1_ema50[j] else "short"
        h4 = "long" if self.h4_ema20[k] > self.h4_ema50[k] else "short"
        info = {"day": day, "h4": h4, "d1_close": self.d1[j]["c"], "d1_ema50": self.d1_ema50[j],
                "h4_ema20": self.h4_ema20[k], "h4_ema50": self.h4_ema50[k],
                "d1_time": self.d1[j]["T"], "h4_time": self.h4[k]["T"]}
        return (day if day == h4 else None), info

    def oi_change(self, t, hours):
        a = value_at(self.oi, t)
        b = value_at(self.oi, t - hours * H1)
        if not a or not b or b[1] == 0 or t - a[0] > 2 * H1:
            return None
        return a[1] / b[1] - 1

    def funding_at(self, t):
        v = value_at(self.funding, t)
        return v[1] if v and t - v[0] <= 9 * H1 else None

    def at(self, i, setup):
        base = {"setup": setup, "setup_zh": SETUP_ZH[setup], "time": self.h1[i]["T"],
                "close": self.h1[i]["c"], "atr1h": self.h1_atr[i], "direction": None,
                "state": "none", "level": None, "stop": None, "reasons": []}
        if i < 30 or self.h1_atr[i] is None:
            base["reasons"].append("1h K 線不足")
            base["state"] = "nodata"
            return base
        fn = {"pullback": self._pullback, "breakout": self._breakout, "divergence": self._divergence}[setup]
        fn(i, base)
        return base

    def best(self, i, setups=SETUPS):
        rank = {"trigger": 3, "armed": 2, "none": 1, "invalid": 0, "nodata": 0}
        sigs = [self.at(i, s) for s in setups]
        return sorted(sigs, key=lambda s: -rank[s["state"]])[0], sigs

    def _pullback(self, i, s):
        c = self.cfg
        d, tinfo = self.trend(i)
        if d is None:
            s["reasons"].append("日線與 4h 方向不一致" if tinfo.get("day") else tinfo["why"])
            return
        s["direction"] = d
        k = self._k(self.h4T, s["time"])
        e20, e50, a4 = self.h4_ema20[k], self.h4_ema50[k], self.h4_atr[k]
        if a4 is None:
            s["state"] = "nodata"
            return
        h1 = self.h1
        b, p = h1[i], h1[i - 1]
        L = c["pb_lookback"]
        win = h1[i - L + 1:i + 1]
        a1 = self.h1_atr[i]
        if d == "long":
            if self.h4[k]["c"] < e50:
                s["state"] = "invalid"
                s["reasons"].append("4h 收盤跌破 EMA50 %s" % fmt_price(e50))
                return
            zone = e20 + c["pb_zone_atr"] * a4
            touched = min(x["l"] for x in win) <= zone
            s["level"] = p["h"]
            s["stop"] = min(x["l"] for x in win) - 0.1 * a1
            if touched and b["c"] > p["h"] and b["c"] > e20:
                s["state"] = "trigger"
                s["reasons"].append("回踩 4h EMA20 %s 一帶後，1h 收 %s 站上前高 %s" % (
                    fmt_price(e20), fmt_price(b["c"]), fmt_price(p["h"])))
            elif touched:
                s["state"] = "armed"
                s["reasons"].append("已回踩 4h EMA20 區（≤ %s），等 1h 收盤站上 %s" % (fmt_price(zone), fmt_price(p["h"])))
            else:
                s["reasons"].append("多頭，但還沒回踩到 4h EMA20 區（≤ %s）" % fmt_price(zone))
        else:
            if self.h4[k]["c"] > e50:
                s["state"] = "invalid"
                s["reasons"].append("4h 收盤站上 EMA50 %s" % fmt_price(e50))
                return
            zone = e20 - c["pb_zone_atr"] * a4
            touched = max(x["h"] for x in win) >= zone
            s["level"] = p["l"]
            s["stop"] = max(x["h"] for x in win) + 0.1 * a1
            if touched and b["c"] < p["l"] and b["c"] < e20:
                s["state"] = "trigger"
                s["reasons"].append("反彈到 4h EMA20 %s 一帶後，1h 收 %s 跌破前低 %s" % (
                    fmt_price(e20), fmt_price(b["c"]), fmt_price(p["l"])))
            elif touched:
                s["state"] = "armed"
                s["reasons"].append("已反彈到 4h EMA20 區（≥ %s），等 1h 收盤跌破 %s" % (fmt_price(zone), fmt_price(p["l"])))
            else:
                s["reasons"].append("空頭，但還沒反彈到 4h EMA20 區（≥ %s）" % fmt_price(zone))

    def _breakout(self, i, s):
        c = self.cfg
        d, tinfo = self.trend(i)
        if d is None:
            s["reasons"].append("日線與 4h 方向不一致" if tinfo.get("day") else tinfo["why"])
            return
        s["direction"] = d
        N = c["bo_lookback"]
        prev = self.h1[i - N:i]
        hi, lo = max(x["h"] for x in prev), min(x["l"] for x in prev)
        vavg = sum(x["v"] for x in prev) / N
        b, p = self.h1[i], self.h1[i - 1]
        a1 = self.h1_atr[i]
        expand = (self.h1_atr5[i] or 0) > (self.h1_atr20[i] or 0)
        vol_ok = vavg > 0 and b["v"] >= c["bo_volume_mult"] * vavg
        vr = b["v"] / vavg if vavg else 0
        mid = (hi + lo) / 2
        if d == "long":
            s["level"] = hi
            s["stop"] = max(hi - a1, mid)
            broke = b["c"] > hi and p["c"] <= max(x["h"] for x in self.h1[i - N - 1:i - 1])
            near = hi - b["c"] <= 0.5 * a1
        else:
            s["level"] = lo
            s["stop"] = min(lo + a1, mid)
            broke = b["c"] < lo and p["c"] >= min(x["l"] for x in self.h1[i - N - 1:i - 1])
            near = b["c"] - lo <= 0.5 * a1
        word = "高" if d == "long" else "低"
        if broke and vol_ok and expand:
            s["state"] = "trigger"
            s["reasons"].append("1h 收 %s 突破 %d 根%s點 %s，量 %.1f 倍均量，ATR 擴張" % (
                fmt_price(b["c"]), N, word, fmt_price(s["level"]), vr))
        elif broke:
            s["state"] = "armed"
            miss = [] if vol_ok else ["量只有 %.1f 倍" % vr]
            if not expand:
                miss.append("ATR 未擴張")
            s["reasons"].append("已收盤突破 %s，但%s" % (fmt_price(s["level"]), "、".join(miss)))
        elif near:
            s["state"] = "armed"
            s["reasons"].append("貼近 %d 根%s點 %s（差 %.2f ATR）" % (
                N, word, fmt_price(s["level"]), abs(s["level"] - b["c"]) / a1))
        else:
            s["reasons"].append("離 %d 根%s點 %s 還遠" % (N, word, fmt_price(s["level"])))

    def _divergence(self, i, s):
        c = self.cfg
        t = s["time"]
        j = self._k(self.d1T, t)
        if j < 0 or self.d1_ema50[j] is None:
            s["state"] = "nodata"
            s["reasons"].append("日線不足")
            return
        day = "long" if self.d1[j]["c"] > self.d1_ema50[j] else "short"
        oi12 = self.oi_change(t, 12)
        fr = self.funding_at(t)
        if oi12 is None or fr is None:
            s["state"] = "nodata"
            s["reasons"].append("未平倉量或資金費率歷史" + NODATA)
            return
        N = c["div_lookback"]
        h1 = self.h1
        recent = h1[i - 3:i]
        prior = h1[i - 3 - N:i - 3]
        b = h1[i]
        a1 = self.h1_atr[i]
        s["oi_12h"] = oi12
        s["funding"] = fr
        if day == "short":
            s["direction"] = "short"
            lvl = max(x["h"] for x in prior)
            newx = max(x["h"] for x in recent) > lvl
            cond = newx and oi12 < 0 and fr >= c["div_funding"]
            s["level"] = lvl
            s["stop"] = max(x["h"] for x in recent + [b]) + 0.2 * a1
            back = b["c"] < lvl
            txt = "創 %d 根新高但 OI 12h %s、資金費率 %s 偏高" % (N, pct(oi12, 1, True), pct(fr, 4))
        else:
            s["direction"] = "long"
            lvl = min(x["l"] for x in prior)
            newx = min(x["l"] for x in recent) < lvl
            cond = newx and oi12 < 0 and fr <= -c["div_funding"]
            s["level"] = lvl
            s["stop"] = min(x["l"] for x in recent + [b]) - 0.2 * a1
            back = b["c"] > lvl
            txt = "創 %d 根新低但 OI 12h %s、資金費率 %s 偏低" % (N, pct(oi12, 1, True), pct(fr, 4))
        if cond and back:
            s["state"] = "trigger"
            s["reasons"].append(txt + "；1h 收 %s 回到 %s %s" % (
                fmt_price(b["c"]), fmt_price(lvl), "下方" if day == "short" else "上方"))
        elif cond:
            s["state"] = "armed"
            s["reasons"].append(txt + "；等 1h 收盤回到 %s" % fmt_price(lvl))
        else:
            s["reasons"].append("沒有價格與 OI／費率背離")


def build_market(client, symbol, now, cfg, h1_limit=200, h4_limit=200, d1_limit=120, derivs=True):
    """Fetch what Market needs. Returns (Market, meta)."""
    d1 = fetch_bars(client, symbol, "1d", d1_limit, now)
    h4 = fetch_bars(client, symbol, "4h", h4_limit, now)
    h1 = fetch_bars(client, symbol, "1h", h1_limit, now)
    oi, fund, notes = [], [], []
    if derivs:
        try:
            rows = client.get("/futures/data/openInterestHist",
                              {"symbol": symbol, "period": "1h", "limit": 48, "endTime": now})
            oi = series(rows, "sumOpenInterest")
        except DataError as e:
            notes.append(str(e))
        try:
            rows = client.get("/fapi/v1/fundingRate", {"symbol": symbol, "limit": 30, "endTime": now})
            fund = series(rows, "fundingRate", "fundingTime")
        except DataError as e:
            notes.append(str(e))
    m = Market(d1, h4, h1, oi, fund, cfg)
    meta = {"symbol": symbol, "source": client.source("/fapi/v1/klines"),
            "last_1h_close": h1[-1]["T"] if h1 else None, "notes": notes}
    return m, meta


# ---------------------------------------------------------------- exchange rules

def symbol_rules(info_sym):
    r = {"symbol": info_sym["symbol"], "tick": None, "step": None, "min_qty": None, "min_notional": None}
    for f in info_sym.get("filters", []):
        t = f.get("filterType")
        if t == "PRICE_FILTER":
            r["tick"] = float(f["tickSize"])
        elif t == "LOT_SIZE":
            r["step"] = float(f["stepSize"])
            r["min_qty"] = float(f["minQty"])
        elif t == "MIN_NOTIONAL":
            r["min_notional"] = float(f.get("notional", f.get("minNotional", 0)))
    return r


def get_rules(client, symbol):
    uni = load_json(tpath("universe.json"), {}) or {}
    for row in uni.get("symbols", []):
        if row.get("symbol") == symbol and row.get("rules"):
            return row["rules"]
    info = client.get("/fapi/v1/exchangeInfo")
    for s in info.get("symbols", []):
        if s["symbol"] == symbol:
            return symbol_rules(s)
    raise DataError("%s：exchangeInfo 找不到 %s" % (NODATA, symbol))


def mark_price(client, symbol):
    d = client.get("/fapi/v1/premiumIndex", {"symbol": symbol})
    return float(d["markPrice"]), int(d.get("time") or 0)


# ---------------------------------------------------------------- risk math

def liq_price(entry, direction, leverage, mmr):
    """Isolated-margin liquidation estimate (ignores the tier's maintenance amount)."""
    if direction == "long":
        return entry * (1 - 1.0 / leverage) / (1 - mmr)
    return entry * (1 + 1.0 / leverage) / (1 + mmr)


def loss_per_unit(entry, stop, cfg):
    cost = cfg["taker_fee"] + cfg["slippage"]
    return abs(entry - stop) + entry * cost + stop * cost


def r_multiple(direction, entry, stop, exit_price):
    risk = abs(entry - stop)
    if risk == 0:
        return 0.0
    move = (exit_price - entry) if direction == "long" else (entry - exit_price)
    return move / risk


def account(cfg):
    a = load_json(tpath("account.json"))
    if not a:
        return {"balance": float(cfg["account_usdt"]), "locked_until": None, "source": "config.account_usdt"}
    a.setdefault("locked_until", None)
    a["source"] = "trader/account.json"
    return a


def open_position():
    p = load_json(tpath("positions.json"), {}) or {}
    for pos in p.get("open", []):
        return pos
    return None


# ---------------------------------------------------------------- universe

def liquid_universe(client, cfg, now):
    """Every USDT perpetual that passes the liquidity filter, biggest 24h quote volume first."""
    info = client.get("/fapi/v1/exchangeInfo")
    tick = {r["symbol"]: r for r in client.get("/fapi/v1/ticker/24hr")}
    book = {r["symbol"]: r for r in client.get("/fapi/v1/ticker/bookTicker")}
    keep, dropped = [], {}

    def drop(sym, why):
        dropped.setdefault(why, []).append(sym)

    for s in info.get("symbols", []):
        sym = s["symbol"]
        if s.get("contractType") != "PERPETUAL":
            drop(sym, "非永續合約")
            continue
        if s.get("quoteAsset") != "USDT":
            drop(sym, "非 USDT 計價")
            continue
        if s.get("status") != "TRADING":
            drop(sym, "非交易中")
            continue
        if sym in cfg["blocked"]:
            drop(sym, "在 blocked 名單")
            continue
        days = (now - int(s.get("onboardDate") or now)) / float(D1)
        if days < cfg["min_listing_days"]:
            drop(sym, "上市未滿 %d 天" % cfg["min_listing_days"])
            continue
        t = tick.get(sym)
        b = book.get(sym)
        if not t or not b:
            drop(sym, "行情" + NODATA)
            continue
        qv = float(t["quoteVolume"])
        if qv < cfg["min_quote_volume_usdt"]:
            drop(sym, "24h 成交額低於 %s" % money(cfg["min_quote_volume_usdt"]))
            continue
        bid, ask = float(b["bidPrice"]), float(b["askPrice"])
        mid = (bid + ask) / 2
        spread = (ask - bid) / mid * 100 if mid > 0 else 999
        if spread > cfg["max_spread_pct"]:
            drop(sym, "點差大於 %.2f%%" % cfg["max_spread_pct"])
            continue
        keep.append({"symbol": sym, "quote_volume": qv, "spread_pct": round(spread, 4),
                     "listing_days": int(days), "last": float(t["lastPrice"]),
                     "change_24h_pct": float(t.get("priceChangePercent", 0)),
                     "rules": symbol_rules(s)})
    keep.sort(key=lambda r: -r["quote_volume"])
    return {"as_of": now, "as_of_local": fmt(now),
            "source": client.source("exchangeInfo + ticker/24hr + ticker/bookTicker"),
            "filters": {"min_quote_volume_usdt": cfg["min_quote_volume_usdt"], "max_spread_pct": cfg["max_spread_pct"],
                        "min_listing_days": cfg["min_listing_days"]},
            "total": len(info.get("symbols", [])), "kept": len(keep),
            "dropped": {k: {"count": len(v), "examples": v[:5]} for k, v in dropped.items()},
            "symbols": keep}


# ---------------------------------------------------------------- journal and circuit breakers

def journal_rows():
    """Closed trades from trader/journal.csv, as dicts (oldest first as written)."""
    p = tpath("journal.csv")
    if not os.path.exists(p):
        return []
    with open(p, "r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def day_start(ms):
    d = local_dt(ms)
    return int(datetime(d.year, d.month, d.day, tzinfo=TZ).timestamp() * 1000)


def week_start(ms):
    """Monday 00:00, Taiwan time."""
    return day_start(ms) - local_dt(ms).weekday() * D1


def breakers(rows, now, cfg):
    """Losing-streak cooldown and daily / weekly loss halts, from the closed-trade journal.

    Returns {"active": [{"rule", "until", "msg"}], "today_pnl", "week_pnl", "streak", "notes"}.
    A row that cannot be read blocks (fail closed): the halt is only as good as the record.
    """
    trades, bad = [], []
    for n, r in enumerate(rows, 2):  # row 1 is the header
        try:
            t = parse_local(r.get("closed") or "")
            pnl = float(r.get("pnl_usdt"))
            if math.isnan(pnl):
                raise ValueError
        except (TypeError, ValueError):
            bad.append(n)
            continue
        if t <= now:
            trades.append((t, pnl))
    trades.sort(key=lambda x: x[0])
    active = []
    if bad:
        active.append({"rule": "journal", "until": None,
                       "msg": "trader/journal.csv 第 %s 列讀不懂（平倉時間或損益），修好前不開新單" % "、".join(
                           str(x) for x in bad[:5])})
    streak = 0
    for _, pnl in reversed(trades):
        if pnl < 0:
            streak += 1
        else:
            break
    n_loss = int(cfg["cooldown_losses"])
    if streak >= n_loss and trades:
        until = trades[-1][0] + int(round(float(cfg["cooldown_hours"] * H1)))
        if now < until:
            active.append({"rule": "cooldown", "until": until,
                           "msg": "連虧 %d 筆，冷靜到 %s（防止報復性交易）" % (streak, fmt(until))})
    d0, w0 = day_start(now), week_start(now)
    today = sum(p for t, p in trades if t >= d0)
    week = sum(p for t, p in trades if t >= w0)
    if today <= -cfg["daily_loss_usdt"]:
        active.append({"rule": "daily", "until": d0 + D1,
                       "msg": "今天已虧 %.2f U（上限 %.0f U），停到 %s" % (-today, cfg["daily_loss_usdt"], fmt(d0 + D1))})
    if week <= -cfg["weekly_loss_usdt"]:
        active.append({"rule": "weekly", "until": w0 + 7 * D1,
                       "msg": "本週已虧 %.2f U（上限 %.0f U），停到下週一 %s" % (
                           -week, cfg["weekly_loss_usdt"], fmt(w0 + 7 * D1))})
    return {"active": active, "today_pnl": today, "week_pnl": week, "streak": streak, "bad_rows": bad}


# ---------------------------------------------------------------- market regime

REGIME_ZH = {"bull": "偏多", "neutral": "中性", "bear": "偏空", "nodata": NODATA}
REGIME_WEIGHTS = (("btc", 0.4), ("breadth", 0.4), ("momentum", 0.2))


def pct_rank(vals, x):
    """Share of vals at or below x, 0..1."""
    vals = [v for v in vals if v is not None]
    if not vals:
        return None
    return sum(1 for v in vals if v <= x) / float(len(vals))


def market_regime(client, now, cfg, universe=None):
    """Whole-market posture from Binance data only: bull / neutral / bear, 0-100 (100 = most bullish).

    Score = BTC trend 40% + breadth 40% + 7-day momentum 20% (missing parts: weight shared out).
    Two flags never move the score but are reported: crowded funding and extreme BTC volatility.
    Idea from tradermonty/claude-trading-skills crypto-regime-analyzer (MIT), rebuilt on Binance only.
    """
    comps, flags, notes = {}, [], []
    # BTC trend: three votes
    try:
        d1 = fetch_bars(client, "BTCUSDT", "1d", 80, now)
        h4 = fetch_bars(client, "BTCUSDT", "4h", 80, now)
        e50 = ema([b["c"] for b in d1], 50)
        c4 = [b["c"] for b in h4]
        e20_4, e50_4 = ema(c4, 20), ema(c4, 50)
        if len(d1) < 61 or e50_4[-1] is None:
            raise DataError("%s：BTC K 線不足以算 EMA50" % NODATA)
        votes = [d1[-1]["c"] > e50[-1], e50[-1] > e50[-11], e20_4[-1] > e50_4[-1]]
        txt = ["日線收 %s 在 EMA50 %s %s" % (fmt_price(d1[-1]["c"]), fmt_price(e50[-1]),
                                         "上方" if votes[0] else "下方"),
               "日線 EMA50 十天%s" % ("上升" if votes[1] else "下降"),
               "4h EMA20 %s EMA50" % (">" if votes[2] else "<")]
        comps["btc"] = {"score": round(100.0 * sum(votes) / 3), "msg": "、".join(txt), "time": d1[-1]["T"],
                        "time_local": fmt(d1[-1]["T"]), "source": client.source("/fapi/v1/klines BTCUSDT 1d/4h")}
    except DataError as e:
        notes.append(str(e))
    # breadth and momentum over the most liquid perps
    try:
        uni = universe or liquid_universe(client, cfg, now)
    except DataError as e:
        uni = {"symbols": []}
        notes.append(str(e))
    top = [r["symbol"] for r in uni.get("symbols", [])[:int(cfg["regime_universe"])]]
    above, up, used, missing, last_t = 0, 0, [], [], None
    for sym in top:
        try:
            bars = fetch_bars(client, sym, "1d", 60, now)
        except DataError:
            missing.append(sym)
            continue
        e = ema([b["c"] for b in bars], 50)
        if len(bars) < 51 or e[-1] is None:
            missing.append(sym)
            continue
        used.append(sym)
        above += bars[-1]["c"] > e[-1]
        up += bars[-1]["c"] > bars[-8]["c"]
        last_t = bars[-1]["T"]
    if missing:
        notes.append("%d 檔日線%s，不計入：%s" % (len(missing), NODATA, "、".join(missing[:5])))
    if len(used) >= int(cfg["regime_min_symbols"]):
        src = client.source("/fapi/v1/klines 1d（成交額前 %d 名）" % len(top))
        comps["breadth"] = {"score": round(100.0 * above / len(used)), "time": last_t, "time_local": fmt(last_t),
                            "msg": "%d 檔中 %d 檔日線收在 EMA50 上方" % (len(used), above), "source": src}
        comps["momentum"] = {"score": round(100.0 * up / len(used)), "time": last_t, "time_local": fmt(last_t),
                             "msg": "%d 檔中 %d 檔 7 天漲" % (len(used), up), "source": src}
    else:
        notes.append("可用的幣只有 %d 檔（要 %d 檔），寬度與動能%s" % (len(used), cfg["regime_min_symbols"], NODATA))
    # funding crowding (flag only)
    funding = None
    try:
        prem = {r["symbol"]: r for r in client.get("/fapi/v1/premiumIndex")}
        rates = [float(prem[s]["lastFundingRate"]) for s in (used or top) if s in prem]
        if rates:
            funding = {"avg": sum(rates) / len(rates), "n": len(rates), "source": client.source("/fapi/v1/premiumIndex")}
            if funding["avg"] >= cfg["funding_crowded"]:
                flags.append({"code": "crowded_long", "msg": "平均資金費 %s，多方擁擠：做多容易被洗" % pct(funding["avg"], 4)})
            elif funding["avg"] <= -cfg["funding_crowded"]:
                flags.append({"code": "crowded_short", "msg": "平均資金費 %s，空方擁擠：做空容易被軋" % pct(funding["avg"], 4)})
    except (DataError, KeyError, TypeError, ValueError) as e:
        notes.append("資金費%s（%s）" % (NODATA, str(e)[:60]))
    # BTC volatility percentile (flag only)
    vol = None
    try:
        h1 = fetch_bars(client, "BTCUSDT", "1h", 30 * 24 + 20, now)
        a = atr(h1, 14)
        rel = [(a[i] / h1[i]["c"]) if a[i] else None for i in range(len(h1))]
        rk = pct_rank(rel[-30 * 24:], rel[-1]) if rel and rel[-1] else None
        if rk is not None:
            vol = {"pct": round(rk * 100), "atr_pct": rel[-1], "time": h1[-1]["T"],
                   "source": client.source("/fapi/v1/klines BTCUSDT 1h")}
            if vol["pct"] >= cfg["regime_vol_high_pct"]:
                flags.append({"code": "vol_high", "msg": "BTC 1h 波動在近 30 天第 %d 百分位，劇烈：止損容易被掃" % vol["pct"]})
    except DataError as e:
        notes.append(str(e))
    have = [(k, w) for k, w in REGIME_WEIGHTS if k in comps]
    wsum = sum(w for _, w in have)
    if "btc" not in comps or wsum < 0.6:
        score, zone = None, "nodata"
    else:
        score = round(sum(comps[k]["score"] * w for k, w in have) / wsum, 1)
        zone = "bull" if score >= cfg["regime_bull"] else ("bear" if score <= cfg["regime_bear"] else "neutral")
    for k, w in REGIME_WEIGHTS:
        if k in comps:
            comps[k]["weight"] = round(w / wsum, 3) if wsum else 0
    return {"as_of": now, "as_of_local": fmt(now), "zone": zone, "zone_zh": REGIME_ZH[zone], "score": score,
            "components": comps, "funding": funding, "volatility": vol, "flags": flags, "notes": notes,
            "symbols": used}


def regime_check(direction, reg, now, cfg):
    """(ok, warn, msg) for one trade direction. Never blocks: the regime only warns."""
    if not reg:
        return True, True, "沒有大盤狀態（先跑 trader-regime）"
    age = now - reg.get("as_of", 0)
    if age > cfg["regime_max_age_hours"] * H1 or age < 0:
        return True, True, "大盤狀態是 %s 的，超過 %d 小時，請重跑 trader-regime" % (
            reg.get("as_of_local"), cfg["regime_max_age_hours"])
    zone = reg.get("zone")
    if zone == "nodata":
        return True, True, "大盤狀態%s" % NODATA
    warns = []
    if (direction == "long" and zone == "bear") or (direction == "short" and zone == "bull"):
        warns.append("逆大盤（%s %s 分）%s：只做最乾淨的型態" % (REGIME_ZH[zone], reg.get("score"), DIR_ZH.get(direction, "")))
    for f in reg.get("flags", []):
        if (f["code"] == "crowded_long" and direction == "long") or (f["code"] == "crowded_short" and direction == "short") \
                or f["code"] == "vol_high":
            warns.append(f["msg"])
    if warns:
        return True, True, "；".join(warns)
    return True, False, "大盤%s（%s 分），%s%s" % (REGIME_ZH[zone], reg.get("score"), DIR_ZH.get(direction, ""),
                                              "順勢" if zone in ("bull", "bear") else "不逆勢")
