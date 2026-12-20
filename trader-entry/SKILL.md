---
name: trader-entry
description: >-
  進場時機（Entry Timer）。逐根 1h K 線判斷型態「等待／觸發／作廢」，只用已收盤的 K 線，
  正在走的那根不算；觸發後如果價格已跑超過 0.25 ATR 就作廢不追；資料超過一根沒更新就回報資料不足。
  寫 trader/signal.json 給 trader-derivs、trader-exit、trader-risk。
  Use when the user says「可以進場了嗎」「觸發了沒」「盯著這檔」「幫我看 SOL」
  "is it time to enter", "watch this setup", "did it trigger".
argument-hint: "check|watch SYMBOL [--setup pullback|breakout|divergence]"
---

# trader-entry

`${CLAUDE_SKILL_DIR}` 是這個 SKILL.md 所在資料夾。Windows 上把 `python3` 換成 `python`。

```bash
python3 "${CLAUDE_SKILL_DIR}/entry.py" check SOLUSDT                    # 型態用 watchlist 的，沒有就自動選
python3 "${CLAUDE_SKILL_DIR}/entry.py" check SOLUSDT --setup breakout
python3 "${CLAUDE_SKILL_DIR}/entry.py" watch SOLUSDT --every 60 --max-hours 12
```

結束碼：0 觸發、3 等待、2 作廢、1 資料不足或錯誤。

## 判斷規則

- 只看「最後一根已收盤」的 1h K 線（closeTime 早於現在）。
- **觸發**：這根收盤符合型態條件；或之前已觸發、但現價離觸發收盤價不到 `chase_atr`（0.25 ATR）。
- **等待**：條件還沒成立，回報觸發價位與下一根收盤時間。
- **作廢**：型態被破壞、方向翻轉、掃描後超過 `expiry_bars` 根沒觸發，或錯過觸發已跑太遠（不追價）。
- **資料不足**：最後一根已收盤 K 線超過 1 根週期沒更新，或 K 線不夠算指標。

## 讀寫的檔案

| 檔案 | 內容 |
| --- | --- |
| `trader/watchlist.json` | 讀：掃描時的型態、方向與時間（算逾時） |
| `trader/signal.json` | 寫：state、觸發收盤價、觸發價位、建議止損、ATR、K 線收盤時間、來源 |

## 怎麼回報

第一行：幣種、型態、方向、狀態。再列理由與資料時間。觸發時提示下一步 `/trader-derivs` 和 `/trader-exit`；
等待時告訴使用者下一根幾點收盤。不要在 K 線收盤前說「觸發」。
