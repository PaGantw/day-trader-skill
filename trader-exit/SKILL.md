---
name: trader-exit
description: >-
  出場計畫（Exit Planner）。進場前先定止損、止盈、時間止損：止損用結構位（太近或太遠改用 1.5 ATR），
  止盈預設 2R，時間止損預設 12 根 1h；價格對齊 tickSize，止損往遠離進場方向取整。
  持倉後只能用 trail 把止損往盈利方向移，往虧損方向一律拒絕。寫 trader/plan.json。
  Use when the user says「止損放哪」「止盈」「出場計畫」「移止損」「保本」
  "where is my stop", "set my target", "trail my stop", "move stop to breakeven".
argument-hint: "plan|trail|show [--stop structure|atr|PRICE] [--target-r 2]"
---

# trader-exit

`${CLAUDE_SKILL_DIR}` 是這個 SKILL.md 所在資料夾。Windows 上把 `python3` 換成 `python`。

```bash
python3 "${CLAUDE_SKILL_DIR}/exit.py" plan                                   # trader/signal.json -> trader/plan.json
python3 "${CLAUDE_SKILL_DIR}/exit.py" plan --stop atr --target-r 2.5 --time-bars 8
python3 "${CLAUDE_SKILL_DIR}/exit.py" trail --stop 266.5                      # 只能往盈利方向
python3 "${CLAUDE_SKILL_DIR}/exit.py" show
```

## 規則

- 進場價：觸發收盤價（限價單，只等下一根 1h 收盤前）。訊號還在「等待」時用觸發價位做預先計畫。
- 止損：結構位（回踩區低點、突破位減 1 ATR 或區間中點、背離高點加 0.2 ATR）。距離小於 0.5 ATR 或大於 3 ATR 時改用 `stop_atr_mult`（1.5）ATR。
- 止盈：`target_r`（2R）；盈虧比低於 1.5R 的單 trader-risk 會擋。
- 時間止損：觸發 K 線收盤後 `time_stop_bars`（12）根 1h 還沒出場就平倉。
- 移止損：做多只能往上、做空只能往下，也不能越過現價（那等於直接平倉）。被拒絕結束碼 2。

## 讀寫的檔案

| 檔案 | 內容 |
| --- | --- |
| `trader/signal.json` | 讀：觸發價、建議止損、ATR |
| `trader/plan.json` | 寫：entry、stop、target、time_stop、R 倍數 |
| `trader/positions.json` | trail 讀寫：止損與 stop_history |

## 怎麼回報

列進場、止損（距離 %）、止盈（R）、時間止損的台灣時間。移止損成功時提醒到 Binance 改單（觸發價用標記價格）。
