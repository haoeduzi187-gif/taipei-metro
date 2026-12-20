# 匯入專案測試紀錄

測試項目（離線測試）：

- `python scripts/test_od_pipeline.py`：通過。驗證 OD CSV 欄位解析、站名對應、OD 旅次時間位移、歷史統計直方圖保存及 walk-forward 回測邏輯。
- `node scripts/test_recommendation.js`：通過。驗證七項評分、出發／抵達／返程人流查詢、時間推算、OD 缺失時的權重回退及 108 站路網。
- `python scripts/test_update.py`：通過。驗證原有每月統計更新程式。
- `python scripts/build_preview.py`：通過，已重建 `preview.html`。

重要限制：此執行環境無法解析外部網域 DNS，因此無法在此環境下載北捷官方月 CSV。專案未包含假造 OD 數據；`data/od-status.json` 仍會明確標示尚未匯入。請在可正常連線的 Windows／macOS 電腦執行一鍵匯入器，完成官方 CSV 回補後才會產生實際人流 profile 及回測數值。
