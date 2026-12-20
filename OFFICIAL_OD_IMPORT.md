# 官方 OD 資料匯入（不串接即時 API）

本專案的人流資料唯一來源為臺北捷運公司發布、臺北市資料大平臺提供的官方 CSV：

- 資料集：<https://data.taipei/dataset/detail?id=63f31c7e-7fc3-418b-bd82-b95158755b4d>
- 官方索引 CSV：<https://data.taipei/api/frontstage/tpeod/dataset/resource.download?rid=eb481f58-1238-4cff-8caa-fa7bb20cb4f4>
- 月份原始 CSV：由官方索引每一列的 URL 指向 `tcgmetro.blob.core.windows.net/stationod/`。

## 一鍵匯入

- Windows：雙擊 `IMPORT_OFFICIAL_OD_WINDOWS.bat`
- macOS：雙擊 `IMPORT_OFFICIAL_OD_MAC.command`

首次執行會建立 Python 虛擬環境、安裝套件、執行資料處理測試，然後下載官方索引列出的所有未處理月份並建立歷史 OD profile。匯入完成後會重建 `preview.html`。

## 命令列選項

```bash
python scripts/import_official_od.py --check-only  # 只查看官方索引有幾個月份
python scripts/import_official_od.py               # 首次全量匯入；之後只補新月份
python scripts/import_official_od.py --keep-raw    # 保留原始官方月 CSV 在 .cache/od/
python scripts/import_official_od.py --rebuild      # 清除彙整狀態並重建全部月份
python scripts/import_official_od.py --max-months 1 # 只匯入一個月份作測試
```

## 匯入完成後會產生

- `.od-state/od-histograms.json.gz`：可增量更新的統計狀態。
- `.od-state/od-manifest.json`：官方月份、處理紀錄及資料品質。
- `data/od-profiles.json.gz`：前端推薦引擎讀取的歷史 profile。
- `data/od-status.json`：資料涵蓋期間、路徑匹配率及更新狀態。
- `data/od-backtest.json`：進站人流的 walk-forward 回測指標。
- `preview.html`：內嵌最新資料的單檔預覽。

預設不長期保留每個原始 CSV，以免佔用大量磁碟；使用 `--keep-raw` 可保留原始檔案。程式每處理完一個月就會保存進度，若網路中斷，重新執行即可續跑。

## 重要資料限制

官方 OD 的時段代表進站小時，不是抵達小時。出發與返程進站統計可直接由官方資料加總；目的地抵達人流則由 OD 旅次及專案估算乘車時間推算，必須標示為模型估計，不可當作實測出站時間或即時擁擠度。
