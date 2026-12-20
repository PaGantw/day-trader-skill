---
name: trader-alerts
description: >-
  價格提醒（Price Alerts）。檢查持倉是否碰到止損、止盈、時間止損（看進場後每根 1h K 線加標記價格），
  浮虧接近 −0.7R、浮盈超過 1R 時提示（保本只能往盈利方向移），也可以設自訂價位提醒；
  每個提醒只響一次。Use when the user says「提醒我」「到價通知」「檢查持倉」「止損到了沒」
  "alert me", "price alert", "check my position", "did my stop hit".
argument-hint: "check | add SYMBOL --above X | --below X | list | clear"
---

# trader-alerts

`${CLAUDE_SKILL_DIR}` 是這個 SKILL.md 所在資料夾。Windows 上把 `python3` 換成 `python`。

```bash
python3 "${CLAUDE_SKILL_DIR}/alerts.py" check
python3 "${CLAUDE_SKILL_DIR}/alerts.py" add BTCUSDT --above 100000 --note "整數關卡"
python3 "${CLAUDE_SKILL_DIR}/alerts.py" list
python3 "${CLAUDE_SKILL_DIR}/alerts.py" clear
```

結束碼：0 有新提醒、1 沒有。可以用 Claude Code 的排程或系統排程每 5～15 分鐘跑一次 `check`。

已響過的提醒記在 `trader/state/alerts.json`。提醒只是通知：止損止盈要靠你在 Binance 掛好的單，
這個工具不會替你平倉。
