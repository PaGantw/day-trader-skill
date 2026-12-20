---
name: trader-derivs
description: >-
  衍生品數據與五項檢查表。抓 Binance 資金費率、未平倉量（即時與 1h 歷史）、
  大戶持倉多空比、散戶帳戶多空比、主動買賣比，每個數字標時間與來源，
  填五項檢查（✓／✗／？，？不計分，至少 4 個 ✓ 才可進場）；
  爆倉與 ETF 流向不在 Binance 公開接口，固定標「資料不足」。寫 trader/derivs.json 給 trader-risk。
  Use when the user says「資金費率」「未平倉」「多空比」「檢查表」「五項檢查」
  "funding", "open interest", "long short ratio", "checklist".
argument-hint: "[SYMBOL] [--direction long|short]"
---

# trader-derivs

`${CLAUDE_SKILL_DIR}` 是這個 SKILL.md 所在資料夾。Windows 上把 `python3` 換成 `python`。

```bash
python3 "${CLAUDE_SKILL_DIR}/derivs.py"                          # 幣種與方向取自 trader/signal.json
python3 "${CLAUDE_SKILL_DIR}/derivs.py" SOLUSDT --direction long --setup pullback
```

結束碼：0 可進場（≥ 4 個 ✓）、2 不可進場、1 錯誤。

## 五項檢查表

| # | 項目 | ✓ 的條件 |
| --- | --- | --- |
| 1 | 趨勢一致 | 日線（收盤 vs EMA50）與 4h（EMA20 vs EMA50）都和這筆同向 |
| 2 | 型態觸發 | trader/signal.json 是這檔、同方向、狀態「觸發」（收盤確認） |
| 3 | 資金費率不擁擠 | 我方要付的費率 ≤ 0.03%／8h（做多看正費率，做空看負費率） |
| 4 | 未平倉量確認 | 突破：OI 4h 增加；回踩：OI 4h 變動在 ±5% 內；背離：OI 12h 下降 |
| 5 | 多空比不擁擠 | 大戶持倉多空比：做多 ≤ 2.5，做空 ≥ 0.6 |

資料抓不到、超過 2 小時沒更新、或即時 OI 與歷史差超過 10%（互相矛盾），該項標「？」不計分，
不可用猜的。門檻都在 `trader/config.json`，但 `min_checks` 不能低於 4（trader-risk 會強制）。

## 資料來源（全部免 API key）

`/fapi/v1/premiumIndex`、`/fapi/v1/fundingRate`、`/fapi/v1/openInterest`、
`/futures/data/openInterestHist`、`/futures/data/topLongShortPositionRatio`、
`/futures/data/globalLongShortAccountRatio`、`/futures/data/takerlongshortRatio`、`/fapi/v1/klines`。

## 怎麼回報

第一行：幾個 ✓、可不可以進場。然後五項逐行（✓／✗／？＋數字），再列參考數據與每個數字的時間來源。
