# Stock Index API (Global & Taiwan Equities Universe)

提供全球主要市場（台股、美股、日股、港股、歐股）指數成分股、台灣證券交易所全市場上市櫃清單與熱門 ETF 基金成分股查詢的微服務 API。

所有市場、規範指數名稱、資料檔名與別名均統一維護於 [indices.json](indices.json)（單一資料來源），供 `app.py` 與 `upload2KV.sh` 共同讀取。

## 支援市場與指數

> 以下筆數為目前倉庫 `data/*.json` 快照（每日由 GitHub Actions 更新）。

### 1. 🇹🇼 台灣市場 (`TW`)
- **台灣全市場總集**：
  - **`TAIEX` / `TWSE` / `TSE`**：台灣證券交易所全體上市企業（目前 1,102 檔，取自 TWSE 官方 OpenAPI）。
  - **`TPEX` / `OTC`**：證券櫃檯買賣中心全體上櫃企業（目前 903 檔，取自 TPEx 官方 OpenAPI）。
  - **`TW_ALL` / `TWALL` / `ALL_TW`**：全體上市與上櫃股票總集（目前 2,005 檔），僅在 `TAIEX` 與 `TPEX` 皆通過筆數門檻時更新。
- **核心與全體 MOPS 台股 ETF / 指數（62 檔）**：
  - **`0050` / `TW0050`**：元大台灣卓越 50（MOPS 抓取）
  - **`0100` / `TW0100` / `0051` / `TW0051`**：元大台灣中型 100（MOPS 抓取）
  - **`0056` / `TW0056`**：元大高股息（MOPS 抓取）
  - **`00878` / `TW00878`**：國泰永續高股息（MoneyDJ 每日抓取，失敗降級至 MOPS `fund_00878.json`）
  - **`00919` / `TW00919`**：群益台灣精選高息（MoneyDJ 每日抓取，失敗降級至 MOPS `fund_00919.json`）
  - **`00929` / `TW00929`**：復華台灣科技優息（MoneyDJ 每日抓取，失敗降級至 MOPS `fund_00929.json`）
  - **`00940` / `TW00940`**：元大臺灣價值高息（MOPS 抓取）
  - **`00713` / `TW00713`**：元大台灣高息低波（MOPS 抓取）
  - **`00850` / `TW00850`**：元大臺灣 ESG 永續（MOPS 抓取）
  - **`TPEX50` / `006201`**：櫃買富櫃 50 指數（TPEx 官方 OpenAPI 即時抓取）
  - **另已完整納管其餘 52 檔 MOPS 季報台股 ETF（支援 `<code>` 與 `TW<code>` 查詢，完整清單見 [indices.json](indices.json)）**：
    `0052`, `0053`, `0055`, `0057`, `006203`, `006204`, `006208`, `00690`, `00692`, `00701`, `00728`, `00730`, `00731`, `00733`, `00881`, `00891`, `00892`, `00894`, `00896`, `00900`, `00901`, `00904`, `00905`, `00907`, `00912`, `00913`, `00915`, `00918`, `00921`, `00922`, `00923`, `00927`, `00930`, `00932`, `00934`, `00935`, `00936`, `00938`, `00939`, `00943`, `00944`, `00946`, `00947`, `00952`, `00961`, `00962`, `009802`, `009803`, `009804`, `009808`, `009809`, `009816`。

### 2. 🇺🇸 美國市場 (`US`)
- **`SP500` / `S&P500`**：標普 500 指數（目前 510 檔，取自 Slickcharts；另附加前沿科技與太空概念股 `SPCX`, `DXYZ`, `ASTS`, `RKLB`, `CRWV`, `FN`, `CLS`）。
- **`NASDAQ100` / `NDX`**：那斯達克 100 科技龍頭（目前 101 檔，取自 Slickcharts）。
- **`DOWJONES` / `DJI`**：道瓊工業平均指數（目前 30 檔，取自 Slickcharts）。
- **`SOX` / `PHLX` / `SOXX`**：費城半導體指數（30 檔，Wikipedia 即時抓取）。

### 3. 🇯🇵 日本市場 (`JP`)
- **`NIKKEI225` / `N225` / `JP225`**：東京證券交易所 225 檔核心龍頭成分股（取自 Wikipedia，內嵌 225 檔備援清單）。

### 4. 🇭🇰 香港市場 (`HK`)
- **`HSI` / `HANGSENG`**：香港恒生指數藍籌股（目前 85 檔，取自 Wikipedia）。
- **`HSTECH`**：恒生科技指數（30 檔，中文維基百科即時抓取）。

### 5. 🇪🇺 歐洲市場 (`EU`)
- **`DAX40` / `DAX`**：德國法蘭克福指數（40 檔，取自 Wikipedia）。
- **`FTSE100` / `FTSE` / `UK100`**：英國倫敦富時 100 指數（100 檔，取自 Wikipedia；目前快照含歷史格式 `BT.A`，後續抓取會補齊 `.L` 後綴）。
- **`EUROSTOXX50` / `SX5E` / `STOXX50`**：歐洲藍籌 50 指數（50 檔，取自 Wikipedia）。

---

## 快速使用

### 安裝依賴
```bash
pip install -r requirements.txt
```

