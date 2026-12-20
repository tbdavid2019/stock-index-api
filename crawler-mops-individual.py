"""
解析 MOPS 基金持股回應，將每個基金的持股分別儲存
"""
from datetime import datetime
from io import StringIO
import json
import logging
import os
from pathlib import Path
import re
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

# 設定資料目錄（以專案根目錄為基準，可透過 DATA_DIR 環境變數覆寫）
BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = Path(os.getenv("DATA_DIR", BASE_DIR / "data")).resolve()
DATA_DIR.mkdir(parents=True, exist_ok=True)

TAIPEI_TZ = ZoneInfo("Asia/Taipei")

# 基金名稱關鍵字到股票代碼的映射（同時涵蓋「台」與「臺」）
FUND_NAME_MAPPING = {
    "元大台灣卓越50": "0050",
    "元大臺灣卓越50": "0050",
    "元大台灣中型100": "0100",
    "元大臺灣中型100": "0100",
    "元大MSCI台灣": "006203",
    "元大MSCI臺灣": "006203",
    "元大台灣高股息低波動": "00713",
    "元大臺灣高股息低波動": "00713",
    "元大台灣高股息": "0056",
    "元大臺灣高股息": "0056",
    "元大台灣ESG永續": "00850",
    "元大臺灣ESG永續": "00850",
    "元大台灣價值高息": "00940",
    "元大臺灣價值高息": "00940",
}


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


def _extract_company_id(text: str):
    """從標題區塊提取 MOPS 基金公司代號（例如 A00005）"""
    match = re.search(r"公司代號[：:]\s*([A-Za-z0-9]+)", text)
    return match.group(1).strip() if match else None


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


def parse_individual_funds(html_content: str) -> list:
    """解析 HTML 回應，提取每個基金的持股資料並避免傘型基金檔名覆蓋"""
    soup = BeautifulSoup(html_content, "html.parser")
    fund_sections = []
    written_files = set()

    current_fund = None
    current_fund_code = None
    current_co_id = None

    for table in soup.find_all("table"):
        table_text = table.get_text()

        # 遇到新的基金標題區塊時一律先重置狀態，避免誤歸屬至前一個基金
        if "公司代號：" in table_text or "公司代號:" in table_text:
            if "證券投資信託基金" in table_text:
                current_fund = None
                current_fund_code = None
                current_co_id = _extract_company_id(table_text)

                for line in table_text.strip().splitlines():
                    if "證券投資信託基金" not in line:
                        continue
                    for fund_name, code in FUND_NAME_MAPPING.items():
                        if fund_name in line:
                            current_fund = fund_name
                            current_fund_code = code
                            logger.info("Found mapped fund: %s (%s, co_id=%s)", current_fund, current_fund_code, current_co_id)
                            break
                    if not current_fund:
                        match = re.search(r"元大(.+?)證券投資信託基金", line)
                        if match:
                            current_fund = match.group(1).strip()
                            logger.info("Found unmapped fund: %s (co_id=%s)", current_fund, current_co_id)
                    if current_fund:
                        break
                continue

        # 檢查是否為持股明細表格
        if current_fund and "股票代號" in table_text and "持股比率" in table_text:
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
                        logger.warning("Skipping empty holdings table for %s", current_fund)
                        current_fund = None
                        current_fund_code = None
                        current_co_id = None
                        break

                    if current_fund_code:
                        filename = f"fund_{current_fund_code}.json"
                    else:
                        safe_name = re.sub(r"[^\w\s-]", "", current_fund).replace(" ", "_")
                        if current_co_id:
                            filename = f"fund_{safe_name}_{current_co_id}.json"
                        else:
                            filename = f"fund_{safe_name}.json"

                    # 若同一批次執行中仍發生檔名碰撞，加上序號防止靜默覆蓋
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
                    logger.info("Saved %s: %d holdings -> %s", current_fund, len(fund_data), filename)

                    fund_sections.append({
                        "fund_name": current_fund,
                        "fund_code": current_fund_code,
                        "company_id": current_co_id,
                        "holdings_count": len(fund_data),
                        "file": filename,
                    })

                    current_fund = None
                    current_fund_code = None
                    current_co_id = None
                    break
            except Exception as exc:
                logger.warning("Failed to parse table for %s: %s", current_fund, exc)

    return fund_sections


def get_all_fund_holdings(year: int, season: int) -> list:
    """獲取所有基金的持股資料並分別儲存"""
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
    fund_sections = parse_individual_funds(response.text)

    if not fund_sections:
        raise RuntimeError(f"No fund holdings parsed for ROC year={year}, season={season:02d}")

    summary_path = DATA_DIR / "funds_summary.json"
    _atomic_write_json(summary_path, fund_sections)
    logger.info("Saved summary (%d funds) to %s", len(fund_sections), summary_path)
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
