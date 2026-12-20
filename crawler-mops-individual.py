"""
解析 MOPS 基金每季持股明細 (ajax_t78sb04)，將全部 61 檔台股 ETF 持股分別儲存為 fund_<code>.json
"""
from datetime import datetime
from io import StringIO
import json
import logging
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup
import pandas as pd
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger(__name__)

# 設定資料目錄（以專案根目錄為基準，可透過 DATA_DIR / HISTORY_DIR 環境變數覆寫）
BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = Path(os.getenv("DATA_DIR", BASE_DIR / "data")).resolve()
DATA_DIR.mkdir(parents=True, exist_ok=True)
HISTORY_DIR = Path(os.getenv("HISTORY_DIR", BASE_DIR / "history")).resolve()

TAIPEI_TZ = ZoneInfo("Asia/Taipei")


def _normalize_fund_name(name: str) -> str:
    """統一「台/臺」與移除空白，避免全半形與異體字造成比對漏失"""
    return re.sub(r"\s+", "", name).replace("台", "臺")


# 全部 61 檔 MOPS 台股 ETF 名稱（以正規化後字串）→ 證券代號映射
# 傘型基金一律先提取「之...」後之子基金名稱再進行比對
_RAW_FUND_CODE_MAPPING = [
    # 元大投信 (9)
    ("元大台灣卓越50", "0050"),
    ("元大台灣中型100", "0100"),
    ("元大台灣高股息低波動", "00713"),
    ("元大台灣高股息", "0056"),
    ("元大摩臺", "006203"),
    ("元大MSCI台灣", "006203"),
    ("元大臺灣ESG永續", "00850"),
    ("元大臺灣價值高息", "00940"),
    ("電子科技", "0053"),
    ("金融", "0055"),
    # 富邦投信 (10)
    ("富邦台灣科技指數", "0052"),
    ("富邦台灣摩根指數股票型", "0057"),
    ("富邦台灣釆吉50", "006208"),
    ("富邦臺灣公司治理100", "00692"),
    ("富邦道瓊臺灣優質高息30", "00730"),
    ("富邦臺灣中小A級動能50", "00733"),
    ("富邦台灣核心半導體", "00892"),
    ("富邦特選台灣高股息30", "00900"),
    ("富邦台灣旗艦動能50", "009802"),
    ("富邦台灣淨零轉型ESG50", "009809"),
    # 國泰投信 (4)
    ("臺灣低波動股利精選30", "00701"),
    ("台灣ESG永續高股息", "00878"),
    ("國泰台灣科技龍頭", "00881"),
    ("國泰台灣領袖50", "00922"),
    # 中信投信 (5)
    ("中國信託臺灣ESG永續關鍵半導體", "00891"),
    ("中國信託特選小資高價30", "00894"),
    ("中國信託臺灣綠能及電動車", "00896"),
    ("中國信託臺灣智慧50", "00912"),
    ("中國信託臺灣優選成長高股息", "00934"),
    # 群益投信 (4)
    ("群益台灣精選高息", "00919"),
    ("群益台灣ESG低碳50", "00923"),
    ("群益台灣半導體收益", "00927"),
    ("群益台灣科技高息成長", "00946"),
    # 兆豐投信 (5)
    ("兆豐臺灣藍籌30", "00690"),
    ("兆豐特選台灣晶圓製造", "00913"),
    ("兆豐台灣產業龍頭存股等權重", "00921"),
    ("兆豐台灣ESG永續高股息等權重", "00932"),
    ("兆豐台灣電子成長高息等權重", "00943"),
    # 永豐投信 (4)
    ("永豐臺灣加權", "006204"),
    ("永豐台灣智能車供應鏈", "00901"),
    ("永豐台灣優選入息存股", "00907"),
    ("永豐台灣ESG低碳高息40", "00930"),
    # 凱基投信 (4)
    ("凱基台灣優選高股息30", "00915"),
    ("凱基台灣優選30", "00938"),
    ("凱基優選台灣AI50", "00952"),
    ("凱基台灣TOP50", "009816"),
    # 台新投信 (4)
    ("台新臺灣全市場半導體精選30", "00904"),
    ("台新臺灣永續高息中小型", "00936"),
    ("台新臺灣IC設計動能", "00947"),
    ("台新臺灣AI優息動能", "00962"),
    # 復華投信 (2)
    ("復華富時台灣高股息低波動", "00731"),
    ("復華台灣科技優息", "00929"),
    # 富蘭克林華美 (2)
    ("富蘭克林華美臺灣Smart", "00905"),
    ("富蘭克林華美臺灣ESG永續高息", "00961"),
    # 野村投信 (2)
    ("野村臺灣創新科技50", "00935"),
    ("野村臺灣趨勢動能高股息", "00944"),
    # 其他投信 (6)
    ("第一金臺灣工業菁英30", "00728"),
    ("大華銀台灣優選股利高填息30", "00918"),
    ("統一台灣高息動能", "00939"),
    ("玉山臺灣市值動能50", "009803"),
    ("聯邦台灣精彩50", "009804"),
    ("華南永昌台灣優選50", "009808"),
]

