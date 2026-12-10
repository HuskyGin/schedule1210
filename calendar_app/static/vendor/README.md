# 本地前端套件

- Bootstrap 5.3.8：CSS、含 Popper 的 bundle，MIT。
- Vue 3.0.11：global production 完整建置，包含瀏覽器樣板編譯器，MIT。
- Axios 1.13.2：瀏覽器 UMD，MIT。

各套件完整授權保存於同目錄 `*.LICENSE`，來源 URL、檔案大小與實際檔案 SHA-256 見 `manifest.json`。下載時只移除 sourcemap 指示以避免開發工具額外請求；未修改套件執行邏輯。程式執行時不使用 CDN。

`tools/fetch_vendor.py` 僅供準備與重建上述鎖定檔案，部署時不需執行。Vue 版本依工作區指定 3.0 系列；不使用 SFC、元件或建置工具。全域完整建置於瀏覽器編譯樣板，本專案不宣稱具禁止 eval 的 CSP。
