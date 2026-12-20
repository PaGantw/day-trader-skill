---
name: trader-ticket
description: >-
  下單單據（Order Ticket）。只把通過 trader-risk 的單（指紋相符、30 分鐘內）印成
  Binance 手動下單步驟：逐倉、槓桿、限價開多／開空的價格與數量、止盈止損（標記價格觸發）、
  限價單有效時間、時間止損。不下單、不連帳戶、不需要 API key。寫 trader/ticket.txt。
  Use when the user says「出單」「給我單據」「怎麼下單」「下單步驟」
  "give me the ticket", "order slip", "how do I place it".
argument-hint: "[show]"
---

# trader-ticket

原專案的 trader-broker 會替你送單；這裡刻意改成只出「單據」，由你自己在 Binance 手動下單。

`${CLAUDE_SKILL_DIR}` 是這個 SKILL.md 所在資料夾。Windows 上把 `python3` 換成 `python`。

```bash
python3 "${CLAUDE_SKILL_DIR}/ticket.py"
```

結束碼：0 出單、2 不出單（原因寫在第一行）。

## 什麼時候不出單

- 沒有 trader/state/risk.json，或結果超過 30 分鐘。
- 單據在風控之後被改過（指紋不符）。
- 風控是 BLOCK。

## 怎麼回報

把單據原文給使用者，不要改數字。提醒：限價單沒成交就撤、不改市價追；成交後用
`/trader-journal open --fill 成交價` 記錄。永遠不要替使用者下單或要 API key。