# 依長度由長到短排序，避免短關鍵字（如「金融」）搶先比對
FUND_NAME_MAPPING = sorted(
    [(_normalize_fund_name(name), code, name) for name, code in _RAW_FUND_CODE_MAPPING],
    key=lambda item: len(item[0]),
    reverse=True,
)


def _atomic_write_json(path: Path, data) -> None:
    """以原子寫入 (temp file + os.replace) 保存 JSON 檔案"""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.write("\n")
        os.replace(tmp_path, path)
    except Exception:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)
        raise


def _build_session() -> requests.Session:
    session = requests.Session()
    retry = Retry(
        total=3,
        backoff_factor=1.0,
        status_forcelist=[429, 500, 502, 503, 504],
        allowed_methods=["POST"],
    )
    adapter = HTTPAdapter(max_retries=retry)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    return session


def _extract_header_meta(table_text: str) -> dict | None:
    """從基金標題表格提取完整基金名稱、子基金名、投信公司代號與名稱"""
    compact = " ".join(table_text.split())
    if "公司代號" not in compact or "證券投資信託基金" not in compact or len(compact) >= 400:
        return None

    m_name = re.search(r"第\s*\d+\s*季\s+(.+?)\s+公司代號", compact)
    if not m_name:
        m_name = re.search(r"(.+?證券投資信託基金)\s+公司代號", compact)
    if not m_name:
        return None

    full_name = m_name.group(1).strip()
    m_co = re.search(r"公司代號[：:]\s*([A-Za-z0-9]+)", compact)
    m_issuer = re.search(r"公司名稱[：:]\s*(\S+)", compact)
    co_id = m_co.group(1).strip() if m_co else None
    issuer = m_issuer.group(1).strip() if m_issuer else None

    # 傘型基金先提取「之...」之後的子基金名稱，避免同名覆蓋
    sub_name = full_name.split("之", 1)[1] if "傘型" in full_name and "之" in full_name else full_name
    sub_clean = re.sub(r"\s*(?:ETF)?\s*證券投資信託基金$", "", sub_name).strip()
    norm_sub = _normalize_fund_name(sub_clean)

    fund_code = None
    canonical_label = sub_clean
    for norm_key, code, orig_label in FUND_NAME_MAPPING:
        if norm_sub == norm_key or (len(norm_key) >= 4 and norm_key in norm_sub):
            fund_code = code
            canonical_label = orig_label
            break

    return {
        "full_name": full_name,
        "fund_name": canonical_label,
        "sub_name": sub_clean,
        "fund_code": fund_code,
        "company_id": co_id,
        "issuer": issuer,
    }


