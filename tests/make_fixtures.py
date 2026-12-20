"""Build the offline Binance fixtures (synthetic, in Binance's exact response format).

The cloud machine this pack was written on is geo-blocked by Binance, so the
fixed test data is generated here, deterministically, and shaped so that
each setup fires on a known bar. It is NOT real market data. To test on real
data, run any tool with --record DIR on your own computer, then --offline DIR.

    python3 tests/make_fixtures.py          # rewrites tests/fixtures/binance/
"""

import gzip
import json
import math
import os
import random
import sys
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "fixtures", "binance")
H1 = 3600 * 1000
D1 = 24 * H1
# Last 1h bar still forming opens 2026-12-18 13:00 UTC (21:00 Taiwan).
# The fixture's "now" is 2026-12-18 21:05 Taiwan.
FORMING_OPEN = int(datetime(2026, 12, 18, 13, 0, tzinfo=timezone.utc).timestamp() * 1000)
NOW = FORMING_OPEN + 5 * 60 * 1000


def s(x, d=8):
    return ("%.*f" % (d, x)).rstrip("0").rstrip(".") if "." in ("%.*f" % (d, x)) else "%.*f" % (d, x)


class Path:
    def __init__(self, seed, start, vol, base_vol):
        self.r = random.Random(seed)
        self.bars = []
        self.c = start
        self.vol = vol
        self.base_vol = base_vol

    def walk(self, n, drift, vol=None, vmult=1.0):
        vol = self.vol if vol is None else vol
        for _ in range(n):
            o = self.c
            c = o * math.exp(drift + vol * self.r.gauss(0, 1))
            h = max(o, c) * (1 + abs(self.r.gauss(0, 1)) * vol * 0.6)
            l = min(o, c) * (1 - abs(self.r.gauss(0, 1)) * vol * 0.6)
            v = self.base_vol * vmult * (0.7 + 0.6 * self.r.random())
            self.bars.append([o, h, l, c, v])
            self.c = c

    def bar(self, o=None, h=None, l=None, c=None, v=None):
        o = self.c if o is None else o
        h = max(o, c, h or 0)
        l = min(o, c, l or 1e18)
        self.bars.append([o, h, l, c, v if v is not None else self.base_vol])
        self.c = c


def kl_rows(bars, first_open, interval):
    rows = []
    for i, (o, h, l, c, v) in enumerate(bars):
        t = first_open + i * interval
        qv = v * (o + c) / 2
        rows.append([t, s(o), s(h), s(l), s(c), s(v, 3), t + interval - 1, s(qv, 4),
                     int(v / 10) + 1, s(v * 0.5, 3), s(qv * 0.5, 4), "0"])
    return rows


def aggregate(rows1h, interval):
    out = {}
    for r in rows1h:
        k = r[0] - r[0] % interval
        o, h, l, c, v, qv = (float(r[i]) for i in (1, 2, 3, 4, 5, 7))
        if k not in out:
            out[k] = [k, o, h, l, c, v, k + interval - 1, qv]
        else:
            a = out[k]
            a[2] = max(a[2], h)
            a[3] = min(a[3], l)
            a[4] = c
            a[5] += v
            a[7] += qv
    rows = []
    for k in sorted(out):
        a = out[k]
        rows.append([a[0], s(a[1]), s(a[2]), s(a[3]), s(a[4]), s(a[5], 3), a[6], s(a[7], 4),
                     int(a[5] / 10) + 1, s(a[5] * 0.5, 3), s(a[7] * 0.5, 4), "0"])
    return rows


def dump(name, obj, gz=False):
    os.makedirs(OUT, exist_ok=True)
    p = os.path.join(OUT, name)
    if gz:
        with gzip.GzipFile(p + ".gz", "wb", mtime=0) as f:
            f.write(json.dumps(obj, separators=(",", ":")).encode("utf-8"))
    else:
        with open(p, "w", encoding="utf-8") as f:
            json.dump(obj, f, separators=(",", ":"))


# ------------------------------------------------------------------ paths

def sol():
    """Uptrend, pullback to the 4h EMA20, last closed 1h bar reclaims the prior high."""
    p = Path(11, 70.0, 0.0055, 900000)
    p.walk(150 * 24 - 13, 0.00030)
    for _ in range(10):
        p.walk(1, -0.0065, vol=0.002)
    prev_h = p.bars[-1][1]
    p.bar(c=prev_h * 1.004, h=prev_h * 1.006, l=p.c * 0.998, v=1300000)
    p.walk(1, 0.0, vol=0.001)  # forming
    return p


