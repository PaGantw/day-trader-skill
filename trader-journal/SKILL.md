---
name: trader-journal
description: >-
  交易紀錄與復盤（Journal）。成交後記錄持倉（只接受通過風控的單，同時一單、數量不能大於單據），
  平倉時算損益、R 倍數、手續費與資金費，更新本金；本金低於 190U 自動鎖一週，
  並提示是否觸發連虧冷靜（2 筆 24 小時）或日／週熔斷（8U／10U）。
  review 統計勝率、盈虧比、最大連虧、各型態成績，並標出沒照計畫的交易。
  Use when the user says「成交了」「記錄」「平倉了」「復盤」「這週成績」「本金多少」
  "log my trade", "I got filled", "closed my trade", "review my trades".
argument-hint: "init | open --fill P | close --price P --reason stop|target|time|manual | status | review"
---

# trader-journal

`${CLAUDE_SKILL_DIR}` 是這個 SKILL.md 所在資料夾。Windows 上把 `python3` 換成 `python`。

```bash
python3 "${CLAUDE_SKILL_DIR}/journal.py" init --balance 200
python3 "${CLAUDE_SKILL_DIR}/journal.py" open --fill 267.70                    # Binance 成交均價
python3 "${CLAUDE_SKILL_DIR}/journal.py" close --price 274.38 --reason target --funding 0.03
python3 "${CLAUDE_SKILL_DIR}/journal.py" status
python3 "${CLAUDE_SKILL_DIR}/journal.py" review --last 20
```

## 讀寫的檔案

| 檔案 | 內容 |
| --- | --- |
| `trader/account.json` | 本金、起始本金、`locked_until`、異動歷史 |
| `trader/positions.json` | 倉位表：目前持倉（最多一筆）、止損移動紀錄 |
| `trader/journal.csv` | 交易紀錄（UTF-8 BOM，Excel 可直接開） |

journal.csv 欄位：id、opened、closed、symbol、setup、direction、entry、exit、qty、stop_plan、stop_final、
target、reason、pnl_usdt、fees_usdt、funding_usdt、risk_usdt、r_multiple、checks_score、followed_plan、balance_after、note。

## 復盤怎麼判對錯

- 照計畫：止盈、止損（虧損在 1.15R 內）、時間止損。
- 要檢討：手動提前出場（followed_plan = N）、虧損超過 1.15R（滑點或跳空）。
- 樣本少於 30 筆時，勝率只當參考。

## 怎麼回報

重點先寫損益與本金，再寫復盤一句話。碰到停一週時明確告訴使用者解鎖時間，不提供提前解鎖的方法。
