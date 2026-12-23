from fastapi import FastAPI, HTTPException, Query
from pathlib import Path
from typing import Dict, Optional, Tuple
import json
import logging
import os
import re

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = Path(os.getenv("DATA_DIR", BASE_DIR / "data")).resolve()
MANIFEST_PATH = BASE_DIR / "indices.json"

app = FastAPI(
    title="Stock Index API",
    description="提供全球市場（台股、美股、日股、港股、歐股）指數與全市場成分股查詢微服務",
)


def _load_manifest() -> Tuple[Dict[str, list], Dict[str, Tuple[str, str, str]]]:
    """從 indices.json 載入市場與指數別名映射（單一資料來源）"""
    with open(MANIFEST_PATH, "r", encoding="utf-8") as f:
        raw = json.load(f)

    market_indices: Dict[str, list] = {}
    file_mapping: Dict[str, Tuple[str, str, str]] = {}

    for market, entries in raw.get("markets", {}).items():
        market_upper = market.upper()
        market_indices[market_upper] = []
        for entry in entries:
            canonical = entry["canonical"].upper()
            filename = entry["filename"]
            market_indices[market_upper].append(canonical)
            file_mapping[canonical] = (market_upper, filename, canonical)
            for alias in entry.get("aliases", []):
                file_mapping[alias.upper()] = (market_upper, filename, canonical)

    return market_indices, file_mapping


MARKET_INDICES, INDEX_FILE_MAPPING = _load_manifest()

# 以檔案修改時間 (mtime_ns) 為鍵的記憶體快取，避免每次請求重複讀檔解析
_DATA_CACHE: Dict[str, Tuple[int, Dict[str, str]]] = {}

# 歐股常見交易所後綴
_EU_SUFFIXES = (".DE", ".L", ".PA", ".AS", ".MI", ".MC", ".SW", ".VI", ".ST", ".CO", ".HE", ".OL", ".BR", ".LS", ".IR")
_LEGACY_INDEX_RE = re.compile(r"^[a-z0-9_-]+$")


def _resolve_safe_data_path(file_name: str) -> Path:
    """確保檔案路徑嚴格位於 DATA_DIR 內，防止路徑遍歷"""
    candidate = (DATA_DIR / file_name).resolve()
    try:
        candidate.relative_to(DATA_DIR)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid data file path") from exc
    return candidate


def load_stock_data(file_name: str) -> Dict[str, str]:
    """載入股票數據（含 mtime 快取、路徑安全檢查與壞檔保護）"""
    path = _resolve_safe_data_path(file_name)
    cache_key = str(path)

    try:
        stat = path.stat()
    except FileNotFoundError:
        _DATA_CACHE.pop(cache_key, None)
        return {}
    except OSError as exc:
        logger.warning("Failed to stat %s: %s", path, exc)
        return {}

    cached = _DATA_CACHE.get(cache_key)
    if cached is not None and cached[0] == stat.st_mtime_ns:
        return cached[1]

    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError, UnicodeDecodeError, OSError) as exc:
        logger.warning("Failed to load JSON from %s: %s", path, exc)
        return {}

    if not isinstance(data, dict):
        logger.warning("Expected JSON object in %s, got %s", path, type(data).__name__)
        return {}

    _DATA_CACHE[cache_key] = (stat.st_mtime_ns, data)
    return data


def _stock_code_candidates(market: str, code_raw: str, code_upper: str) -> list:
    """產生指定市場的股票代號查詢候選清單"""
    if market == "TW":
        bare = code_upper.removesuffix(".TW").removesuffix(".TWO")
        return [code_raw, code_upper, bare]

    if market == "US":
        candidates = [code_raw, code_upper]
        if "." in code_upper:
            candidates.append(code_upper.replace(".", "-"))
        if "-" in code_upper:
            candidates.append(code_upper.replace("-", "."))
        return candidates

    if market == "JP":
        bare = code_upper.removesuffix(".T")
        return [code_raw, code_upper, f"{bare}.T", bare]

    if market == "HK":
        bare = code_upper.removesuffix(".HK")
        normalized = bare.lstrip("0").zfill(4) if bare.isdigit() else bare
        return [code_raw, code_upper, f"{normalized}.HK", normalized, bare]

    if market == "EU":
        candidates = [code_raw, code_upper]
        bare = code_upper
        for suffix in _EU_SUFFIXES:
            if code_upper.endswith(suffix):
                bare = code_upper.removesuffix(suffix)
                break
        if bare != code_upper:
            candidates.append(bare)
        else:
            candidates.extend(f"{bare}{suffix}" for suffix in _EU_SUFFIXES)
        return candidates

    if market == "ETF":
        bare = code_upper.removesuffix(".TW").removesuffix(".TWO")
        candidates = [code_raw, code_upper, bare]
        if bare.isdigit() or (len(bare) >= 4 and bare[0].isdigit()):
            candidates.extend([f"{bare}.TW", f"{bare}.TWO"])
        return candidates

    if market == "FUTURES":
        bare = code_upper.removesuffix("=F")
        return [code_raw, code_upper, f"{bare}=F", bare]

    if market == "FX":
        bare = code_upper.removesuffix("=X").replace("/", "")
        return [code_raw, code_upper, f"{bare}=X", bare]

    return [code_raw, code_upper]