### 抓取與更新所有指數資料
```bash
python3 crawler-mops-individual.py   # 先更新 MOPS 基金持股（data/fund_*.json）
python3 crawler-i18n.py              # 更新全球市場與標準化指數 JSON
```
執行後會在 `data/` 目錄以原子寫入生成 75 個標準化 JSON 字典（詳見 `indices.json`）與 61 檔 MOPS 基金檔 `data/fund_<code>.json`。可透過 `DATA_DIR` 環境變數覆寫資料目錄位置。

### 啟動 FastAPI 服務
```bash
uvicorn app:app --reload --port 8000
```

### API 端點指引
- **`GET /`**：API 總覽與支援市場列表。
- **`GET /health`**：健康檢查，回傳 `data/` 可用狀態與已載入指數數量。
- **`GET /indices`**：獲取所有市場（`TW`, `US`, `JP`, `HK`, `EU`）的可用指數清單。
- **`GET /stocks/{index_name}`**：獲取指定指數或全市場的所有成分股（支援大小寫與別名映射）。
- **`GET /stock/{stock_code}`**：跨市場查詢單檔股票所屬市場與指數（支援 `.TW`, `.TWO`, `.T`, `.HK`, `.DE`, `.L`, `.PA` 等後綴及 `BRK.B`/`BRK-B` 轉換；回傳 `index` 與完整 `indices` 清單）。
- **`GET /search/{company_name}`**：全球跨市場模糊搜尋公司名稱或代號（拒絕空白查詢；可選填 `?limit=` 限制回傳筆數，未指定時回傳全部符合項目）。
- **`GET /market/{market}`**：獲取指定市場（`TW`, `US`, `JP`, `HK`, `EU`）的所有指數及成分股字典。

### 執行測試
```bash
pytest -q
```

---

## 研究與歷史紀錄 (`history/`)

每次 `git pull` 後即可直接離線分析所有歷史變動，不需要重翻 Git commit：
- **`history/changes.jsonl`**：每次指數成分股有變動時追加一行（只記 `added` / `removed` / `renamed`，一年 `< 1 MB`）。
- **`history/quarterly/{roc_year}Q{season}/`**：每季封存一次 61 檔 MOPS 台股 ETF 原始持股與 `funds_summary.json`（同季冪等不覆寫，一年約 `278 KB`）。

```python
import pandas as pd

# 讀取所有成分股換股／更名紀錄
df = pd.read_json("history/changes.jsonl", lines=True)
print(df[df["index"] == "00919"])
```

---

## Cloudflare Workers KV 邊緣發布

執行 `upload2KV.sh` 會先依序執行爬蟲，再依 `indices.json` 驗證所有 75 個 JSON 檔並以 **`wrangler kv bulk put`** 批次發布至 Cloudflare Workers KV：
```bash
export CLOUDFLARE_ACCOUNT_ID=your_account_id
export CLOUDFLARE_KV_NAMESPACE_ID=your_namespace_id
export CLOUDFLARE_API_TOKEN=your_api_token
bash ./upload2KV.sh
```
GitHub Actions（[.github/workflows/update-data.yml](.github/workflows/update-data.yml)）每日 04:30 `Asia/Taipei` 自動執行並提交更新後的 `data/*.json`。

## 資料來源與備援說明
1. **零金鑰外洩**：所有 Cloudflare Token、Account ID 與 Namespace ID 均透過環境變數注入，禁止硬編碼。
2. **實際備援層級（75 個指數已全數接上線上爬蟲 / OpenAPI）**：
   - **即時抓取 + 本地快取備援**：`TAIEX`, `TPEX`, `SP500`, `NASDAQ100`, `DOWJONES`, `HSI`, `DAX40`, `FTSE100`, `EUROSTOXX50`（抓取失敗或低於筆數門檻時記錄 warning 並保留本地快取）。
   - **即時抓取 + MOPS 季報 / 本地快取 / 內嵌備援**：`00878`, `00919`, `00929`（MoneyDJ 每日抓取，失敗自動降級至 `fund_<code>.json` → 本地快取 → 內嵌備援）；`TPEX50`（TPEx OpenAPI）、`SOX` / `HSTECH` / `NIKKEI225`（Wikipedia，使用 `WIKI_HEADERS` 避免 HTTP 429）。
   - **MOPS 季報全量抓取（61 檔台股 ETF）**：透過單次 `ajax_t78sb04`（`type=05`）解析元大、富邦、國泰、中信、群益、兆豐、永豐、凱基、台新、復華、富蘭克林華美、野村、第一金、大華銀、統一、玉山、聯邦、華南永昌等全部 61 檔 ETF；`upload2KV.sh` 若遇 MOPS 維護會發出 `::warning::` 並續跑全球指數更新。
   - **註**：`t78sb35_new` 選單中的 `type=01..04`（每日淨資產、每週產業比例、每月前五大、淨值比較表）並不在 `ajax_t78sb04` 端點處理。
3. **已知待確認事項**：
   - `SP500` 目前會附加 `FRONTIER_US_STOCKS`（7 檔前沿科技股），若需純標普 500 成分股請留意差異。
   - `data/all_stock_data.json` 與 `elder/` 為舊版歷史檔案，未由現行 API 或排程使用。
