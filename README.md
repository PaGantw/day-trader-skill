# Day Trader skill：Binance USDT 永續合約版

12 個 Claude skill，幫你做 1 小時／4 小時的合約單：看大盤、選幣、判斷進場、定止損止盈、算倉位、
風控把關、出手動下單單據、提醒、記錄與復盤。**只出單據，不下單**，不需要 API key。

改寫自 [Jakeschincariol/day-trader-skill](https://github.com/Jakeschincariol/day-trader-skill)（美股版，MIT）：
保留它的骨架（每個 skill 一個資料夾、純標準庫 Python、共用 `trader/` 資料夾、離線固定資料測試），
內容全部換成 Binance 合約。

## 安裝

需要 Python 3.8 以上，不用 pip 安裝任何套件。

```bash
git clone https://github.com/PaGantw/day-trader-skill.git
cp -r day-trader-skill/trader-* ~/.claude/skills/          # Windows：複製到 %USERPROFILE%\.claude\skills\
```

或用 `dist/` 裡的 `.skill` 檔逐一安裝，或 `dist/day-trader-skill.zip` 整包解壓到 `~/.claude/skills/`。
第一次使用，把 `trader-budget/config.example.json` 複製到你專案的 `trader/config.json`，改本金。

Windows 上指令裡的 `python3` 換成 `python`。

## 十二個 skill

| 指令 | 對應原專案 | 做什麼 |
| --- | --- | --- |
| `/trader-scanner` | trader-scanner | 全市場流動性過濾，三種型態評分，列前 5 名與理由 |
| `/trader-derivs` | trader-news | 資金費率、未平倉量、多空比；填五項檢查表 |
| `/trader-entry` | trader-entry | 逐根 1h 收盤判斷 等待／觸發／作廢 |
| `/trader-exit` | trader-exit | 進場前定止損、止盈、時間止損；止損只往盈利方向移 |
| `/trader-timemachine` | trader-timemachine | 歷史重播＋樣本外驗證＋順／逆大盤分組＋10,000 次模擬，含手續費、滑點、資金費 |
| `/trader-budget` | trader-budget | 以每筆約 4U 風險算數量、槓桿、保證金、強平距離 |
| `/trader-regime` | （新增） | 大盤狀態：偏多／中性／偏空 0–100 分，資金費擁擠與波動劇烈旗標 |
| `/trader-risk` | trader-risk | 風控閘門，任何一項不過就 BLOCK；含連虧冷靜與日／週熔斷 |
| `/trader-ticket` | trader-broker | 只印 Binance 手動下單單據，不下單 |
| `/trader-alerts` | trader-alerts | 止損、止盈、時間止損與自訂價位提醒 |
| `/trader-journal` | trader-analyst | 記錄成交與平倉、倉位表、復盤、本金低於 190U 鎖一週 |
| `/trader-brief` | trader-pelosi | 每日簡報：能不能交易、大盤、持倉、候選、風控狀態 |

## 一筆單怎麼走

```
regime -> scanner -> entry -> derivs -> exit -> timemachine -> budget -> risk -> ticket   （進場前）
alerts：止損、止盈、時間止損                                               （持倉中）
journal open / close / review；brief 每天一次                              （記錄與復盤）
```

用固定資料跑一次（2026-12-18 21:05 台灣時間，SOLUSDT 趨勢回踩，合成資料）：

0. **regime**：大盤偏多 83.2 分（BTC 趨勢 100、寬度 83、動能 50），旗標：BTC 1h 波動第 92 百分位。
1. **scanner**：11 檔合約剔除 5 檔（成交額低、點差大、上市未滿 30 天、季度合約、非交易中），
   前 3 名 XRPUSDT 區間突破 88 分、SOLUSDT 趨勢回踩 80 分、LINKUSDT 費率／OI 背離 62 分。
2. **entry**：SOLUSDT 21:00 收盤 267.64，回踩 4h EMA20 後站上前高 266.58 → 觸發。
3. **derivs**：5/5 ✓（趨勢一致、收盤觸發、費率 0.012%、OI 4h +1.0%、大戶多空比 1.60）。
4. **exit**：進場 267.64、止損 264.27（結構，1.26%）、止盈 274.38（2R）、時間止損 12-19 09:00。
5. **timemachine**：過去 60 天同規則觸發 54 次，勝率 50%、盈虧比 1.23、每筆 +0.09R，結論「接近打平」；
   樣本外（最後 30%）+0.14R、樣本內 +0.06R，前後一致；順大盤 42 筆每筆 +0.10R、大盤不明 12 筆 +0.07R。
   照這段歷史，接下來 10 筆碰到 190U 停一週線的機率 27.5%。
6. **budget**：數量 1.06、3x 逐倉、保證金 94.57U，打到止損虧 3.97U（含成本）。
7. **risk**：全部通過 → PASS（冷靜期與熔斷未觸發；大盤波動劇烈只警告）。
8. **ticket**：印出逐倉 3x、限價開多 267.64 × 1.06、止盈止損用標記價格觸發、22:00 前沒成交就撤單。

## 風控硬規則（設定檔不能放寬）

- 同時只有一單；不加倉、不攤平；止損不往虧損方向移。
- 每筆打到止損預計最多虧約 4U（含手續費與滑點，上限 4.4U）。
- 本金低於 190U 停一週（journal 自動上鎖，risk 與 brief 都會擋）。
- 五項檢查至少 4 個 ✓（？不計分）。盈虧比至少 1.5R，強平距離至少是止損的 2 倍。
- 連虧 2 筆冷靜 24 小時；單日虧滿 8U 停到隔天；單週虧滿 10U 停到下週一（台灣時間）。
- 週末、清晨 5～7 點或成交額偏低時，現價離觸發價超過 0.25 ATR 就不追價。
- 逆大盤（trader-regime）、資金費擁擠、BTC 波動劇烈：只警告，不擋單。

## 資料來源與限制

只用 Binance USDT 永續的公開行情（`fapi.binance.com`），免 API key。每個數字都標時間（台灣）與端點；
查不到、過期或互相矛盾就標「資料不足」，該項不計分。

- **爆倉與 ETF 流向**：Binance 公開 REST 沒有，固定標「資料不足」。
- **維持保證金率**：要簽名接口才拿得到，強平價用設定檔的保守值估算，單據上標「估算」。
- **OI 歷史**：Binance 只保留約 30 天，費率／OI 背離只能重播這段。

## 測試

```bash
python3 -m unittest discover -s tests -v
```

133 項測試（5 項需連網，預設跳過）在 Python 3.8 與 3.13 都通過。

**固定資料是合成的**：寫這套程式的雲端主機被 Binance 擋（受限地區），所以 `tests/fixtures/binance/`
是 `tests/make_fixtures.py` 依 Binance 回傳格式產生的，價格與交易規則都是編的，只驗證程式邏輯。

## 請在你的電腦上實測

1. 連網測試：`LIVE=1 python3 -m unittest discover -s tests -p test_live.py -v`
   （Windows：`set LIVE=1` 再跑）。檢查 exchangeInfo、K 線只取已收盤、衍生品端點欄位。
2. 跑一次真的掃描並存原始回應：`python3 trader-scanner/scan.py scan --record trader/live-fixtures`
3. 用存下的資料重跑，結果要一樣：`python3 trader-scanner/scan.py scan --offline trader/live-fixtures --now "存檔時間"`
4. 跑一次大盤狀態：`python3 trader-regime/regime.py`，確認前 20 名都有算到（沒有「資料不足」）。
5. 對照 Binance App：tickSize、stepSize、資金費率、標記價格是否和工具顯示一致。

## 檔案

```
trader-*/            12 個 skill，各含 SKILL.md、一支腳本、trader_lib.py（共用核心的副本）
common/trader_lib.py 共用核心原始檔：資料抓取、離線資料、指標、三種型態規則
tools/sync_lib.py    把 trader_lib.py 複製到每個 skill
tools/build_skills.py 打包 dist/*.skill 與 dist/day-trader-skill.zip
tests/               單元測試、固定資料、make_fixtures.py、test_live.py
```

## 注意

**不是投資建議。** 這是讀公開行情並做算術的軟體，所有輸出都是條件式分析，不保證獲利。
合約有槓桿，可能虧掉全部保證金；多數短線交易者是虧錢的。止損單在急跌或跳空時可能以更差的價格成交，
單據上的最大虧損是以止損價計算。時光機是模擬不是預測。

## 參考來源

v1.1 新增的三項功能改寫自其他 MIT 授權專案的概念（程式全部重寫成純標準庫、只用 Binance 資料）：

- 大盤狀態：[tradermonty/claude-trading-skills](https://github.com/tradermonty/claude-trading-skills) 的 crypto-regime-analyzer
- 連虧冷靜與日／週熔斷：同專案的 drawdown-circuit-breaker、pre-trade-discipline-gate
- 樣本外驗證與按大盤分組：[agiprolabs/claude-trading-skills](https://github.com/agiprolabs/claude-trading-skills) 的 walk-forward-validation、regime-detection

MIT 授權，原作者 Jake Schincariol；合約版改寫見本 repo 的提交紀錄。
