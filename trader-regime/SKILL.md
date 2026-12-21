---
name: trader-regime
description: >-
  大盤狀態濾網（Market Regime）。只用 Binance 公開資料判斷整個合約市場偏多、中性或偏空（0–100 分）：
  BTC 趨勢 40%（日線 EMA50 位置與斜率、4h EMA20/50）、寬度 40%（成交額前 20 名有幾成站上日線 EMA50）、
  動能 20%（幾成 7 天上漲）；另標資金費擁擠與 BTC 波動劇烈。寫 trader/state/regime.json，
  trader-risk 逆大盤時警告（不擋單），trader-brief 放在重點與大盤段落。
  Use when the user says「大盤」「市場狀態」「現在偏多還偏空」「適合做多嗎」
  "market regime", "risk-on or risk-off", "is the market bullish".
argument-hint: "[--top 20]"
---

# trader-regime

`${CLAUDE_SKILL_DIR}` 是這個 SKILL.md 所在資料夾。Windows 上把 `python3` 換成 `python`。

```bash
python3 "${CLAUDE_SKILL_DIR}/regime.py"            # -> trader/state/regime.json
python3 "${CLAUDE_SKILL_DIR}/regime.py" --top 30   # 寬度與動能改用前 30 名
```

結束碼：0 有結果、2 資料不足、1 錯誤。結果超過 4 小時，trader-risk 會要你重跑。

## 怎麼算

| 項目 | 權重 | 算法 |
| --- | --- | --- |
| BTC 趨勢 | 40% | 三票：日線收在 EMA50 上方、EMA50 比 10 天前高、4h EMA20 > EMA50；每票 33 分 |
| 寬度 | 40% | 通過流動性過濾、成交額前 20 名中，日線收在 EMA50 上方的比例 |
| 動能 | 20% | 同一批幣 7 天上漲的比例 |

60 分以上偏多、40 分以下偏空，中間是中性。缺的項目權重分給其他項；BTC 抓不到或可用權重不到 60%，
就標「資料不足」。兩個旗標不影響分數，但會出現在 trader-risk 的警告裡：

- 平均資金費 ≥ 0.03% 多方擁擠（做多警告）；≤ −0.03% 空方擁擠（做空警告）。
- BTC 1h ATR 在近 30 天第 90 百分位以上：波動劇烈（多空都警告）。

做法參考 tradermonty/claude-trading-skills 的 crypto-regime-analyzer（MIT），
但拿掉了 CoinGecko 的 BTC 市佔（Binance 沒有這個資料），全部改用 Binance 合約行情。

## 怎麼回報

第一行講偏多／中性／偏空與分數，再說分數主要來自哪一項、有沒有旗標。
這是描述現況，不是預測；門檻是經驗值，沒有回測驗證過，要照實說。
