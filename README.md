# 🎵 YouTube 轉 MP3 小幫手

![Platform](https://img.shields.io/badge/Platform-Windows%2010%20%2F%2011-0078D6?logo=windows)
![Python](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white)
![UI](https://img.shields.io/badge/UI-PyWebView%20%2B%20HTML%2FCSS%2FJS-EF4444)
![Version](https://img.shields.io/badge/Version-v1.3-22C55E)

專為**完全不懂程式的使用者**設計的 Windows 單曲 YouTube 轉 MP3 桌面工具。  
打開就像無廣告、無彈窗的線上轉檔網頁，可自由搬移到電腦任何位置執行，並具備背景自動更新與失敗自我修復機制，確保長期穩定可用。

---

## ✨ 功能特色

- **🌐 類網頁直覺介面**：使用 Windows 內建 Edge WebView2 呈現乾淨卡片介面，支援**淺色／深色模式**切換並自動記憶偏好。
- **📋 一鍵貼上與即時預覽**：點擊「一鍵貼上」即可從剪貼簿填入網址並自動載入**影片封面、標題、頻道與片長**，還可於轉檔前自訂輸出檔名。
- **🎯 純粹單曲模式**：自動過濾 `&list=` 等播放清單／合輯參數，避免誤下載整份歌單；支援 `youtube.com`、`youtu.be`、`shorts`、`music.youtube.com` 等常見網址格式。
- **🎧 中文分級音質與自訂路徑**：
  - 音質選項：`高音質 320 kbps`（預設推薦）／`中音質 192 kbps`／`低音質 128 kbps`
  - 儲存位置：預設存於 Windows「下載（Downloads）」資料夾，可自選其他資料夾並記住設定
- **🖼️ 自動封裝歌曲資訊**：轉檔完成後自動寫入 ID3 曲目資訊與影片封面圖片，並提供「打開資料夾找到檔案」按鈕（直接在檔案總管反白選取該 MP3）。
- **🔄 長期可用與自動修復**：
  - 底層整合 `yt-dlp`、`FFmpeg` 與 `Deno`（解決 YouTube JS 驗證挑戰）。
  - 啟動時在背景靜默檢查核心更新（每 12 小時最多檢查一次）；若因 YouTube 改版導致擷取失敗，會自動強制更新引擎後重試。
- **📁 綠色免安裝、放哪都能用**：設定檔與可更新的 `yt-dlp.exe` 獨立存放於 `%LOCALAPPDATA%\YouTubeMP3Converter\`，即使軟體資料夾放在唯讀位置、隨身碟或含中文／空格路徑下也能正常運作與自動更新。

---

## 💻 使用者系統需求（免安裝版）

- **作業系統**：Windows 10 / Windows 11（64 位元）
- **必要系統元件**：Microsoft Edge WebView2 Runtime（Windows 11 已原生內建；已更新之 Windows 10 亦多數內建，缺少時會彈出友善中文引導提示）
- **無須安裝**：使用者電腦**不需要**安裝 Python、FFmpeg 或任何命令列工具

---

## 🚀 快速開始（給一般使用者）

1. **下載免安裝打包版**：👉 [點此從 Google Drive 下載](https://drive.google.com/file/d/1czNQuztSm0XHvuGMfienFgOnGQaR2_7G/view?usp=drive_link)
2. 將下載的壓縮檔**解壓縮**成資料夾（需完整保留其中的 `YouTube轉MP3小幫手.exe` 與 `_internal/` 資料夾）。
3. 將資料夾放到電腦任意位置（例如桌面、文件、隨身碟），雙擊開啟 **`YouTube轉MP3小幫手.exe`**。
   > 若初次在其他電腦開啟時出現 Windows SmartScreen「Windows 已保護您的電腦」提示，點選「**其他資訊 ➜ 仍要執行**」即可。
4. 複製 YouTube 影片網址後，點選「**📋 一鍵貼上**」，確認封面與存檔名稱。
5. 確認音質與儲存資料夾後，點擊「**🎵 開始轉成 MP3**」。
6. 進度達到 100% 完成後，點「**📂 打開資料夾找到檔案**」即可播放或使用。

---

## 🛠️ 開發環境與自行打包（給開發者）

### 專案結構

```text
.
├── app.py                     # 主程式進入點（WebView2 檢查、視窗啟動與背景更新）
├── build.py                   # 自動下載 yt-dlp/FFmpeg/Deno 並以 PyInstaller 打包
├── pyproject.toml             # Pytest 設定
├── requirements.txt           # Python 相依套件清單
├── README.md                  # 專案說明文件
├── backend/
│   ├── api.py                 # PyWebView JS-Python 橋接 API（含 Win32 剪貼簿讀取）
│   ├── config.py              # 設定讀寫（%LOCALAPPDATA%\YouTubeMP3Converter\config.json）
│   ├── converter.py           # 網址正規化、影片資訊讀取、MP3 轉檔與錯誤翻譯
│   └── engine.py              # 核心執行檔管理、背景靜默更新與失敗自動修復
├── ui/
│   ├── index.html             # 單頁式操作介面
│   ├── styles.css             # 淺色／深色主題樣式
│   └── app.js                 # 前端互動與進度控制邏輯
└── tests/
    ├── test_converter.py      # 網址過濾、檔名清理、進度單調性與自動修復測試
    └── test_engine_config.py  # 設定存取與背景引擎管理測試
```

### 本機開發與執行

```powershell
# 1. 建立並啟用虛擬環境
python -m venv .venv
.venv\Scripts\Activate.ps1

# 2. 安裝相依套件
pip install -r requirements.txt

# 3. 下載核心執行檔（yt-dlp.exe、ffmpeg.exe、ffprobe.exe、deno.exe）至 bin/
python build.py --download-only

# 4. 直接以開發模式啟動
python app.py
```

### 執行單元測試

```powershell
.venv\Scripts\python.exe -m pytest -v
```

### 打包為 Windows 免安裝資料夾

```powershell
.venv\Scripts\python.exe build.py
```

打包完成後的綠色免安裝版會輸出於 `dist/YouTube轉MP3小幫手/`。

---

## ❓ 常見問題

- **Q：貼上播放清單或合輯網址會一次下載幾十首歌嗎？**  
  不會。本工具為純單曲設計，會自動忽略 `&list=` 等參數，只會下載該網址對應的那一首歌；若貼上純播放清單連結，會以中文提示請您點進單支影片後再複製網址。
- **Q：為什麼需要保留 `_internal` 資料夾？**  
  打包後的執行檔依賴 `_internal` 內的介面資源與轉檔工具（FFmpeg / Deno），複製或搬移時請連同整個 `YouTube轉MP3小幫手` 資料夾一起移動。
- **Q：未來 YouTube 改版不能用怎麼辦？**  
  程式開啟時會於背景自動更新 `yt-dlp`，若轉檔時仍因改版出錯，也會自動觸發更新並重試一次，或可點擊介面最下方的「立即檢查元件更新」。

---

## ⚠️ 免責聲明

本工具僅供個人學習、研究與合法授權內容之離線備份使用，請遵守 YouTube 服務條款及當地著作權相關法規，切勿用於任何商業或侵權用途。
