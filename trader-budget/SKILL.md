---
name: trader-budget
description: >-
  倉位計算（Budget Manager）。依「每筆打到止損最多虧約 4U（含手續費與滑點）」算數量，
  對齊 stepSize、最小數量與最小名目；選最低可用槓桿（保證金不超過本金 50%、最高 10x，逐倉），
  估算強平價並檢查離進場至少是止損距離的 2 倍。寫 trader/orders.json 給 trader-risk。
  Use when the user says「下多少」「倉位」「槓桿」「保證金」「強平價」
  "position size", "how much leverage", "size my trade", "liquidation price".
argument-hint: "[--balance 200]"
---

# trader-budget

`${CLAUDE_SKILL_DIR}` 是這個 SKILL.md 所在資料夾。Windows 上把 `python3` 換成 `python`。

第一次使用：把 `config.example.json` 複製成專案裡的 `trader/config.json`，再改本金等設定。

```bash
python3 "${CLAUDE_SKILL_DIR}/size.py"                  # trader/plan.json -> trader/orders.json
python3 "${CLAUDE_SKILL_DIR}/size.py" --balance 215
```

結束碼：0 沒問題、2 有問題（列在 problems，trader-risk 會 BLOCK）。

## 計算

1. 每單位虧損 = |進場 − 止損| + 進場 ×（手續費＋滑點）+ 止損 ×（手續費＋滑點）。
2. 數量 = 4U ÷ 每單位虧損，往下對齊 stepSize；小於最小數量就回報「單位太大」。
3. 槓桿 = 讓保證金 ≤ 本金 × 50% 的最低整數槓桿，上限 10x。
4. 強平價（逐倉估算）：做多 = 進場 ×(1 − 1/槓桿) ÷ (1 − 維持保證金率)，做空 = 進場 ×(1 + 1/槓桿) ÷ (1 + 維持保證金率)。
   維持保證金率要用簽名接口才拿得到，這裡用設定檔的保守值（BTC 0.4%、ETH 0.5%、其他 2%），單據上標「估算」。

本金來源依序：`--balance`、`trader/account.json`（trader-journal 維護）、`config.account_usdt`。
