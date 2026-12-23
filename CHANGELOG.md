# Changelog

All notable changes to the `stock-index-api` project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [1.6.0] - 2026-12-23

### Added
- **擴充全球跨資產市場 (`ETF`, `FUTURES`, `FX`)**：
  - `indices.json` 新增 3 大跨資產市場（共 10 份標準 `*_data.json`，自動納入每日排程與 Cloudflare Workers KV 批次發布）：
    - **`ETF`**：`US_SECTOR_ETF`（標普 11 大板塊與大盤）、`BOND_ETF`（美債全存續期與信用債）、`COMMODITY_CRYPTO_ETF`（黃金／原油／天然氣／銅／BTC／ETH 現貨 ETF）、`TW_POPULAR_ETF`（每日從 MOPS `funds_summary.json` 動態匯整 61 檔台股 ETF＋熱門美債／美股 ETF）。
    - **`FUTURES`**：`ENERGY_FUTURES`（WTI/布蘭特原油、天然氣、汽油、熱燃油）、`METALS_FUTURES`（金/銀/銅/白金/鈀金）、`AGRI_FUTURES`（玉米/小麥/黃豆/咖啡/糖/棉/可可）、`INDEX_RATES_FUTURES`（ES/NQ/YM/RTY/NKD/美債期貨/VIX）。
    - **`FX`**：`MAJOR_FX`（美元指數 DXY 與 G10 貨幣對）、`ASIA_FX`（USD/TWD、CNY、CNH、HKD、KRW、SGD、JPY/TWD 等）。
  - `app.py` 強化 `_stock_code_candidates()`，支援 `CL` → `CL=F`、`TWD` → `TWD=X`、`0050` → `0050.TW` 簡寫跨市場查詢。
  - 更新 `tests/test_api_and_data.py` 與 `readme.md`。

## [1.5.0] - 2026-12-20

### Added
- **輕量歷史紀錄與研究封存 (`history/`)**：
  - `crawler-i18n.py` 新增 `record_index_change()`：每次更新前比對舊快照，僅在有 `added` / `removed` / `renamed` 實際變動時追加一行至 `history/changes.jsonl`（台北時間日期，一年 `< 1 MB`；空舊檔或無變動皆不寫入）。
  - `crawler-mops-individual.py` 新增 `archive_quarterly_snapshot()`：每季冪等封存一次 61 檔 MOPS 基金持股與 `funds_summary.json` 至 `history/quarterly/{year}Q{season}/`（一年約 `278 KB`）。
  - 兩支爬蟲均支援 `HISTORY_DIR` 環境變數覆寫。
  - `.github/workflows/update-data.yml` 將 `history/changes.jsonl` 與 `history/quarterly` 納入自動 commit 範圍。
  - 補齊 `tests/test_api_and_data.py` 單元測試與 `readme.md` 研究查詢範例。

## [1.4.0] - 2026-12-20

### Added
- **MOPS 台股 ETF 全面擴充至全部 61 檔 (`crawler-mops-individual.py`, `indices.json`, `crawler-i18n.py`)**：
  - 修正標題解析邏輯，解除原本只抓取「元大」的限制，完整收錄 18 家投信共 **61 檔**台股 ETF（元大、富邦、國泰、中信、群益、兆豐、永豐、凱基、台新、復華、富蘭克林華美、野村、第一金、大華銀、統一、玉山、聯邦、華南永昌），實測 **61/61 對應證券代號、0 未映射、0 重複**。
  - 修正傘型子基金解析：優先提取「之...」後之子基金名稱，將原本互相覆蓋的兩檔 `台灣ETF傘型` 正確分離為 **`0053`**（電子科技，167 檔）與 **`0055`**（金融，15 檔），並將 `元大摩臺` 映射至 **`006203`**。
  - 將新增的 52 檔 ETF 全數納入 `indices.json`（總計 **75** 個標準指數、**159** 個 Cloudflare KV 鍵），`crawler-i18n.py` 改由 `indices.json` 的 `mops_file` 欄位自動同步 `fund_<code>.json` → `tw<code>_data.json`。
  - `00878`、`00919`、`00929` 維持 MoneyDJ 為每日主要來源，並新增 MOPS `fund_00878.json`/`fund_00919.json`/`fund_00929.json` 作為次級備援（優於本地舊快取與內嵌清單）。
  - `funds_summary.json` 擴充記錄 `full_name`、`issuer`、`year`、`season`。

### Removed
- 清理舊版未映射與碰撞遺留之中文命名 MOPS 中間檔（`data/fund_台灣ETF傘型*.json`、`data/fund_摩臺*.json`、`data/fund_台灣高股息*.json`、`data/fund_臺灣*.json`）。

