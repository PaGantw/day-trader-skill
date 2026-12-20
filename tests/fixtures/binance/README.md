# 固定測試資料（合成，非真實行情）

由 tests/make_fixtures.py 依 Binance 回傳格式產生，現在時間定在 2026-12-18 21:05（台灣）。
價格、交易規則（tickSize、stepSize）都是編的，只用來驗證程式邏輯。
要用真實資料，請在自己電腦上用 --record 目錄 存下 Binance 回應，再用 --offline 目錄 重跑。