def xrp():
    """Uptrend, 30-bar tight range, wider last bars, then a volume breakout."""
    p = Path(22, 1.2, 0.006, 60000000)
    p.walk(70 * 24 - 32, 0.00025)
    center = p.c
    for k in range(26):
        c = center * (1 + 0.003 * math.sin(k * 1.3))
        p.bar(c=c, h=max(p.c, c) * 1.0015, l=min(p.c, c) * 0.9985, v=50000000)
    for k in range(4):
        c = center * (1 + (0.004 if k % 2 else -0.004))
        p.bar(c=c, h=center * 1.0055, l=center * 0.990, v=60000000)
    hi = max(b[1] for b in p.bars[-20:])
    p.bar(c=hi * 1.006, h=hi * 1.009, l=p.c * 0.999, v=200000000)
    p.walk(1, 0.0, vol=0.001)
    return p


def link():
    """Downtrend, short counter-rally to a new 20-bar high, last bar falls back under it."""
    p = Path(33, 34.0, 0.006, 3000000)
    p.walk(70 * 24 - 26, -0.00035)
    for _ in range(20):
        p.walk(1, 0.0010, vol=0.002)
    prior_hi = max(b[1] for b in p.bars[-20:])
    for k in range(3):
        c = prior_hi * (1.004 + 0.003 * k)
        p.bar(c=c, h=c * 1.002, l=p.c * 0.998, v=4000000)
    p.bar(c=prior_hi * 0.994, h=p.c * 1.001, l=prior_hi * 0.992, v=5000000)
    p.walk(1, 0.0, vol=0.001)
    return p


def btc():
    p = Path(44, 52000.0, 0.004, 9000)
    p.walk(150 * 24 - 1, 0.00018)
    p.walk(1, 0.0, vol=0.001)
    return p


def eth():
    p = Path(55, 2500.0, 0.005, 300000)
    p.walk(70 * 24 - 1, 0.00022)
    p.walk(1, 0.0, vol=0.001)
    return p


def doge():
    p = Path(66, 0.40, 0.007, 900000000)
    p.walk(70 * 24 - 1, 0.0)
    p.walk(1, 0.0, vol=0.001)
    return p


SPECS = {
    # symbol: (path, tick, step, min_qty, funding_last, oi_4h, oi_12h, top_ratio)
    "BTCUSDT": (btc, "0.10", "0.001", "0.001", 0.00010, 0.010, 0.020, 1.30),
    "ETHUSDT": (eth, "0.01", "0.001", "0.001", 0.00040, 0.004, 0.010, 2.10),
    "SOLUSDT": (sol, "0.0100", "0.01", "0.01", 0.00012, 0.010, 0.015, 1.60),
    "XRPUSDT": (xrp, "0.0001", "0.1", "0.1", 0.00010, 0.030, 0.050, 2.80),
    "LINKUSDT": (link, "0.001", "0.01", "0.01", 0.00040, -0.030, -0.060, 1.10),
    "DOGEUSDT": (doge, "0.00001", "1", "1", 0.00005, 0.000, 0.000, 1.00),
}


def oi_series(symbol, last, chg4, chg12, price):
    r = random.Random(sum(ord(ch) for ch in symbol))
    n = 30 * 24
    vals = [last]
    for k in range(1, n):
        if k <= 4:
            vals.append(last / (1 + chg4) ** (k / 4.0))
        elif k <= 12:
            a = last / (1 + chg4)
            vals.append(a * ((1 + chg4) / (1 + chg12)) ** ((k - 4) / 8.0))
        else:
            vals.append(vals[-1] * (1 + r.gauss(0, 0.004)))
    vals.reverse()
    out = []
    for i, v in enumerate(vals):
        ts = FORMING_OPEN - (n - 1 - i) * H1
        out.append({"symbol": symbol, "sumOpenInterest": s(v, 3), "sumOpenInterestValue": s(v * price, 2),
                    "CMCCirculatingSupply": "0", "timestamp": ts})
    return out


def ratio_rows(symbol, ratio, key="longShortRatio"):
    out = []
    for i in range(48):
        ts = FORMING_OPEN - (47 - i) * H1
        rr = ratio * (1 + 0.01 * math.sin(i))
        if key == "buySellRatio":
            out.append({"buySellRatio": s(rr, 4), "buyVol": "1000", "sellVol": s(1000 / rr, 4), "timestamp": ts})
        else:
            la = rr / (1 + rr)
            out.append({"symbol": symbol, "longShortRatio": s(rr, 4), "longAccount": s(la, 4),
                        "shortAccount": s(1 - la, 4), "timestamp": ts})
    return out