### Changed
- 同步更新 `tests/test_api_and_data.py`（傘型子基金 `0053`/`0055`/`00878`/`00850` 映射驗證，KV 鍵數改由 `indices.json` 動態計算）與 `readme.md`。

## [1.3.1] - 2026-12-20

### Changed
- **GitHub Actions 升級至原生 Node 24 (`.github/workflows/update-data.yml`)**：`actions/checkout@v7`、`actions/setup-python@v7`、`actions/setup-node@v7` 與 `node-version: "24"`，消除 Node.js 20 棄用警示。
- **Code Review (`codex` + `omp`) 修復**：
  - `upload2KV.sh`：`crawler-mops-individual.py` 失敗時改輸出 `::warning::` 並繼續執行 `crawler-i18n.py` 與 KV 批次發布，避免單一 MOPS 異常阻斷全市場更新；同時區分 `WRANGLER_DIR` 與 `DATA_DIR`，正確支援 `DATA_DIR` 環境變數覆寫。
  - `app.py`：`/search/{company_name}` 的 `limit` 改為 `Optional[int] = None`（未指定時回傳全部符合項目，確保向下相容不默默截斷）。
  - `tests/test_api_and_data.py`：`/health` 預期數量改由 `indices.json` 動態計算；新增無 `limit` 全量搜尋驗證與 `upload2KV.sh` 端到端測試（驗證 MOPS 容錯與 `DATA_DIR` 覆寫）。

## [1.3.0] - 2026-12-20

### Added
- **單一資料來源 `indices.json`**：統一管理五大市場（`TW`, `US`, `JP`, `HK`, `EU`）的 23 個標準指數、對應 JSON 檔名、API 別名與向下相容之 `kv_aliases`，供 `app.py` 與 `upload2KV.sh` 共用，消除 8 個別名（`TSE`, `ALL_TW`, `S&P500`, `NDX`, `DJI`, `SOXX`, `UK100`, `SX5E`）在 KV 與 API 之間的漂移。
- **FastAPI `/health` 健康檢查端點**：回報 `DATA_DIR` 狀態、已載入指數數量與缺漏清單。
- **自動化契約與冒煙測試 (`tests/test_api_and_data.py`)**：驗證 `indices.json` 所有 23 個 JSON 檔格式與非空內容、API 別名解析、代號正規化、空查詢攔截、路徑遍歷防護、原子寫入、壞檔讀取及傘型基金防覆蓋邏輯。
- **HTTP 重試與原子寫入**：`crawler-i18n.py` 與 `crawler-mops-individual.py` 全面導入 `requests.Session` + `Retry` 退避重試、stdlib `logging` 及 `tempfile` + `os.replace()` 原子寫入。

### Changed
- **全數 23 個指數改為線上即時爬蟲 (`crawler-i18n.py`)**：
  - `TPEX50`：改為串接櫃買中心官方 OpenAPI（`https://www.tpex.org.tw/openapi/v1/tpex50_constituents`）。
  - `00878`、`00919`、`00929`：改由 MoneyDJ（`Basic0007B.xdjhtm`）即時抓取完整成分股（實測分別取得 30 / 48 / 50 檔，修正舊靜態清單 00919 僅 30 檔、00929 僅 40 檔的過期問題）。
  - `SOX`：改由英文維基百科 `PHLX_Semiconductor_Sector` 即時解析 30 檔成分股。
  - `HSTECH`：改由中文維基百科 `恒生科技指數` 即時解析 30 檔成分股。
  - 新增符合 Wikimedia 政策之 `WIKI_HEADERS` 供所有 Wikipedia 請求使用，解決通用 Chrome User-Agent 觸發 HTTP 429 的問題。
  - 以上 6 個指數皆保留「線上抓取 → 本地快取 → 內嵌備援」三層降級。
- **依賴清單修復 (`requirements.txt`)**：移除未使用的 `flask` 與 `python-dotenv`，補齊 `fastapi>=0.110.0` 與 `uvicorn>=0.29.0` 並加上版本下限與結尾換行。
- **API 查詢與效能強化 (`app.py`)**：
  - `DATA_DIR` 改以 `Path(__file__).resolve().parent / "data"` 為基準（支援 `DATA_DIR` 環境變數覆寫）。
  - 新增 `mtime_ns` 記憶體快取並捕獲 `JSONDecodeError` / `UnicodeDecodeError` / `OSError`，路由改為 sync `def` 避免阻塞事件迴圈。
  - `/stock/{stock_code}` 重構為單一資料驅動查詢，使用 `.removesuffix()` 處理 `.TW`/`.TWO`/`.T`/`.HK`、修正港股 5 碼補零、支援美股 `BRK.B`/`BRK-B` 與歐股後綴雙向匹配，並新增非破壞性欄位 `indices` 回傳完整所屬指數。
  - `/search/{company_name}` 拒絕空白查詢（HTTP 400），新增 `limit` 參數（預設 500、上限 2000，兼顧向下相容與防護）並驗證字串型別。