def _flatten_columns(df: pd.DataFrame) -> pd.DataFrame:
    if isinstance(df.columns, pd.MultiIndex):
        df = df.copy()
        df.columns = [
            "".join(str(part).strip() for part in col if str(part) != "nan")
            for col in df.columns
        ]
    else:
        df = df.copy()
        df.columns = [str(col).strip() for col in df.columns]
    return df


def parse_individual_funds(html_content: str, year: int | None = None, season: int | None = None) -> list:
    """解析 HTML 回應，提取全部投信之基金持股並避免傘型基金檔名覆蓋"""
    soup = BeautifulSoup(html_content, "html.parser")
    fund_sections = []
    written_files = set()
    current_meta = None

    for table in soup.find_all("table"):
        table_text = table.get_text()

        # 遇到新的基金標題區塊時一律先重置狀態
        if ("公司代號：" in table_text or "公司代號:" in table_text) and "證券投資信託基金" in table_text:
            meta = _extract_header_meta(table_text)
            current_meta = meta
            if meta:
                if meta["fund_code"]:
                    logger.info(
                        "Found mapped fund: %s (%s, issuer=%s)",
                        meta["fund_name"], meta["fund_code"], meta["issuer"],
                    )
                else:
                    logger.info(
                        "Found unmapped fund: %s (co_id=%s, issuer=%s)",
                        meta["sub_name"], meta["company_id"], meta["issuer"],
                    )
            continue

        # 檢查是否為持股明細表格
        if current_meta and "股票代號" in table_text and "持股比率" in table_text:
            try:
                df_list = pd.read_html(StringIO(str(table)))
                for raw_df in df_list:
                    df = _flatten_columns(raw_df)
                    if "股票代號" not in df.columns or "股票名稱" not in df.columns:
                        continue

                    df = df.dropna(subset=["股票代號", "股票名稱"])
                    codes = df["股票代號"].astype(str).str.strip()
                    names = df["股票名稱"].astype(str).str.strip()

                    valid_mask = (
                        codes.ne("")
                        & names.ne("")
                        & ~codes.str.lower().eq("nan")
                        & ~names.str.lower().eq("nan")
                        & ~codes.str.contains("小計|總計", na=False)
                    )
                    fund_data = dict(zip(codes[valid_mask], names[valid_mask]))

                    if not fund_data:
                        logger.warning("Skipping empty holdings table for %s", current_meta["fund_name"])
                        current_meta = None
                        break

                    if current_meta["fund_code"]:
                        filename = f"fund_{current_meta['fund_code']}.json"
                    else:
                        safe_name = re.sub(r"[^\w\s-]", "", current_meta["sub_name"]).replace(" ", "_")
                        if current_meta["company_id"]:
                            filename = f"fund_{safe_name}_{current_meta['company_id']}.json"
                        else:
                            filename = f"fund_{safe_name}.json"

                    if filename in written_files:
                        stem = filename.removesuffix(".json")
                        suffix = 2
                        while f"{stem}_{suffix}.json" in written_files:
                            suffix += 1
                        logger.warning(
                            "Filename collision detected for %s; saving as %s_%d.json",
                            filename, stem, suffix,
                        )
                        filename = f"{stem}_{suffix}.json"

                    written_files.add(filename)
                    save_path = DATA_DIR / filename
                    _atomic_write_json(save_path, fund_data)

                    entry = {
                        "fund_name": current_meta["fund_name"],
                        "full_name": current_meta["full_name"],
                        "fund_code": current_meta["fund_code"],
                        "company_id": current_meta["company_id"],
                        "issuer": current_meta["issuer"],
                        "holdings_count": len(fund_data),
                        "file": filename,
                    }
                    if year is not None and season is not None:
                        entry["year"] = year
                        entry["season"] = season
                    fund_sections.append(entry)
                    current_meta = None
                    break
            except Exception as exc:
                logger.warning("Failed to parse table for %s: %s", current_meta["fund_name"], exc)

    return fund_sections


