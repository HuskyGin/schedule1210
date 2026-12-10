# 個人行事曆

依 [計畫書](docs/計畫書.md) 建置的本機／內網行事曆。Flask + Jinja2 + SQLite + SQLAlchemy + Alembic；頁面使用本地 Bootstrap 5.3、Vue 3.0 完整全域建置及 Axios，無前端建置流程。介面為繁體中文，固定台北時區，週一為每週起點。

## 安裝與啟動（Windows PowerShell）

已驗證 Python 3.13.14；建議使用 Python 3.13。以下指令均在專案根目錄執行，不需要啟用 PowerShell 虛擬環境腳本：

```powershell
cd C:\workspace1210
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m flask --app app init-db
.\.venv\Scripts\python.exe -m waitress --listen=127.0.0.1:5000 app:app
```

開啟 <http://127.0.0.1:5000>。先建立帳號，再登入；不提供預設帳密。以 Ctrl+C 停止服務。開發時可改用 `.\.venv\Scripts\python.exe -m flask --app app run`。

本工作區已建立 `.venv` 並初始化空資料庫，可以直接執行最後一行啟動指令。測試帳號及測試事件均在隔離暫存資料庫建立，未加入正式資料庫。

初次安裝 Python 套件需要連線；執行網站不需要外網。部署到無外網電腦前，可在相同 Windows／Python 架構的連網電腦準備 wheelhouse：

```powershell
.\.venv\Scripts\python.exe -m pip download -r requirements.txt --dest wheelhouse
# 在離線電腦使用已複製的專案、Python 與 wheelhouse：
.\.venv\Scripts\python.exe -m pip install --no-index --find-links wheelhouse -r requirements.txt
```

## 功能與操作

- 首頁有原創日曆精靈插畫、可暫停動畫及註冊／登入入口。
- 桌面預設週檢視，手機首次開啟預設議程；月、週、日、議程可切換，提供今天、前後期間、迷你月曆及日期選擇。
- 新增按鈕、日期格、半小時時間格皆可建立事件；點選事件即可查看及修改，刪除需確認。所有核心操作支援鍵盤。
- 支援全天、跨日、跨月、重疊並排、五種色彩、地點及純文字備註。時間固定顯示 Asia/Taipei，不依瀏覽器所在時區推測。
- 全天編輯器的結束日**包含當日**；API 與資料庫的結束日**不包含端點**。
- 搜尋只查目前顯示期間的標題與地點。月格及全天列先顯示三筆，更多按鈕開啟當日議程；底層會取得所有分頁，不截斷資料。
- URL `view=month|week|day|agenda` 與 `date=YYYY-MM-DD` 保存檢視。議程的可選 `span=month|week|day` 保存來源期間。
- 多分頁同時修改以 ETag／If-Match 保護；衝突時保留輸入並提供重新讀取。網路失敗不自動重送寫入；逾時時請先重新整理確認結果。

## 設定與內網部署

設定由作業系統環境變數讀取；`.env.example` 只列示設定，不會自動載入。

| 名稱 | 預設／用途 |
| --- | --- |
| `SECRET_KEY` | 未設定時，首次執行產生並持久保存於 `instance/secret.key`；不會每次啟動重設 |
| `CALENDAR_DATABASE` | 預設 `instance/calendar.sqlite3`；資料庫必須存放於伺服器本機磁碟 |
| `TRUSTED_HOSTS` | 逗號分隔；預設 `localhost,127.0.0.1,[::1]`；內網部署時加入實際主機名稱或 IP |
| `COOKIE_SECURE` | 本機 HTTP 預設 `0`；HTTPS 部署設定 `1` |

內網範例（將 IP 換成伺服器實際位址）：

```powershell
$env:TRUSTED_HOSTS = 'localhost,127.0.0.1,192.168.1.10'
.\.venv\Scripts\python.exe -m waitress --listen=0.0.0.0:5000 app:app
```