- **爬蟲強健性強化 (`crawler-i18n.py`)**：
  - 統一使用 `requests.Session` 取代混用 `urllib.request`，並將四組重複的 Wikipedia 表格解析器抽離為 `_fetch_wiki_table()`。
  - 新增 `load_cached_json()` 安全讀檔，修正 TWSE/TPEx `None.strip()` 風險，補齊 Slickcharts 最小筆數門檻，並要求 `TAIEX` 與 `TPEX` 皆達門檻才更新 `twall_data.json`。
  - 修正 `FTSE100` 與 `DAX40` 後綴判定（避免誤判 `BT.A` 等類別股），`Nikkei 225` 放寬為 `220–230` 容錯區間，降級與缺檔均記錄 warning。
- **MOPS 爬蟲修復 (`crawler-mops-individual.py`)**：
  - 補齊 `FUND_NAME_MAPPING` 的「台/臺」異體與 `0056`/`00713`/`00940`/`00850` 映射。
  - 解析並附帶基金公司代號 `co_id` 與碰撞序號，修復傘型基金（`台灣ETF傘型`）靜默覆蓋問題；遇到新基金標題一律重置狀態，跳過空表格與 `nan` 值，並修正 `Asia/Taipei` 時區季度計算。
  - 失敗或解析出 0 檔基金時以非零退出碼 (`sys.exit(1)`) 結束。
- **Cloudflare KV 發布與 CI 流程強化 (`upload2KV.sh`, `.github/workflows/update-data.yml`)**：
  - `upload2KV.sh` 改為驗證 `CLOUDFLARE_ACCOUNT_ID`、`CLOUDFLARE_API_TOKEN`、`CLOUDFLARE_KV_NAMESPACE_ID` 全數到位，移除 `|| true` 錯誤吞噬，並改用 `npx wrangler kv bulk put --remote` 批次上傳（取代 47 次序列化呼叫）。
  - 僅在未指定 `PYTHON_BIN` 時自動啟用 `.venv`。
  - CI commit pathspec 收窄至 `data/*_data.json`、`data/fund_*.json`、`data/funds_summary.json`（排除 `package.json`/`package-lock.json`），push 前加入 `git pull --rebase`。
- **套件設定與文檔同步 (`data/package.json`, `readme.md`)**：補上 `private: true` 與 `engines.node >= 22.0.0`；修正 `readme.md` 內過時的筆數、備援層級說明、安裝步驟、`/health` 端點與 `CLOUDFLARE_ACCOUNT_ID` 說明。

### Removed
- 移除已失效且被 GitHub Actions 取代的 `crontab`（原指向不存在的 `/app/crawler.py`）。
- 移除與 CI（`npm ci`）重複的 `data/pnpm-lock.yaml`。
- 移除 `app.py` 內不可達且拼錯副檔名的 `stock_data_` 轉檔備援與未使用的型別匯入。

### Security
- **恢復 MOPS TLS 憑證驗證**：移除 `crawler-mops-individual.py` 中的 `verify=False` 與 `urllib3.disable_warnings(...)`。
- **路徑遍歷防護**：`app.py` 新增 `_resolve_safe_data_path()` 與 `_LEGACY_INDEX_RE` 驗證，確保讀檔路徑嚴格限定於 `DATA_DIR` 內。
- 嚴格遵守零洩漏鐵律，無任何硬編碼 API Key 或憑證。

## [1.2.0] - 2026-10-31

### Added
- **台灣全市場 (TWSE & TPEx) 官方 OpenAPI 接入**:
  - 接入台灣證券交易所 OpenAPI 抓取 1,099 檔上市公司清單，產出 `data/taiex_data.json`（支援 `TAIEX`, `TWSE` 查詢）。
  - 接入證券櫃檯買賣中心 OpenAPI 抓取 897 檔上櫃公司清單，產出 `data/tpex_data.json`（支援 `TPEX`, `OTC` 查詢）。
  - 合併產出 1,996 檔全市場股票清單 `data/twall_data.json`（支援 `TW_ALL`, `TWALL` 查詢），供下游量化模型按需獲取全市場時序預測標的。
