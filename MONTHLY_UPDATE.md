# METRO PULSE TAIPEI — Monthly Auto Update

保留原版五張圖、配色、HTML/CSS/ECharts；只改資料更新與動態月份。

唯一自動資料來源：https://www.metro.taipei/cp.aspx?n=FF31501BEBDD0136
- 各站進出量統計：官方每月 ODS（Excel 可開啟）或 XLSX。
- 全系統旅運量統計：官方每月 HTML 表格，核對每日數字加總與當月總計。
- 此頁沒有營收，所以既有 2026-01～08 營收是歷史資料；之後月份為 null，不捏造數字。原本其他參考連結只是舊資料來源，不參與更新。
- 初始附帶 2026-09～11 已從官方 HTML 查到的全系統總運量；各站舊資料目前到 2026-08。因製作環境無法取得官方 ODS 二進位內容，解析器只在模擬欄位檔案通過測試，尚未驗證官方實際工作表欄位。若欄位不符，程式會拒絕覆蓋資料並回報錯誤。請第一次在可連上北捷的電腦執行驗證。

## 本機開啟（Mac / VS Code）
解壓縮後，VS Code 開啟 `Taipei Metro` 整個資料夾。右鍵 index.html → Open with Live Server；或終端機執行 `python3 -m http.server 8000` 並開啟 http://localhost:8000。ECharts / jQuery 仍從 CDN 載入，需網路。

## 首次手動更新（無 API、無金鑰）
在專案根目錄終端機輸入：

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python scripts/test_update.py
python scripts/update_data.py
```

第一次會補齊 2026-01 起官方已發布月份，已具官方來源網址的月份預設不重抓。若有修訂資料，執行 `python scripts/update_data.py --refresh`。可用 `--from-month 2026-09` 限制起始月份。新資料只在官方發布後加入，不建立未發布月份或假資料。錯誤記錄在 `data/update-status.json`，程式回傳非零；已成功驗證的其他月份仍會保留。頁面重新整理後顯示最新資料。

如果直接下載了官方 ODS（例如 202611_cht.ods），可以離線匯入：

```sh
python scripts/update_data.py --station-file ~/Downloads/202611_cht.ods --month 2026-11
```

只匯入指定官方檔案，不需要 API。若報 `Station spreadsheet layout not recognized`，代表尚須依實際欄位調整 `parse_stations`，不要自行硬塞數字。

## 真正每月自動更新並發布（GitHub Actions）
1. 建立 GitHub repository，把解壓後專案根目錄的所有內容上傳（含隱藏 `.github/workflows/update-metro.yml`）。不要把 `.venv` 上傳。
2. Repository Settings → Actions → General，確認 workflow 可執行且允許寫入 repository（組織權限或分支保護須允許 bot commit）。
3. Settings → Pages → Build and deployment → Source 選 GitHub Actions；若有環境保護，允許預設分支部署。
4. Actions → Monthly Metro statistics → Run workflow，先手動執行一次。查看 logs 及 `data/update-status.json`，確認 ODS 解析成功後才認定各站資料自動更新完成。
5. 後續排程為每月 20 日台灣時間 09:23（UTC 01:23），GitHub 排程可能有延遲。若官方尚未發布，保留原值，下次再檢查；亦可手動觸發。工作流程會提交成功驗證的 JSON 並直接部署 Pages，不依賴 bot push 觸發其他 workflow。

GitHub Pages URL 在 Settings → Pages 顯示。若 repository 政策、Pages 權限或官方網站封鎖請求造成失敗，請查看 Actions log。未部署之前，ZIP 本身不會在關機或關閉 VS Code 時自行更新。

## 檔案
- `scripts/update_data.py`：抓取指定官方索引、試算表/HTML 解析、驗證、存檔
- `scripts/test_update.py`：四項離線測試（模擬資料，不寫入網站）
- `.github/workflows/update-metro.yml`：每月排程及 Pages 部署
- `data/monthly.json`：YYYY-MM 運量、歷史營收、官方來源
- `data/stations.json`：YYYY-MM、站名、日均進出人次、可用的月總量
- `data/update-status.json`：資料涵蓋月份、最後檢查、錯誤

注意：網站是月統計更新，不能推斷即時人潮。各站進出與全系統搭乘人次是不同統計口徑，不直接相加。未重新驗證的原始專案數值與新來源數值需分辨。

---

## 新增：官方每日分時 OD 雲端資料

本專案已改為 Supabase 雲端架構。網站訪客不下載原始 OD CSV，也不需在本機執行 Python。官方 CSV 由 GitHub Actions 雲端下載、彙整並更新 Supabase；瀏覽器只查詢行程日期需要的歷史統計。

請依照 [`SUPABASE_SETUP.md`](SUPABASE_SETUP.md) 完成 Supabase 專案、SQL schema、前端 anon key、GitHub Actions secrets 及首次 `bootstrap`。之後 OD 資料每月由 `sync-official-od-cloud.yml` 自動更新。

抵達人流仍是依 OD 起訖旅次及估算乘車時間推算，不是官方實測抵達時間；出發與返程進站量才是官方 OD 進站統計。
