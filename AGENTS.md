# 工作區開發規範

本文件適用於整個工作區。新增或修改網站功能時，遵循以下架構與介面約定。

## 後端架構

- 使用 Python、Flask 與 Jinja2。以 `create_app()` 建立應用程式，依功能使用 Flask Blueprint 註冊頁面與 API 路由。
- Model（`models/`）定義資料結構、關聯與領域規則。Repository（`repositories/`）封裝查詢、寫入與持久化細節。
- Service（`services/`）執行用例、業務驗證與權限規則，協調 Repository。涉及多筆寫入的用例由 Service 統一管理交易，失敗時回滾。
- Controller（`controllers/`）處理 HTTP 輸入、呼叫 Service，並回傳頁面或 JSON。依賴方向為 Controller → Service → Repository → Model。Service 與 Repository 保持獨立於 HTTP 請求及回應。
- View（`templates/`、`static/`）負責畫面與互動。Jinja2 處理版型與初始頁面，Vue 管理頁面內的互動狀態。

## Web API

- API 統一使用 `/api/v1/`，以小寫複數名詞命名資源，例如 `/api/v1/items` 與 `/api/v1/items/{id}`。以 GET 讀取、POST 建立、PATCH 部分更新、DELETE 刪除；提供完整替換時用 PUT。
- 有回應內容時使用 JSON。成功回應以 `data` 承載資料，分頁資訊放在 `meta`。清單分頁使用 `page` 與 `per_page`，並限制單頁筆數。日期時間使用帶時區的 ISO 8601 格式。
- 成功使用 200、建立使用 201 並提供資源的 `Location`、無回應內容使用 204。請求格式錯誤使用 400、未登入使用 401、權限不足使用 403、資源不存在使用 404、狀態衝突使用 409、欄位驗證失敗使用 422、未預期錯誤使用 500。
- 錯誤格式統一為 `{"error":{"code":"validation_error","message":"欄位驗證失敗","details":{"name":"必填"}}}`，其中 `details` 可省略。客戶端以穩定的 `code` 判斷錯誤類型。內部例外資訊記錄於伺服器端。
- 伺服器驗證輸入、登入狀態與資源權限。使用 Cookie 工作階段時，寫入請求須有 CSRF 防護。

## 前端 View

- 採本地部署。Bootstrap、Axios、Vue、字型、圖示與圖片均隨應用程式提供，由 Flask 的靜態資源路徑載入，避免 CDN 與外部服務依賴。基本使用情境是在無網際網路時連到本機或內網的 Flask 服務。
- RWD 使用 Bootstrap 5.3，以行動裝置優先配置格線、導覽、表單與間距。檢查手機、平板及桌面寬度，確保鍵盤可操作、焦點可見且文字易讀。
- AJAX 使用本地 Axios，集中設定 API 根路徑、逾時與共用錯誤處理。互動頁面需呈現載入、空資料及失敗狀態。
- MVVM 使用 Vue 3.0，以原生 JavaScript 撰寫。透過 `Vue.createApp()` 掛載於既有 HTML，以頁面級應用管理資料、衍生狀態和事件。使用全域完整建置版本支援瀏覽器內的 HTML 樣板，避免使用 Vue 元件、單檔元件、TypeScript 或建置工具。Jinja2 與 Vue 共用頁面時，使用 `v-text`、`v-bind` 或自訂 Vue 插值分隔符避免衝突。
- 採動漫風格，以一致的配色、線條及插畫建立視覺辨識。使用原創或具授權的素材，並兼顧對比、可讀性及減少動態效果的偏好。
