---
name: trader-risk
description: >-
  風控閘門（Risk Manager）。每張單出單據前必過：同時只有一單、不加倉不攤平、
  打到止損預計虧損 ≤ 約 4U（最多 4.4U）、本金低於 190U 停一週、五項檢查至少 4 個 ✓、
  盈虧比 ≥ 1.5R、強平距離 ≥ 止損 2 倍、訊號是最新一根收盤觸發、連虧 2 筆冷靜 24 小時、
  單日虧 8U 停到隔天、單週虧 10U 停到下週一、週末或流動性薄時現價離觸發價超過 0.25 ATR 不追價；
  逆大盤（trader-regime）只警告。任何一項不過就 BLOCK 並說明原因；設定檔不能放寬硬規則。
  寫 trader/state/risk.json 給 trader-ticket。
  Use when the user says「能不能做」「風控」「檢查這張單」「有沒有違規」
  "risk check", "can I take this trade", "is this safe", always before /trader-ticket.
argument-hint: "[--price CURRENT]"
---

# trader-risk

`${CLAUDE_SKILL_DIR}` 是這個 SKILL.md 所在資料夾。Windows 上把 `python3` 換成 `python`。

```bash
python3 "${CLAUDE_SKILL_DIR}/check.py"                 # trader/orders.json -> PASS / BLOCK
python3 "${CLAUDE_SKILL_DIR}/check.py" --price 268.1   # 指定現價（預設抓標記價格）
```

結束碼：0 全部 PASS、2 有 BLOCK、1 錯誤。

## 檢查

| 檢查 | BLOCK 條件 |
| --- | --- |
| 格式 | 數量 ≤ 0、止損或止盈在錯的一側 |
| 倉位計算 | trader-budget 回報的任何問題 |
| 本金鎖 | `locked_until` 未到，或本金 < 190U |
| 連虧冷靜 | trader/journal.csv 最後連續 2 筆虧損，最後一筆平倉後 24 小時內 |
| 單日熔斷 | 今天（台灣時間）已平倉合計虧 ≥ 8U，停到隔天 00:00 |
| 單週熔斷 | 本週一 00:00 起合計虧 ≥ 10U，停到下週一 00:00 |
| 交易紀錄 | journal.csv 有讀不懂的平倉時間或損益（寧可擋，修好再做） |
| 單一持倉 | trader/positions.json 已有持倉（同幣種另註明不加倉、不攤平） |
| 單筆風險 | 數量 × 每單位虧損 > 4U × 1.1 |
| 五項檢查 | 沒有這筆的 trader/derivs.json、超過 1 小時、或 ✓ 少於 4 |
| 盈虧比 | < 1.5R |
| 強平距離 | < 止損距離 × 2 |
| 收盤觸發 | 訊號不是同方向觸發，或之後又收了新 K 線 |
| 時間止損／進場時效 | 已經過了 |
| 不追價 | 週末、清晨 5～7 點或成交額偏低時，現價離觸發價 > 0.25 ATR（平日只警告） |
| 大盤狀態 | **只警告不擋**：逆大盤、同方向資金費擁擠、BTC 波動劇烈、沒跑或超過 4 小時沒跑 trader-regime |

## 硬規則

`risk_per_trade_usdt` 不能大於 4、`risk_tolerance_pct` 不能大於 10、`min_balance_usdt` 不能小於 190、
`lock_days` 不能小於 7、`min_checks` 不能小於 4、`cooldown_losses` 不能大於 2、`cooldown_hours` 不能小於 24、
`daily_loss_usdt` 不能大於 8、`weekly_loss_usdt` 不能大於 10。設定檔寫得更寬會被改回來並提示。

冷靜期與熔斷的做法參考 tradermonty/claude-trading-skills 的 drawdown-circuit-breaker 與
pre-trade-discipline-gate（MIT），改成讀 trader/journal.csv、用台灣時間。

## 怎麼回報

第一行 PASS 或 BLOCK 與第一個原因，再逐項列 ✓／✗／！。BLOCK 的單不要幫使用者想辦法繞過。