- **台灣核心與高息旗艦 ETF 指數標準化**:
  - 標準化產出並支援：
    - `0050`（台灣 50 / `tw0050_data.json`，50 檔）
    - `0100` / `0051`（台灣中型 100 / `tw0100_data.json`，100 檔）
    - `0056`（台灣高股息 / `tw0056_data.json`，50 檔）
    - `00878`（國泰永續高股息 / `tw00878_data.json`，30 檔）
    - `00919`（群益精選高息 / `tw00919_data.json`，30 檔）
    - `00929`（復華科技優息 / `tw00929_data.json`，40 檔）
    - `00940`（元大臺灣價值高息 / `tw00940_data.json`，50 檔）
    - `00713`（元大台灣高息低波 / `tw00713_data.json`，50 檔）
    - `00850`（元大臺灣 ESG 永續 / `tw00850_data.json`，110 檔）
    - `TPEX50`（櫃買富櫃 50 / `tpex50_data.json`，50 檔）
- **全球核心市場大盤與半導體指數擴充**:
  - 🇺🇸 **美國 (`US`)**：新增 `SOX` / `PHLX`（費城半導體 30 檔全球晶片龍頭：`NVDA`, `TSM`, `AVGO`, `AMD`, `QCOM`, `INTC`, `TXN`, `MU`, `ASML`, `ARM` 等）。
  - 🇭🇰 **香港 (`HK`)**：新增 `HSI` / `HANGSENG`（恒生指數 85 檔藍籌）與 `HSTECH`（恒生科技 30 檔科技旗艦）。
  - 🇪🇺 **歐洲 (`EU`)**：新增 `DAX40`（德國 40 檔）、`FTSE100`（英國富時 100 檔）、`EUROSTOXX50`（歐洲藍籌 50 檔）。
- **FastAPI 全球多市場（TW, US, JP, HK, EU）五大核心架構升級 (`app.py`)**:
  - `/indices`：全面輸出五大市場分類目錄。
  - `/stocks/{index_name}`：全面支援大小寫、別名映射與相容模式。
  - `/stock/{stock_code}`：支援跨五大市場的代碼智慧解析（包含 `.TW`, `.T`, `.HK`, `.DE`, `.L`, `.PA` 等）。
  - `/search/{company_name}`：全球跨市場模糊搜尋公司名稱或代號。
  - `/market/{market}`：依市場代碼返回該市場全量指數與成分股字典。
- **Cloudflare Workers KV 批次上傳腳本擴充 (`upload2KV.sh`)**:
  - 補齊台股、美股、日股、港股、歐股所有大盤與 ETF 鍵值映射，一鍵同步發布至邊緣節點。
- **文檔全面更新**:
  - 更新 `readme.md` 說明新增之全球市場、指數代號、端點用法與資料結構。

### Security
- 嚴格遵守零洩漏鐵律，無任何硬編碼 API Key 或憑證。

## [1.1.0] - 2026-10-31

### Added
- **Nikkei 225 (日經 225 / N225 / JP225) 支援**:
  - `crawler-i18n.py` 新增日經 225 資料收集功能，抓取 Wikipedia 即時成分股資料，並內嵌 225 檔東京證券交易所龍頭成分股完整備援清單（包含 `8035.T` Tokyo Electron、`9984.T` SoftBank Group、`6857.T` Advantest、`6146.T` Disco、`4063.T` Shin-Etsu、`6920.T` Lasertec 等）。
  - 自動產出 `data/nikkei225_data.json`。
- **AI & Space Frontier Tickers 支援**:
  - 於 `crawler-i18n.py` 之 S&P 500 成分股資料收集流程中，自動補齊並確保創新科技與太空概念股：`SPCX`, `DXYZ`, `ASTS`, `RKLB`, `CRWV`, `FN`, `CLS`。
- **FastAPI 多市場與日股端點擴充 (`app.py`)**:
  - 新增 `JP_INDICES = ["NIKKEI225"]`。
  - `/indices` 新增 `"JP": ["NIKKEI225"]`。
  - `/stocks/{index_name}` 支援 `NIKKEI225`, `N225`, `JP225`，自動讀取 `nikkei225_data.json` 並回傳 `market: "JP"`。
  - `/stock/{stock_code}` 支援日股代號查詢（如 `8035` 與 `8035.T` 雙向解析相容）。
  - `/search/{company_name}` 支援日股公司名稱模糊搜尋。
  - `/market/{market}` 支援 `JP` 市場查詢。
- **Cloudflare KV 上傳擴充 (`upload2KV.sh`)**:
  - 新增 `NIKKEI225`, `N225`, `JP225` 三個 Key 指向 `nikkei225_data.json`，自動同步至 Cloudflare Workers KV。
- **專案文檔更新**:
  - 更新 `readme.md` 說明日股日經 225 端點、Frontier 概念股擴充與 KV 映射設定。

### Fixed
- **台股基金持股相容性**:
  - `app.py` 中 `load_stock_data()` 增強自動映射機制，若找不到 `stock_data_{index}.json` 則平滑降級讀取 `fund_{index}.json`。

### Security
- 遵循零洩漏鐵律，無任何硬編碼 API Key 或憑證。
