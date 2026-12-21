---
name: trader-brief
description: >-
  每日簡報（Daily Brief）。重點先寫：今天能不能交易（停一週、連虧冷靜、日／週熔斷、已有持倉、週末流動性）
  與首選幣種；接著是 BTC／ETH 趨勢與資金費率、大盤狀態（偏多／中性／偏空）、持倉現況（浮動 R、離止損止盈、時間止損剩幾小時）、
  掃描前 5 名、本金離 190U 還能承受幾筆虧損、近 7 天損益。輸出 Markdown，可存成 trader/briefs/日期.md。
  Use when the user says「簡報」「今天怎樣」「早安」「盤前」「日報」
  "daily brief", "morning brief", "what's the plan today".
argument-hint: "[--write]"
---

# trader-brief

`${CLAUDE_SKILL_DIR}` 是這個 SKILL.md 所在資料夾。Windows 上把 `python3` 換成 `python`。

```bash
python3 "${CLAUDE_SKILL_DIR}/brief.py"            # 印出 Markdown
python3 "${CLAUDE_SKILL_DIR}/brief.py" --write    # 另存 trader/briefs/YYYY-MM-DD.md
```

簡報讀 trader/watchlist.json（超過 4 小時標過期）、trader/positions.json、trader/account.json、
trader/journal.csv，並即時抓 BTCUSDT、ETHUSDT 的 K 線、24h 行情與資金費率。
大盤狀態優先讀 4 小時內的 trader/state/regime.json，沒有就當場用 trader-regime 的同一套算法算一次（不存檔）。

如果使用者有自己的簡報範例，照範例的段落順序調整 `brief.py` 的 `build()`，資料欄位不變。

## 怎麼回報

原文照貼，重點那一行放最前面。不要加入沒有來源的數字。
