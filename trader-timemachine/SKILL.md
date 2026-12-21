---
name: trader-timemachine
description: >-
  時光機（Time Machine）。用過去 60 天（可調）的 1h K 線，照同一套型態規則逐根重播，
  含手續費、滑點、實際資金費，回報觸發次數、勝率、盈虧比、每筆期望、最大連虧、最大回撤；
  樣本少於 30 筆直說、少於 10 筆不下結論。最後 30% 期間另算樣本外，前後差太多標「可能過度擬合」；
  並按進場時 BTC 趨勢分成順大盤／逆大盤／不明各算勝率。再用這檔最近 500 根 1h K 線重抽 10,000 次模擬目前計畫，
  回報先到止盈／止損／時間止損的比例，以及照歷史結果碰到 190U 停一週線的機率。
  Use when the user says「回測」「重播」「勝率多少」「值不值得做」「模擬」
  "backtest", "replay", "what are the odds", "simulate this trade".
argument-hint: "run [--symbol X --setup Y --days 60 --oos 30 --paths 10000 --seed 7]"
---

# trader-timemachine

`${CLAUDE_SKILL_DIR}` 是這個 SKILL.md 所在資料夾。Windows 上把 `python3` 換成 `python`。

```bash
python3 "${CLAUDE_SKILL_DIR}/timemachine.py" run                    # 幣種、型態、方向取自 trader/plan.json
python3 "${CLAUDE_SKILL_DIR}/timemachine.py" run --symbol SOLUSDT --setup pullback --direction both --days 120
python3 "${CLAUDE_SKILL_DIR}/timemachine.py" run --paths 10000 --seed 7 --write   # -> trader/state/timemachine.json
```

## 重播規則（和實盤同一套）

- 每根 1h 收盤時只用當時已存在的資料判斷（`trader_lib.Market.at`），觸發就以收盤價加滑點進場。
- 止損、止盈與 trader-exit 相同；同一根同時碰到止損與止盈，算止損（保守）。跳空穿過止損以開盤價成交。
- 一次只持一單，出場後才找下一次觸發。
- 成本：吃單手續費 0.05% × 2、滑點 0.02% × 2、持倉期間每次資金費結算（做多付正費率）。
- 樣本外驗證（`--oos 30`，0 = 關閉）：期間前 70% 是樣本內、後 30% 是樣本外，各算每筆期望。
  兩段都至少 5 筆才判斷：樣本內為正、樣本外轉負標「可能過度擬合或行情已改變」；差超過 0.3R 標「不穩定」。
  規則本身沒有用資料擬合，但如果你照最近的回測改過 config.json 參數，這一段就是在檢查那次調整。
- 按大盤分組：每筆交易進場時，看 BTC 日線收盤 vs EMA50 與 4h EMA20/50 是否同向，
  和交易方向一致算「順大盤」、相反算「逆大盤」、BTC 自己不一致算「不明」。
  （歷史上算不出全市場寬度，所以這裡只用 BTC 趨勢，和 trader-regime 的分數不完全相同。）
- 做法參考 agiprolabs/claude-trading-skills 的 walk-forward-validation 與 regime-detection（MIT），改寫成純標準庫。
- 背離型態需要 OI 歷史，Binance 只保留約 30 天，所以只能重播這段。

## 怎麼回報

第一行講結論（正期望／接近打平／負期望，或樣本太少）。再列勝率、盈虧比、期望值、最大連虧、回撤，
接著是樣本外驗證與順／逆大盤的分組結果（分組後樣本更少，要說），最後是 10,000 次模擬結果與停一週線機率。一定要說：模擬不是預測，歷史沒發生過的事件不在裡面。