def main():
    info_syms, tick24, book, prem = [], [], [], []
    for sym, (fn, tick, step, minq, fr, oi4, oi12, ratio) in SPECS.items():
        p = fn()
        n = len(p.bars)
        first = FORMING_OPEN - (n - 1) * H1
        h1 = kl_rows(p.bars, first, H1)
        dump("klines_%s_1h.json" % sym, h1, gz=True)
        dump("klines_%s_4h.json" % sym, aggregate(h1, 4 * H1), gz=True)
        dump("klines_%s_1d.json" % sym, aggregate(h1, D1), gz=True)
        last = float(h1[-1][4])
        qv24 = sum(float(r[7]) for r in h1[-24:])
        tick24.append({"symbol": sym, "priceChange": "0", "priceChangePercent": s((last / float(h1[-25][4]) - 1) * 100, 3),
                       "lastPrice": s(last), "volume": s(sum(float(r[5]) for r in h1[-24:]), 3),
                       "quoteVolume": s(qv24, 2), "openTime": NOW - D1, "closeTime": NOW, "count": 100000})
        spread = last * 0.00005
        book.append({"symbol": sym, "bidPrice": s(last - spread), "bidQty": "10", "askPrice": s(last + spread),
                     "askQty": "10", "time": NOW})
        prem.append({"symbol": sym, "markPrice": s(last), "indexPrice": s(last), "estimatedSettlePrice": s(last),
                     "lastFundingRate": s(fr, 8), "interestRate": "0.00010000",
                     "nextFundingTime": FORMING_OPEN + 3 * H1, "time": NOW})
        info_syms.append({"symbol": sym, "pair": sym, "contractType": "PERPETUAL", "deliveryDate": 4133404800000,
                          "onboardDate": NOW - 900 * D1, "status": "TRADING", "baseAsset": sym[:-4],
                          "quoteAsset": "USDT", "marginAsset": "USDT",
                          "filters": [{"filterType": "PRICE_FILTER", "tickSize": tick, "minPrice": tick, "maxPrice": "1000000"},
                                      {"filterType": "LOT_SIZE", "stepSize": step, "minQty": minq, "maxQty": "1000000"},
                                      {"filterType": "MIN_NOTIONAL", "notional": "100" if sym == "BTCUSDT" else "5"}]})
        oi = oi_series(sym, 1000000.0 / last * 100, oi4, oi12, last)
        dump("openInterestHist_%s_1h.json" % sym, oi)
        dump("openInterest_%s.json" % sym, {"symbol": sym, "openInterest": oi[-1]["sumOpenInterest"], "time": NOW})
        funding = []
        t = FORMING_OPEN - FORMING_OPEN % (8 * H1)
        for k in range(200):
            ft = t - k * 8 * H1
            funding.append({"symbol": sym, "fundingTime": ft, "fundingRate": s(fr if k == 0 else 0.0001, 8),
                            "markPrice": s(last)})
        funding.reverse()
        dump("fundingRate_%s.json" % sym, funding)
        dump("topLongShortPositionRatio_%s_1h.json" % sym, ratio_rows(sym, ratio))
        dump("globalLongShortAccountRatio_%s_1h.json" % sym, ratio_rows(sym, ratio * 1.1))
        dump("takerlongshortRatio_%s_1h.json" % sym, ratio_rows(sym, 1.05, "buySellRatio"))
    # names the liquidity filter must drop
    for sym, why in (("THINUSDT", "volume"), ("WIDEUSDT", "spread"), ("NEWUSDT", "new"),
                     ("BTCUSDT_261225", "quarter"), ("OLDUSDT", "settling")):
        info_syms.append({"symbol": sym, "pair": sym.split("_")[0],
                          "contractType": "CURRENT_QUARTER" if why == "quarter" else "PERPETUAL",
                          "deliveryDate": 0, "onboardDate": NOW - (10 if why == "new" else 900) * D1,
                          "status": "SETTLING" if why == "settling" else "TRADING", "baseAsset": sym[:4],
                          "quoteAsset": "USDT", "marginAsset": "USDT",
                          "filters": [{"filterType": "PRICE_FILTER", "tickSize": "0.001"},
                                      {"filterType": "LOT_SIZE", "stepSize": "1", "minQty": "1"},
                                      {"filterType": "MIN_NOTIONAL", "notional": "5"}]})
        qv = 20000000 if why == "volume" else 300000000
        tick24.append({"symbol": sym, "priceChangePercent": "1.0", "lastPrice": "1.0", "volume": "1",
                       "quoteVolume": s(qv, 2), "openTime": NOW - D1, "closeTime": NOW, "count": 10})
        sp = 0.002 if why == "spread" else 0.0001
        book.append({"symbol": sym, "bidPrice": "1.0", "bidQty": "1", "askPrice": s(1 + sp), "askQty": "1", "time": NOW})
    dump("exchangeInfo.json", {"timezone": "UTC", "serverTime": NOW, "symbols": info_syms})
    dump("ticker_24hr.json", tick24)
    dump("ticker_bookTicker.json", book)
    dump("premiumIndex.json", prem)
    with open(os.path.join(OUT, "README.md"), "w", encoding="utf-8") as f:
        f.write("# 固定測試資料（合成，非真實行情）\n\n"
                "由 tests/make_fixtures.py 依 Binance 回傳格式產生，現在時間定在 2026-12-18 21:05（台灣）。\n"
                "價格、交易規則（tickSize、stepSize）都是編的，只用來驗證程式邏輯。\n"
                "要用真實資料，請在自己電腦上用 --record 目錄 存下 Binance 回應，再用 --offline 目錄 重跑。\n")
    print("wrote", OUT)


if __name__ == "__main__":
    sys.exit(main())
