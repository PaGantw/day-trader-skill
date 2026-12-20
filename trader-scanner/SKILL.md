---
name: trader-scanner
description: >-
  幣種掃描（Chart Scanner）。掃 Binance 全部 USDT 永續合約：先用 24h 成交額、
  點差、上市天數過濾流動性，再用日線濾網＋4h／1h 找三種型態（趨勢回踩、區間突破、
  資金費率／未平倉量背離），依型態狀態、趨勢強度、波動、流動性、費率擁擠度評分，
  列前 5 名與理由，寫 trader/watchlist.json 給 trader-entry、trader-derivs、trader-brief。
  Use when the user says「掃描」「找幣」「今天做什麼」「有什麼機會」「選幣」
  "scan the market", "find setups", "what should I trade", or at the start of a session.
argument-hint: "[universe | scan] [--symbols A,B]"
---

# trader-scanner

選幣是一天的第一步。掃描結果是「符合規則的清單」，不是買賣建議；型態出現不代表會漲跌。

`${CLAUDE_SKILL_DIR}` 是這個 SKILL.md 所在資料夾。Windows 上把 `python3` 換成 `python`。

```bash
python3 "${CLAUDE_SKILL_DIR}/scan.py" universe                 # 流動性過濾 -> trader/universe.json
python3 "${CLAUDE_SKILL_DIR}/scan.py" scan                     # 前 5 名 -> trader/watchlist.json
python3 "${CLAUDE_SKILL_DIR}/scan.py" scan --symbols SOLUSDT,XRPUSDT
python3 "${CLAUDE_SKILL_DIR}/scan.py" scan --record trader/live-fixtures   # 順便把原始回應存成固定資料
```

共用參數（11 個 skill 都有）：`--offline DIR` 讀固定資料不連網、`--record DIR` 存原始回應、
`--now "2026-12-18 21:05"`（台灣時間）固定時鐘、`--json`、`--no-write`、`--config FILE`。

## 讀寫的檔案

| 檔案 | 內容 |
| --- | --- |
| `trader/config.json` | 門檻（從 trader-budget/config.example.json 複製） |
| `trader/universe.json` | 流動性過濾結果與每檔交易規則（tickSize、stepSize），12 小時內重用 |
| `trader/watchlist.json` | `hits`（前 5 名）、`all`（全部掃過的）、`as_of`、`data_until` |

## 流動性過濾（依序）

1. 只留 `contractType=PERPETUAL`、`quoteAsset=USDT`、`status=TRADING`。
2. 不在 `blocked` 名單。
3. 上市滿 `min_listing_days`（預設 30 天，用 `onboardDate`）。
4. 24h 成交額 ≥ `min_quote_volume_usdt`（預設 5,000 萬 U）。
5. 買賣點差 ≤ `max_spread_pct`（預設 0.05%，用 bookTicker）。

再取成交額前 `scan_candidates`（預設 40）檔抓 K 線。

## 三種型態（scanner、entry、timemachine 共用同一套規則）

| 型態 | 方向 | 觸發（1h 收盤確認） | 作廢 |
| --- | --- | --- | --- |
| 趨勢回踩 | 日線收在 EMA50 同側且 4h EMA20/EMA50 同向 | 最近 6 根曾回到 4h EMA20 ± 0.5 ATR，1h 收盤越過前一根高（低）點且在 EMA20 同側 | 4h 收盤破 EMA50；12 根未觸發 |
| 區間突破 | 同上 | 1h 收盤首次突破前 20 根高（低）點、量 ≥ 1.5 倍均量、ATR(5) > ATR(20) | 收回區間；6 根未觸發 |
| 費率／OI 背離 | 只看日線 | 近 3 根創 20 根新高（低），OI 12h 下降、費率 ≥ +0.02%（做空）或 ≤ −0.02%（做多），1h 收盤回到前高下方（前低上方） | 再創新高（低）；8 根未觸發 |

## 評分（0～100）

型態觸發 50／就緒 30、趨勢強度（離 4h EMA50 幾個 ATR，最多 15）、1h 波動適中（0.4%～2% 給 10）、
流動性名次（最多 10）、費率不擁擠 +5／擁擠 −10、突破時 OI 同步增加 +5。每項分數都列在理由裡。

## 怎麼回報

重點先寫：前 5 名表格（幣種、型態、方向、狀態、分數），每檔一行理由，再寫資料時間與來源。
週末或清晨流動性薄時提醒「不追價」。下一步建議 `/trader-entry 幣種`。