def archive_quarterly_snapshot(year: int, season: int, fund_sections: list) -> bool:
    """每季僅封存一次完整 MOPS 基金持股快照至 history/quarterly/{year}Q{season}/（冪等）"""
    target_dir = HISTORY_DIR / "quarterly" / f"{year}Q{season}"
    summary_dst = target_dir / "funds_summary.json"
    if summary_dst.is_file():
        logger.info("Quarterly snapshot %s already exists; skipping archive", target_dir)
        return False

    target_dir.mkdir(parents=True, exist_ok=True)
    copied = 0
    for section in fund_sections:
        filename = section["file"]
        src = DATA_DIR / filename
        if src.is_file():
            shutil.copy2(src, target_dir / filename)
            copied += 1
    _atomic_write_json(summary_dst, fund_sections)
    logger.info("Archived quarterly snapshot %dQ%d (%d files) to %s", year, season, copied, target_dir)
    return True


def get_all_fund_holdings(year: int, season: int) -> list:
    """獲取 MOPS 所有台股 ETF 的季度持股資料並分別儲存"""
    url = "https://mopsov.twse.com.tw/mops/web/ajax_t78sb04"

    payload = {
        "encodeURIComponent": "1",
        "step": "1",
        "firstin": "1",
        "off": "1",
        "keyword4": "",
        "code1": "",
        "TYPEK2": "",
        "checkbtn": "",
        "queryName": "co_id",
        "inpuType": "co_id",
        "TYPEK": "all",
        "isnew": "false",
        "co_id": "",
        "year": str(year),
        "season": f"{season:02d}",
        "type": "05",
    }

    headers = {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36",
        "Referer": "https://mopsov.twse.com.tw/mops/web/t78sb35_new",
        "Content-Type": "application/x-www-form-urlencoded",
    }

    logger.info("Requesting MOPS holdings: ROC year=%d, season=%02d", year, season)
    session = _build_session()
    response = session.post(url, data=payload, headers=headers, timeout=30)
    response.raise_for_status()
    if not response.encoding or response.encoding.lower() == "iso-8859-1":
        response.encoding = response.apparent_encoding or "utf-8"

    logger.info("Response status=%d length=%d chars", response.status_code, len(response.text))
    fund_sections = parse_individual_funds(response.text, year=year, season=season)

    if not fund_sections:
        raise RuntimeError(f"No fund holdings parsed for ROC year={year}, season={season:02d}")

    summary_path = DATA_DIR / "funds_summary.json"
    _atomic_write_json(summary_path, fund_sections)
    mapped_count = sum(1 for item in fund_sections if item["fund_code"])
    logger.info(
        "Saved summary (%d funds, %d mapped with ticker) to %s",
        len(fund_sections), mapped_count, summary_path,
    )
    archive_quarterly_snapshot(year, season, fund_sections)
    return fund_sections


def compute_latest_roc_quarter(now: datetime | None = None) -> tuple[int, int]:
    """依台北時間自動計算最新已公布之民國年度與季度（延遲一季公布）"""
    dt = now.astimezone(TAIPEI_TZ) if now else datetime.now(TAIPEI_TZ)
    roc_year = dt.year - 1911
    if dt.month <= 3:
        return roc_year - 1, 4
    if dt.month <= 6:
        return roc_year, 1
    if dt.month <= 9:
        return roc_year, 2
    return roc_year, 3


if __name__ == "__main__":
    roc_year, season = compute_latest_roc_quarter()
    logger.info("Auto-detected: ROC %d Q%d (%d Q%d)", roc_year, season, roc_year + 1911, season)
    try:
        funds = get_all_fund_holdings(year=roc_year, season=season)
        logger.info("Done. Processed %d funds.", len(funds))
    except Exception as exc:
        logger.error("MOPS crawler failed: %s", exc)
        sys.exit(1)