@app.get("/")
def read_root():
    """API 根路徑"""
    return {
        "message": "Welcome to Stock Index API (Global & Taiwan Equities Universe)",
        "supported_markets": list(MARKET_INDICES.keys()),
        "available_endpoints": [
            "/health",
            "/indices",
            "/stocks/{index_name}",
            "/stock/{stock_code}",
            "/search/{company_name}",
            "/market/{market}",
        ],
    }


@app.get("/health")
def health_check():
    """健康檢查與資料檔可用性狀態"""
    loaded = 0
    missing = []
    for market, indices in MARKET_INDICES.items():
        for idx in indices:
            _, filename, canonical = INDEX_FILE_MAPPING[idx]
            if load_stock_data(filename):
                loaded += 1
            else:
                missing.append(f"{market}:{canonical}")

    status = "ok" if not missing else "degraded"
    return {
        "status": status,
        "data_dir_exists": DATA_DIR.is_dir(),
        "loaded_indices": loaded,
        "missing_indices": missing,
    }


@app.get("/indices")
def get_indices():
    """獲取所有市場可用的指數與大盤列表"""
    return {"indices": MARKET_INDICES}


@app.get("/stocks/{index_name}")
def get_index_stocks(index_name: str):
    """獲取指定指數或大盤的所有成分股"""
    index_clean = index_name.strip().upper()

    if index_clean in INDEX_FILE_MAPPING:
        market, filename, canonical = INDEX_FILE_MAPPING[index_clean]
        data = load_stock_data(filename)
        if not data:
            raise HTTPException(status_code=404, detail=f"Data for {index_name} not found")
        return {"market": market, "index": canonical, "stocks": data}

    # 嚴格驗證舊版命名相容查詢，防止路徑遍歷
    legacy_slug = index_clean.lower()
    if _LEGACY_INDEX_RE.fullmatch(legacy_slug):
        legacy_file = f"stock_data_{legacy_slug}.json"
        data = load_stock_data(legacy_file)
        if data:
            return {"market": "TW", "index": index_clean, "stocks": data}

    raise HTTPException(status_code=404, detail=f"Index '{index_name}' not found")


@app.get("/stock/{stock_code}")
def get_stock_info(stock_code: str):
    """根據股票代號查詢全球所屬市場與指數公司資訊"""
    code_raw = stock_code.strip()
    if not code_raw:
        raise HTTPException(status_code=400, detail="Stock code must not be empty")

    code_upper = code_raw.upper()
    result = {}

    for market, indices in MARKET_INDICES.items():
        candidates = _stock_code_candidates(market, code_raw, code_upper)
        matched_indices = []
        matched_company = None
        for idx in indices:
            _, filename, canonical = INDEX_FILE_MAPPING[idx]
            data = load_stock_data(filename)
            for candidate in candidates:
                if candidate in data:
                    matched_indices.append(canonical)
                    if matched_company is None:
                        matched_company = data[candidate]
                    break
        if matched_indices:
            result[market] = {
                "index": matched_indices[0],
                "indices": matched_indices,
                "company": matched_company,
            }

    if not result:
        raise HTTPException(status_code=404, detail=f"Stock '{stock_code}' not found across all markets")
    return result


@app.get("/search/{company_name}")
def search_company(
    company_name: str,
    limit: Optional[int] = Query(
        default=None,
        ge=1,
        le=5000,
        description="跨市場最大回傳筆數（未指定時回傳全部符合項目以維持向下相容）",
    ),
):
    """根據公司名稱搜尋全球股票（跨市場模糊搜尋）"""
    query = company_name.lower().strip()
    if not query:
        raise HTTPException(status_code=400, detail="Search query must not be empty")

    result = {}
    total_matches = 0

    for market, indices in MARKET_INDICES.items():
        if limit is not None and total_matches >= limit:
            break
        market_hits = {}
        for idx in indices:
            if limit is not None and total_matches >= limit:
                break
            _, filename, canonical = INDEX_FILE_MAPPING[idx]
            data = load_stock_data(filename)
            matches = {}
            for code, name in data.items():
                if not isinstance(code, str) or not isinstance(name, str):
                    continue
                if query in name.lower() or query in code.lower():
                    matches[code] = name
                    total_matches += 1
                    if limit is not None and total_matches >= limit:
                        break
            if matches:
                market_hits[canonical] = matches
        if market_hits:
            result[market] = market_hits

    if not result:
        raise HTTPException(status_code=404, detail=f"No matches found for '{company_name}'")
    return result


@app.get("/market/{market}")
def get_market_stocks(market: str):
    """獲取指定市場的所有指數與成分股數據"""
    market_upper = market.upper().strip()
    if market_upper not in MARKET_INDICES:
        raise HTTPException(
            status_code=404,
            detail=f"Invalid market '{market}'. Supported markets: {list(MARKET_INDICES.keys())}",
        )

    result = {}
    for idx in MARKET_INDICES[market_upper]:
        _, filename, canonical = INDEX_FILE_MAPPING[idx]
        data = load_stock_data(filename)
        if data:
            result[canonical] = data

    if not result:
        raise HTTPException(status_code=404, detail=f"No data found for market '{market}'")
    return {"market": market_upper, "data": result}
