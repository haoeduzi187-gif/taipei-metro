# METRO PULSE TAIPEI — Supabase 雲端 OD 設定

本版改為雲端資料架構：**網站訪客不下載官方 OD CSV、不安裝 Python，也不需要在自己的電腦建立歷史資料庫。**

官方資料仍然只有臺北捷運／臺北市資料大平台發布的每月 OD CSV。GitHub Actions 在雲端下載及彙整，將精簡的站點／月份／星期／小時統計寫入 Supabase Postgres。瀏覽器只透過唯讀 RPC 取得目前行程日期需要的統計切片，不會取得原始 CSV，也不會下載完整十年資料。

## 架構

1. 官方資料集：<https://data.taipei/dataset/detail?id=63f31c7e-7fc3-418b-bd82-b95158755b4d>
2. GitHub Actions：每月檢查官方索引，下載新增月份並執行 Python 彙整。
3. Supabase Postgres：保存聚合後的 `od_station_hour_profiles` 及 `od_import_status`。
4. Supabase 私有 Storage：保存可續跑的 histogram 與 manifest 狀態，只供 GitHub Actions 使用。
5. 前端：以公開 publishable key 呼叫 `get_od_profiles_for_dates`，只取得指定日期相關的月份、星期及 24 小時統計。

## A. 建立 Supabase 專案

1. 前往 <https://supabase.com/> 建立專案。
2. 選擇離台灣較近且帳號可用的亞洲區域。
3. 等待專案完成建立。
4. 開啟專案的 **SQL Editor**。
5. 將本專案 `supabase/schema.sql` 全文貼入 SQL Editor，執行一次。
6. 確認建立以下資源：
   - `public.od_station_hour_profiles`
   - `public.od_import_status`
   - `public.get_od_profiles_for_dates(date[])`
   - 私有 Storage bucket `metro-od-admin-state`

## B. 設定前端公開連線資訊

1. 在 Supabase 專案設定的 API 頁面取得 **Project URL** 與 **Publishable key**（`sb_publishable_...`）。
2. 開啟 `js/supabase-config.js`。
3. 將佔位字串替換成你的 Project URL 及 publishable key：

```js
window.METRO_SUPABASE_CONFIG = {
  url: 'https://你的專案代碼.supabase.co',
  publishableKey: '你的 sb_publishable_... key'
};
```

這個 `sb_publishable_...` key 是前端公開金鑰，資料安全由 RLS 及 RPC 權限控制。新版 Supabase API keys 不是 JWT，因此前端只放在 `apikey` header，不放進 `Authorization: Bearer`。**絕對不要將 `sb_secret_...` key 放進這個檔案、HTML、JavaScript 或 GitHub Pages。**

## C. 設定 GitHub Actions Secrets

將整個專案上傳到 GitHub repository，保留 `.github/workflows/` 目錄。

在 GitHub repository：**Settings → Secrets and variables → Actions → New repository secret**，新增：

| Secret 名稱 | 值 | 用途 |
|---|---|---|
| `SUPABASE_URL` | Supabase Project URL | 雲端專案網址 |
| `SUPABASE_SECRET_KEY` | Supabase `sb_secret_...` key | 只供 GitHub Actions 後端匯入資料 |

`SUPABASE_SECRET_KEY` 具有高權限，只能存 GitHub Actions Secrets，不可傳給網站訪客或貼在聊天訊息中。若你的專案仍只有舊版 JWT `service_role` key，也可將它存成 `SUPABASE_SERVICE_ROLE_KEY`；程式會相容舊版格式。

## D. 首次建立完整官方歷史資料

1. 開啟 GitHub repository 的 **Actions**。
2. 選擇 **Sync official Taipei Metro OD to Supabase**。
3. 點選 **Run workflow**。
4. `operation` 選 `bootstrap`。
5. 執行後，GitHub Actions runner 會在雲端取得官方 CSV、逐月清洗彙整，並將 profile 寫入 Supabase。
6. 初次回補可能需要較長時間。程式每處理 5 個月份就會把續跑狀態保存到 Supabase 私有 Storage；若 GitHub Actions 時間到期或中斷，再次執行 `bootstrap` 即可從雲端 checkpoint 接續。
7. 完成後，`od_import_status` 的 `available` 會變成 `true`，並記錄資料涵蓋月份、有效 OD 列數、路徑匹配率及更新時間。

**這個步驟只在 GitHub 雲端執行，不會下載 119 個月的 CSV 到你的 Windows 電腦。**

## E. 網站查詢方式

前端會呼叫：

```text
POST {SUPABASE_URL}/rest/v1/rpc/get_od_profiles_for_dates
```

只傳入行程日期及其前後一天。RPC 回傳該日期所需的：

- 當月、前月、後月及全年基準
- 相同星期
- 24 個小時
- 所有已匹配車站的 entry / arrival 統計

瀏覽器不會讀取原始 CSV，也不能直接讀取完整 profile table。資料以記憶體快取，日期未改變時不會重複查詢。

## F. 每月自動更新

`Sync official Taipei Metro OD to Supabase` workflow 每月 20 日（台灣時間約上午 10:40）自動執行 `update`：

1. 從 Supabase 私有 Storage 還原歷史 histogram / manifest。
2. 讀取最新官方 CSV 索引。
3. 只下載尚未處理的新月份。
4. 更新歷史統計及回測。
5. 將彙整 profile upsert 至 Supabase。
6. 更新雲端資料狀態及 checkpoint。

原本 `Monthly Metro dashboard statistics` workflow 繼續負責月統計 Dashboard 與 GitHub Pages 部署，OD 歷史資料不再 commit 到網站 repository。

## G. 安全注意

- 前端只使用 publishable key。
- `sb_secret_...` key 僅存在 GitHub Actions Secrets。
- `od_station_hour_profiles` 不允許 publishable / anon 角色直接 SELECT；網站只能呼叫有日期數量限制的 RPC。
- `metro-od-admin-state` 是私有 bucket，網站訪客無法讀取。
- 原始 OD CSV 僅在 GitHub Actions runner 暫存及處理，不會上傳到公開網站。
- 出發／返程進站資料來自官方 OD；抵達人流仍是利用 OD 起訖旅次及估算乘車時間推算，並非官方實測出站時間。

## H. 本機預覽

前端需要透過 HTTPS 網站或本機伺服器開啟，不要直接雙擊 HTML。可以在專案根目錄執行：

```bash
python -m http.server 8000
```

再開啟 <http://localhost:8000>。若尚未填入 Supabase URL 與 publishable key，網站仍可展示旅遊介面及捷運地圖，但會提示雲端歷史人流尚未設定。