登入採 Cookie 工作階段，最長八小時，不逐請求延長；密碼使用 Werkzeug scrypt，寫入包含匿名登入／註冊均使用 Flask-WTF CSRF。個資及 token 回應為 `no-store`。不信任任意代理轉送標頭，未啟用跨來源憑證存取；反向代理由部署者固定設定 HTTPS 與允許的 Host。

單程序 Waitress 為本版部署模式。登入限流為相同 Email＋IP 於 15 分鐘內五次失敗，註冊為每 IP 每小時十次嘗試；使用有界記憶體記錄，重啟清空。多程序部署前須改用共享限流儲存。

`instance/` 與 `backups/` 包含私人資料，均位於靜態目錄之外並排除版本控制。部署時以專用作業系統帳號執行，透過 Windows 檔案內容 → 安全性，將這兩個目錄限制為該服務帳號及必要管理者可讀寫。SQLite 主檔與備份不具預設加密。

## 遷移、備份與還原

`init-db` 透過 Alembic 升級到最新版；既有非空資料檔會先建立一致備份。不在每次啟動或 HTTP 請求時建表。目前只有初始遷移 `0001`。

```powershell
.\.venv\Scripts\python.exe -m flask --app app init-db
.\.venv\Scripts\python.exe -m flask --app app backup-db backups/calendar-2026-12-10.sqlite3
```

備份使用 SQLite backup API，可在服務執行時建立；目的檔已存在時拒絕覆寫。不要在服務寫入期間只複製主檔，WAL 可能仍含未 checkpoint 的資料。

還原前先停止**所有**服務程序，再執行：

```powershell
.\.venv\Scripts\python.exe -m flask --app app restore-db backups/calendar-2026-12-10.sqlite3 --service-stopped
```

還原指令先驗證備份的完整性、外鍵及 Alembic 版本，將現有資料另存 `instance/calendar.pre-restore-*.sqlite3`，再使用 backup API 還原並再次檢查。`--service-stopped` 是操作者的停服確認，指令不會代為停止其他程序。備份失效時不會覆寫現有資料。保留 `secret.key` 可使原有簽章設定一致；只還原資料庫仍可重新登入。

後續新增遷移先修改模型，再以 Alembic 產生及審查遷移，透過 CLI 升級。`python -m alembic check` 可核對預設資料庫與模型差異；自訂資料庫設定由 `init-db` 傳入 Alembic。

## 驗證

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m playwright install chromium
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe tools/browser_check.py
.\.venv\Scripts\python.exe tools/benchmark.py
```

API 測試、瀏覽器驗收與效能測試皆使用隔離暫存 SQLite 檔案。瀏覽器腳本自行啟動並關閉測試服務，封鎖外網連線，產生 `docs/evidence/` 紀錄與截圖。測試工具的安裝是開發準備步驟，不屬網站執行依賴。

實測結果與範圍見 [驗收紀錄](docs/驗收紀錄.md)。前端來源、精確版本、授權及 SHA-256 見 [vendor 紀錄](calendar_app/static/vendor/README.md)；原創素材見 [素材說明](calendar_app/static/images/README.md)。

## 專案結構

```text
app.py                      # WSGI 入口
calendar_app/__init__.py     # create_app、設定、錯誤處理及管理 CLI
calendar_app/controllers/   # 頁面與 API Blueprint、HTTP／session／CSRF
calendar_app/services/      # 業務驗證、用例、交易
calendar_app/repositories/  # 參數化查詢與條件寫入，不 commit
calendar_app/models/        # SQLAlchemy 與領域資料約束
calendar_app/templates/     # Jinja2 與頁面級 Vue 模板
calendar_app/static/        # 本地 CSS／JS／SVG／第三方套件與授權
migrations/                # Alembic 版本化 schema
tests/                     # pytest API、持久化與交易測試
tools/                     # 素材準備、瀏覽器驗收及效能工具
docs/                      # 設計、驗收紀錄及證據
```

首版不含拖曳、重複事件、通知、分享及 Outlook／Google 同步；對應計畫書 P1。尚未宣稱跨瀏覽器／螢幕閱讀器完整相容或 WCAG 認證。顯示支援日期範圍及效能量測限制詳見驗收紀錄。
