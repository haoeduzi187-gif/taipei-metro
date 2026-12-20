# METRO PULSE TAIPEI 2.0 — Cloud Historical OD Travel Intelligence

以五題旅遊問卷、官方歷史捷運 OD 人流分析、推薦目的地、出發／抵達／返程時間規劃、不同時間比較及互動捷運路網，協助使用者規劃旅程。保留原本的捷運數據 Dashboard。

## 本版核心：訪客零原始檔下載

- 使用者不需要下載官方 OD CSV。
- 使用者不需要安裝 Python。
- 使用者不需要在自己的電腦建立十年歷史資料庫。
- 官方原始 CSV 由 GitHub Actions 在雲端取得及彙整。
- 彙整後的歷史 profile 儲存在 Supabase Postgres。
- 網站只查詢指定日期所需的雲端統計切片，不會下載全部原始 OD。
- 原始資料來源維持臺北捷運／臺北市資料大平台，不使用第三方或自行編造的人流資料。

## 開始設定

請先閱讀 **[SUPABASE_SETUP.md](SUPABASE_SETUP.md)**。必須建立 Supabase 專案、執行 `supabase/schema.sql`、設定前端 publishable key，並在 GitHub Actions Secrets 設定 secret key 後，才能啟用真正的雲端歷史人流推薦。

### 必要設定

1. Supabase SQL Editor 執行 `supabase/schema.sql`。
2. 將 Supabase Project URL 與 publishable key 填入 `js/supabase-config.js`。
3. GitHub repository secrets 設定 `SUPABASE_URL` 及 `SUPABASE_SECRET_KEY`。
4. GitHub Actions → **Sync official Taipei Metro OD to Supabase** → Run workflow → 選 `bootstrap`，在雲端首次回補官方歷史資料。
5. 首次完成後，網站即可查詢雲端 OD 統計；每月由 GitHub Actions 自動增量更新。

**請勿把 secret key 放進前端或公開 repository。**

## 本機預覽

```bash
python -m http.server 8000
```

開啟 <http://localhost:8000>。未設定 Supabase 時，旅遊問卷及捷運地圖仍可預覽，但歷史人流功能會提示尚未連線。

## 推薦演算法

| 項目 | 權重 |
|---|---:|
| 活動偏好符合度 | 30% |
| 預算適配度 | 15% |
| 交通便利性 | 15% |
| 時間及團體適配度 | 10% |
| 出發站進站人流 | 8% |
| 目的地抵達人流 | 14% |
| 目的地返程進站人流 | 8% |

歷史時段使用相同月份／星期／小時及前後月份、全年基準，統計中位數及 P25/P75。資料不足時排除缺失項目並重新正規化權重。

### 三階段時間分析

1. 出發：官方 OD 出發站進站人次。
2. 抵達：以 OD 起訖旅次及估算路線時間位移推估目的地抵達人流；非官方實測下車時間。
3. 返程：官方 OD 目的地進站人次。

前端支援指定出發及指定抵達兩種模式，並可比較 08:00、10:00、12:00、14:00、16:00、18:00 六個時間。

## 專案目錄

- `index.html`：旅遊問卷、時間設定、推薦地圖與結果。
- `analytics.html`：原有捷運數據 Dashboard。
- `js/engine.js`：七項推薦評分、路徑估算、歷史 profile 查詢。
- `js/explore.js`：互動介面、雲端查詢、不同時間比較及地圖呈現。
- `js/supabase-config.js`：前端公開 Supabase URL / publishable key 設定。
- `js/cloud-data.js`：只讀雲端資料查詢及日期切片快取。
- `supabase/schema.sql`：Postgres 資料表、RLS、RPC 及私有狀態 bucket。
- `scripts/update_od.py`：官方 OD 全歷史回補、增量更新、彙整及回測。
- `scripts/supabase_cloud.py`：雲端 checkpoint、profile upsert 及狀態發布。
- `.github/workflows/sync-official-od-cloud.yml`：官方 OD 雲端首次回補及每月更新。
- `.github/workflows/update-metro.yml`：原有月統計 Dashboard 更新與 GitHub Pages 部署。

## 資料限制

- 官方 OD 的時段代表進站小時，不是實際出站小時。
- 抵達人流是以估算路線時間位移 OD 旅次所得，屬模型推估。
- 路線時間目前使用專案路網估算：每站間 3 分鐘、轉乘 6 分鐘、另加 5 分鐘緩衝；不是官方列車時刻或即時導航。
- 進出站人次不等於月台密度、車廂擁擠度或景點實際人潮。
- 歷史模式不能預知未來演唱會、展覽、天候、施工或突發事件。
- 推薦分數是規則式適配指標，不是機率；初版權重仍應透過回測及使用者測試調整。
