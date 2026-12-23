from datetime import datetime
import json
import logging
import os
from pathlib import Path
import re
import tempfile
from zoneinfo import ZoneInfo
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from bs4 import BeautifulSoup

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger(__name__)

# 創建數據目錄（以專案根目錄為基準，可透過 DATA_DIR / HISTORY_DIR 環境變數覆寫）
BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = Path(os.getenv("DATA_DIR", BASE_DIR / "data")).resolve()
DATA_DIR.mkdir(parents=True, exist_ok=True)
HISTORY_DIR = Path(os.getenv("HISTORY_DIR", BASE_DIR / "history")).resolve()
TAIPEI_TZ = ZoneInfo("Asia/Taipei")

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    )
}

# Wikimedia 政策要求使用可識別的 User-Agent，避免回傳 HTTP 429
WIKI_HEADERS = {
    "User-Agent": "stock-index-api/1.3 (https://github.com/tbdavid2019/stock-index-api)"
}

EU_EXCHANGE_SUFFIXES = (
    ".DE", ".PA", ".AS", ".MI", ".MC", ".SW", ".VI",
    ".ST", ".CO", ".HE", ".OL", ".BR", ".LS", ".IR",
)

US_MIN_COUNTS = {
    "sp500": 480,
    "nasdaq100": 90,
    "dowjones": 28,
}


def build_session() -> requests.Session:
    """建立具備自動重試與退避機制的 HTTP Session"""
    session = requests.Session()
    retry = Retry(
        total=3,
        backoff_factor=1.0,
        status_forcelist=[429, 500, 502, 503, 504],
        allowed_methods=["GET"],
    )
    adapter = HTTPAdapter(max_retries=retry)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    session.headers.update(DEFAULT_HEADERS)
    return session


SESSION = build_session()

# 創新科技與太空先鋒股（Frontier Tickers）
FRONTIER_US_STOCKS = {
    "SPCX": "SpaceX (SPCX)",
    "DXYZ": "Destiny Tech100 / SpaceX (DXYZ)",
    "ASTS": "AST SpaceMobile (ASTS)",
    "RKLB": "Rocket Lab (RKLB)",
    "CRWV": "CoreWeave (CRWV)",
    "FN": "Fabrinet (FN)",
    "CLS": "Celestica (CLS)",
}

# 費城半導體 30 檔龍頭清單 (SOX)
FALLBACK_SOX = {
    "NVDA": "NVIDIA Corporation",
    "TSM": "Taiwan Semiconductor Manufacturing Co. (ADR)",
    "AVGO": "Broadcom Inc.",
    "AMD": "Advanced Micro Devices, Inc.",
    "QCOM": "Qualcomm Incorporated",
    "INTC": "Intel Corporation",
    "TXN": "Texas Instruments Incorporated",
    "MU": "Micron Technology, Inc.",
    "AMAT": "Applied Materials, Inc.",
    "LRCX": "Lam Research Corporation",
    "ASML": "ASML Holding N.V. (ADR)",
    "ADI": "Analog Devices, Inc.",
    "KLAC": "KLA Corporation",
    "MRVL": "Marvell Technology, Inc.",
    "NXPI": "NXP Semiconductors N.V.",
    "MCHP": "Microchip Technology Incorporated",
    "ON": "ON Semiconductor Corporation",
    "MPWR": "Monolithic Power Systems, Inc.",
    "TER": "Teradyne, Inc.",
    "QRVO": "Qorvo, Inc.",
    "SWKS": "Skyworks Solutions, Inc.",
    "WDC": "Western Digital Corporation",
    "ENTG": "Entegris, Inc.",
    "ARM": "Arm Holdings plc",
    "SNPS": "Synopsys, Inc.",
    "CDNS": "Cadence Design Systems, Inc.",
    "GFS": "GlobalFoundries Inc.",
    "CRUS": "Cirrus Logic, Inc.",
    "MTSI": "MACOM Technology Solutions Holdings",
    "RMBS": "Rambus Inc."
}

# 恒生科技指數 30 檔成分股 (HSTECH)
FALLBACK_HSTECH = {
    "0700.HK": "Tencent (騰訊控股)",
    "9988.HK": "Alibaba (阿里巴巴-W)",
    "3690.HK": "Meituan (美團-W)",
    "1810.HK": "Xiaomi (小米集團-W)",
    "9888.HK": "Baidu (百度集團-SW)",
    "0981.HK": "SMIC (中芯國際)",
    "1024.HK": "Kuaishou (快手-W)",
    "9999.HK": "NetEase (網易-S)",
    "2015.HK": "Li Auto (理想汽車-W)",
    "9618.HK": "JD.com (京東集團-SW)",
    "0285.HK": "BYD Electronic (比亞迪電子)",
    "0241.HK": "Alibaba Health (阿里健康)",
    "0268.HK": "Kingdee (金蝶國際)",
    "0772.HK": "China Literature (閱文集團)",
    "1347.HK": "Hua Hong (華虹半導體)",
    "2013.HK": "Weimob (微盟集團)",
    "0992.HK": "Lenovo (聯想集團)",
    "2382.HK": "Sunny Optical (舜宇光學科技)",
    "3888.HK": "Kingsoft (金山軟件)",
    "6618.HK": "JD Health (京東健康)",
    "9866.HK": "NIO (蔚來-SW)",
    "9868.HK": "XPeng (小鵬汽車-W)",
    "9626.HK": "Bilibili (嗶哩嗶哩-W)",
    "6690.HK": "Haier Smart Home (海爾智家)",
    "0763.HK": "ZTE (中興通訊)",
    "0522.HK": "ASMPT (ASMPT Limited)",
    "1797.HK": "East Buy (東方甄選)",
    "2858.HK": "Yixin (易鑫集團)",
    "0020.HK": "SenseTime (商湯-W)",
    "6060.HK": "ZhongAn Online (眾安在綫)"
}

# 國泰永續高股息 (00878)
FALLBACK_TW00878 = {
    "2357": "華碩", "2382": "廣達", "3231": "緯創", "2301": "光寶科", "2891": "中信金",
    "2886": "兆豐金", "2882": "國泰金", "2881": "富邦金", "2454": "聯發科", "2303": "聯電",
    "2884": "玉山金", "2890": "永豐金", "2892": "第一金", "2880": "華南金", "5880": "合庫金",
    "2409": "友達", "3481": "群創", "2379": "瑞昱", "3711": "日月光投控", "2308": "台達電",
    "2603": "長榮", "2609": "陽明", "2615": "萬海", "1101": "台泥", "1102": "亞泥",
    "1216": "統一", "1301": "台塑", "1303": "南亞", "2002": "中鋼", "2105": "正新"
}

# 群益台灣精選高息 (00919)
FALLBACK_TW00919 = {
    "2603": "長榮", "2382": "廣達", "2454": "聯發科", "2609": "陽明", "3231": "緯創",
    "2303": "聯電", "2891": "中信金", "2615": "萬海", "2357": "華碩", "2449": "京元電子",
    "3711": "日月光投控", "6176": "瑞儀", "5347": "世界", "2886": "兆豐金", "2890": "永豐金",
    "2884": "玉山金", "2881": "富邦金", "2882": "國泰金", "3034": "聯詠", "2379": "瑞昱",
    "2885": "元大金", "2880": "華南金", "5880": "合庫金", "2887": "台新新光金", "2892": "第一金",
    "2301": "光寶科", "5483": "中美晶", "4958": "臻鼎-KY", "6239": "力成", "1504": "東元"
}

# 復華台灣科技優息 (00929)
FALLBACK_TW00929 = {
    "2454": "聯發科", "3034": "聯詠", "2303": "聯電", "2382": "廣達", "3711": "日月光投控",
    "2379": "瑞昱", "3231": "緯創", "2301": "光寶科", "6239": "力成", "2449": "京元電子",
    "2357": "華碩", "5347": "世界", "6176": "瑞儀", "3037": "欣興", "2344": "華邦電",
    "2408": "南亞科", "3045": "台灣大", "4904": "遠傳", "2458": "義隆", "5483": "中美晶",
    "6269": "台郡", "8299": "群聯", "6121": "新普", "2347": "聯強", "6669": "緯穎",
    "3529": "力旺", "3264": "欣銓", "3005": "神基", "6278": "台表科", "2385": "群光",
    "3702": "大聯大", "2474": "可成", "2412": "中華電", "5469": "瀚宇博", "3014": "聯陽",
    "6414": "樺漢", "3596": "智易", "3036": "文曄", "2353": "宏碁", "2324": "仁寶"
}

# 櫃買富櫃50 (TPEX50)
FALLBACK_TPEX50 = {
    "6488": "環球晶", "8299": "群聯", "3293": "鈊象", "3105": "穩懋", "3529": "力旺",
    "6510": "精測", "5483": "中美晶", "8069": "元太", "5347": "世界", "4966": "譜瑞-KY",
    "6770": "力積電", "3264": "欣銓", "6121": "新普", "6274": "台燿", "3131": "弘塑",
    "3587": "閎康", "6223": "旺矽", "3680": "家登", "8358": "金居", "6138": "茂達",
    "8938": "明安", "4147": "中裕", "6446": "藥華藥", "6472": "保瑞", "1795": "美時",
    "4743": "合一", "6547": "高端疫苗", "4105": "東洋", "4128": "中天", "3081": "聯亞",
    "4979": "華星光", "3455": "由田", "5425": "台半", "8086": "宏捷科", "3374": "精材",
    "6188": "廣明", "5289": "宜鼎", "3691": "碩禾", "6147": "頎邦", "5457": "宣德",
    "3218": "大學光", "8454": "富邦媒", "6182": "合晶", "5371": "中光電", "3211": "順達",
    "5274": "信驊", "6533": "晶心科", "6683": "創鑫工程", "6768": "志強-KY", "7769": "鴻勁"
}

# 完整 225 檔東京證交所日經 225 內嵌備援清單
FALLBACK_NIKKEI225 = {
    "1332.T": "Nissui", "1605.T": "Inpex", "1721.T": "Comsys Holdings", "1801.T": "Taisei",
    "1802.T": "Obayashi Corp.", "1803.T": "Shimizu", "1808.T": "Haseko Corp.", "1812.T": "Kajima",
    "1925.T": "Daiwa House Industry", "1928.T": "Sekisui House", "1963.T": "JGC Corporation",
    "2002.T": "Nisshin Seifun Group", "2269.T": "Meiji Holdings", "2282.T": "NH Foods",
    "2413.T": "M3", "2432.T": "Dena", "2501.T": "Sapporo Holdings", "2502.T": "Asahi Group Holdings",
    "2503.T": "Kirin Holdings", "2768.T": "Sojitz", "2801.T": "Kikkoman", "2802.T": "Ajinomoto",
    "285A.T": "Kioxia Holdings", "2871.T": "Nichirei", "2914.T": "Japan Tobacco",
    "3086.T": "J. Front Retailing", "3092.T": "ZOZO", "3099.T": "Isetan Mitsukoshi Holdings",
    "3289.T": "Tokyu Land", "3382.T": "Seven & I Holdings Co.", "3401.T": "Teijin",
    "3402.T": "Toray Industries", "3405.T": "Kuraray", "3407.T": "Asahi Kasei",
    "3436.T": "SUMCO", "3659.T": "Nexon", "3697.T": "SHIFT Inc.", "3861.T": "Oji Holdings Corporation",
    "4004.T": "Resonac", "4005.T": "Sumitomo Chemical", "4021.T": "Nissan Chemical Industries",
    "4042.T": "Tosoh", "4043.T": "Tokuyama Corporation", "4061.T": "Denka", "4063.T": "Shin-Etsu Chemical",
    "4151.T": "Kyowa Hakko Kirin", "4183.T": "Mitsui Chemicals", "4188.T": "Mitsubishi Chemical Holdings",
    "4208.T": "Ube Industries", "4307.T": "Nomura Research Institute", "4324.T": "Dentsu",
    "4385.T": "Mercari", "4452.T": "Kao Corp.", "4502.T": "Takeda Pharmaceutical Company",
    "4503.T": "Astellas Pharma", "4506.T": "Sumitomo Dainippon Pharma", "4507.T": "Shionogi",
    "4519.T": "Chugai Pharmaceutical", "4523.T": "Eisai Co.", "4543.T": "Terumo",
    "4568.T": "Daiichi Sankyo", "4578.T": "Otsuka Holdings", "4661.T": "Oriental Land",
    "4689.T": "LY Corporation", "4704.T": "Trend Micro", "4751.T": "CyberAgent",
    "4755.T": "Rakuten", "4901.T": "Fujifilm Holdings", "4902.T": "Konica Minolta Holdings",
    "4911.T": "Shiseido", "5019.T": "Idemitsu Kosan", "5020.T": "Eneos Holdings",
    "5101.T": "Yokohama Rubber", "5108.T": "Bridgestone", "5201.T": "AGC Inc.",
    "5214.T": "Nippon Electric Glass", "5233.T": "Taiheiyo Cement", "5301.T": "Tokai Carbon",
    "5332.T": "Toto Ltd.", "5333.T": "NGK Insulators", "5401.T": "Nippon Steel",
    "5406.T": "Kobe Steel", "5411.T": "JFE Holdings", "543A.T": "Archion",
    "5631.T": "Japan Steel Works", "5706.T": "Mitsui Mining & Smelting", "5711.T": "Mitsubishi Materials",
    "5713.T": "Sumitomo Metal Mining", "5714.T": "Dowa Holdings", "5801.T": "Furukawa Electric",
    "5802.T": "Sumitomo Electric Industries", "5803.T": "Fujikura", "5831.T": "Shizuoka Financial Group",
    "6098.T": "Recruit Holdings", "6103.T": "Okuma Holdings", "6113.T": "Amada Co. Ltd.",
    "6146.T": "Disco Corporation", "6178.T": "Japan Post Holdings", "6273.T": "SMC Corporation",
    "6301.T": "Komatsu", "6302.T": "Sumitomo Heavy Industries", "6305.T": "Hitachi Construction Machinery",
    "6326.T": "Kubota", "6361.T": "Ebara", "6367.T": "Daikin Industries",
    "6471.T": "NSK Ltd.", "6472.T": "NTN", "6473.T": "JTEKT", "6479.T": "MinebeaMitsumi",
    "6501.T": "Hitachi", "6503.T": "Mitsubishi Electric", "6504.T": "Fuji Electric",
    "6506.T": "Yaskawa Electric Corporation", "6526.T": "Socionext", "6532.T": "Baycurrent",
    "6594.T": "Nidec", "6645.T": "Omron", "6701.T": "NEC", "6702.T": "Fujitsu",
    "6723.T": "Renesas Electronics", "6724.T": "Seiko Epson", "6752.T": "Panasonic",
    "6753.T": "Sharp Corporation", "6758.T": "Sony", "6762.T": "TDK", "6770.T": "Alps Alpine",
    "6841.T": "Yokogawa Electric", "6857.T": "Advantest", "6861.T": "Keyence", "6902.T": "Denso",
    "6920.T": "Lasertec", "6954.T": "FANUC", "6963.T": "Rohm", "6971.T": "Kyocera",
    "6976.T": "Taiyo Yuden", "6981.T": "Murata Manufacturing", "6988.T": "Nitto Denko",
    "7004.T": "Kanadevia", "7011.T": "Mitsubishi Heavy Industries", "7012.T": "Kawasaki Heavy Industries",
    "7013.T": "IHI", "7186.T": "Yokohama Financial Group", "7201.T": "Nissan",
    "7202.T": "Isuzu Motors", "7203.T": "Toyota Motor", "7211.T": "Mitsubishi Motors",
    "7261.T": "Mazda Motor", "7267.T": "Honda Motor", "7269.T": "Suzuki Motor",
    "7270.T": "Subaru", "7272.T": "Yamaha Motor Company", "7453.T": "Muji",
    "7532.T": "Pan Pacific International Holdings", "7731.T": "Nikon", "7733.T": "Olympus",
    "7735.T": "SCREEN Holdings", "7741.T": "Hoya Corporation", "7751.T": "Canon Inc.",
    "7752.T": "Ricoh", "7832.T": "Bandai Namco Holdings", "7911.T": "Toppan Printing",
    "7912.T": "Dai Nippon Printing", "7951.T": "Yamaha Corporation", "7974.T": "Nintendo",
    "8001.T": "Itochu", "8002.T": "Marubeni", "8015.T": "Toyota Tsusho", "8031.T": "Mitsui & Co.",
    "8035.T": "Tokyo Electron", "8053.T": "Sumitomo", "8058.T": "Mitsubishi",
    "8233.T": "Takashimaya", "8252.T": "Marui Group", "8253.T": "Credit Saison", "8267.T": "Aeon",
    "8304.T": "Aozora Bank", "8306.T": "Mitsubishi UFJ Financial Group", "8308.T": "Resona Holdings",
    "8309.T": "Sumitomo Mitsui Trust Holdings", "8316.T": "Sumitomo Mitsui Financial Group",
    "8331.T": "Chiba Bank", "8354.T": "Fukuoka Financial Group", "8411.T": "Mizuho Financial Group",
    "8591.T": "Orix", "8601.T": "Daiwa Securities Group", "8604.T": "Nomura Holdings",
    "8630.T": "Sompo Holdings", "8697.T": "Japan Exchange Group", "8725.T": "MS&AD Insurance Group",
    "8750.T": "Dai-ichi Life", "8766.T": "Tokio Marine Holdings", "8795.T": "T&D Holdings",
    "8801.T": "Mitsui Fudosan", "8802.T": "Mitsubishi Estate", "8804.T": "Tokyo Tatemono",
    "8830.T": "Sumitomo Realty & Development", "9001.T": "Tobu Railway", "9005.T": "Tokyu",
    "9007.T": "Odakyu Electric Railway", "9008.T": "Keio", "9009.T": "Keisei Electric Railway",
    "9020.T": "East Japan Railway Company", "9021.T": "West Japan Railway Company",
    "9022.T": "Central Japan Railway Company", "9064.T": "Yamato Holdings", "9101.T": "Nippon Yusen",
    "9104.T": "Mitsui O.S.K. Lines", "9107.T": "Kawasaki Kisen Kaisha", "9147.T": "Nippon Express Holdings",
    "9201.T": "Japan Airlines", "9202.T": "ANA Holdings", "9432.T": "Nippon Telegraph & Telephone",
    "9433.T": "KDDI", "9434.T": "SoftBank", "9501.T": "Tokyo Electric Power Company",
    "9502.T": "Chubu Electric Power", "9503.T": "Kansai Electric Power", "9531.T": "Tokyo Gas",
    "9532.T": "Osaka Gas", "9602.T": "Toho", "9735.T": "Secom", "9766.T": "Konami",
    "9843.T": "Nitori", "9983.T": "Fast Retailing", "9984.T": "SoftBank Group"
}


def load_cached_json(filename: str) -> dict:
    """安全讀取本地快取 JSON 檔案，損毀或格式錯誤時回傳空字典"""
    filepath = DATA_DIR / filename
    if not filepath.exists():
        return {}
    try:
        with open(filepath, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            logger.warning("Cached file %s is not a JSON object", filepath)
            return {}
        return data
    except (OSError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        logger.warning("Failed to read cached file %s: %s", filepath, exc)
        return {}


def record_index_change(index_name: str, old_data: dict, new_data: dict) -> bool:
    """比對前後快照，僅在有新增／剔除／更名時追加一筆 JSONL 至 history/changes.jsonl"""
    if not old_data or not new_data:
        return False

    old_keys = set(old_data.keys())
    new_keys = set(new_data.keys())
    added = {k: new_data[k] for k in sorted(new_keys - old_keys)}
    removed = {k: old_data[k] for k in sorted(old_keys - new_keys)}
    renamed = {
        k: {"from": old_data[k], "to": new_data[k]}
        for k in sorted(old_keys & new_keys)
        if old_data[k] != new_data[k]
    }

    if not added and not removed and not renamed:
        return False

    HISTORY_DIR.mkdir(parents=True, exist_ok=True)
    record = {
        "date": datetime.now(TAIPEI_TZ).strftime("%Y-%m-%d"),
        "index": index_name,
        "count": len(new_data),
        "added": added,
        "removed": removed,
        "renamed": renamed,
    }
    log_path = HISTORY_DIR / "changes.jsonl"
    with open(log_path, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")
    logger.info(
        "Recorded diff for %s in %s (+%d / -%d / ~%d)",
        index_name, log_path, len(added), len(removed), len(renamed),
    )
    return True


def save_stock_data(data: dict, filename: str, index_name: str | None = None) -> None:
    """以原子寫入 (temp file + os.replace) 保存數據到 JSON 檔案，並記錄變更日誌"""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    filepath = DATA_DIR / filename
    old_data = load_cached_json(filename) if index_name else {}

    fd, tmp_path = tempfile.mkstemp(prefix=f".{filename}.", suffix=".tmp", dir=DATA_DIR)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.write("\n")
        os.replace(tmp_path, filepath)
    except Exception:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)
        raise
    logger.info("Saved %d items to %s", len(data), filepath)

    if index_name:
        record_index_change(index_name, old_data, data)


def _fetch_wiki_table(
    name: str,
    url: str,
    cache_file: str,
    required_headers: tuple,
    min_count: int,
    row_parser,
) -> dict:
    """通用 Wikipedia wikitable 抓取函式，失敗或筆數不足時降級讀取本地快取"""
    logger.info("Fetching %s from %s", name, url)
    parsed = {}
    try:
        response = SESSION.get(url, headers=WIKI_HEADERS, timeout=15)
        response.raise_for_status()
        soup = BeautifulSoup(response.text, "html.parser")
        for table in soup.find_all("table", {"class": "wikitable"}):
            headers_text = [th.get_text(strip=True) for th in table.find_all("th")]
            if all(any(req in h for h in headers_text) for req in required_headers):
                for row in table.find_all("tr")[1:]:
                    tds = row.find_all("td")
                    item = row_parser(tds)
                    if item:
                        sym, company = item
                        parsed[sym] = company
                if len(parsed) >= min_count:
                    return parsed
        logger.warning(
            "%s scrape yielded only %d items (min=%d); falling back to cache",
            name, len(parsed), min_count,
        )
    except Exception as exc:
        logger.warning("%s scrape failed: %s; falling back to cache", name, exc)

    cached = load_cached_json(cache_file)
    if cached:
        logger.warning("Using cached %s (%d items)", cache_file, len(cached))
    return cached


def get_twse_taiex_data() -> dict:
    """抓取台灣證交所官方 OpenAPI 上市公司清單 (TAIEX / TWSE)"""
    url = "https://openapi.twse.com.tw/v1/opendata/t187ap03_L"
    logger.info("Fetching TAIEX from TWSE OpenAPI: %s", url)
    try:
        response = SESSION.get(url, timeout=15)
        response.raise_for_status()
        raw = response.json()
        result = {}
        for item in raw:
            code = (item.get("公司代號") or "").strip()
            name = (item.get("公司簡稱") or item.get("公司名稱") or "").strip()
            if code and name:
                result[code] = name
        if len(result) >= 900:
            return result
        logger.warning("TWSE OpenAPI returned only %d items (min=900); using cache", len(result))
    except Exception as exc:
        logger.warning("TWSE OpenAPI failed: %s; using cache", exc)
    return load_cached_json("taiex_data.json")


def get_tpex_otc_data() -> dict:
    """抓取櫃買中心官方 OpenAPI 上櫃公司清單 (TPEX / OTC)"""
    url = "https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap03_O"
    logger.info("Fetching TPEX from TPEx OpenAPI: %s", url)
    try:
        response = SESSION.get(url, timeout=15)
        response.raise_for_status()
        raw = response.json()
        result = {}
        for item in raw:
            code = (item.get("SecuritiesCompanyCode") or "").strip()
            name = (item.get("CompanyAbbreviation") or item.get("CompanyName") or "").strip()
            if code and name:
                result[code] = name
        if len(result) >= 700:
            return result
        logger.warning("TPEx OpenAPI returned only %d items (min=700); using cache", len(result))
    except Exception as exc:
        logger.warning("TPEx OpenAPI failed: %s; using cache", exc)
    return load_cached_json("tpex_data.json")


def get_nikkei225_data() -> dict:
    """抓取日經 225 指數成分股數據（含 Wikipedia 解析與內嵌完整備援）"""
    url = "https://en.wikipedia.org/wiki/Nikkei_225"
    logger.info("Fetching NIKKEI225 from %s", url)
    stock_dict = {}
    try:
        response = SESSION.get(url, headers=WIKI_HEADERS, timeout=15)
        response.raise_for_status()
        soup = BeautifulSoup(response.text, "html.parser")

        for a in soup.find_all("a", href=re.compile(r"topSearchStr=([0-9A-Za-z]{4})")):
            m = re.search(r"topSearchStr=([0-9A-Za-z]{4})", a["href"])
            if not m:
                continue
            code = m.group(1)
            li = a.find_parent("li")
            if li:
                first_a = li.find("a")
                name = first_a.get_text(strip=True) if first_a else ""
                ticker = f"{code}.T"
                if ticker and name:
                    stock_dict[ticker] = name

        if 220 <= len(stock_dict) <= 230:
            return stock_dict
        logger.warning(
            "Nikkei 225 scrape yielded %d items (expected 220-230); falling back to embedded list",
            len(stock_dict),
        )
    except Exception as exc:
        logger.warning("Nikkei 225 scrape failed: %s; falling back to embedded list", exc)

    return dict(FALLBACK_NIKKEI225)


def get_hsi_data() -> dict:
    """抓取香港恒生指數 (HSI) 成分股"""
    def _parse(tds):
        if len(tds) < 2:
            return None
        cell_text = tds[0].get_text(strip=True)
        m = re.match(r"^(?:SEHK:\s*)?(\d{1,5})\b", cell_text)
        if not m:
            m = re.search(r"\b(\d{1,5})\b", cell_text)
        if not m:
            return None
        name = tds[1].get_text(strip=True)
        if not name:
            return None
        return f"{m.group(1).lstrip('0').zfill(4)}.HK", name

    return _fetch_wiki_table(
        name="HSI",
        url="https://en.wikipedia.org/wiki/Hang_Seng_Index",
        cache_file="hsi_data.json",
        required_headers=("Ticker", "Name"),
        min_count=70,
        row_parser=_parse,
    )


def get_dax40_data() -> dict:
    """抓取德國法蘭克福 DAX 40 指數成分股"""
    def _parse(tds):
        if len(tds) < 3:
            return None
        ticker = tds[0].get_text(strip=True)
        comp = tds[2].get_text(strip=True)
        if not ticker or not comp:
            return None
        sym = ticker if ticker.endswith(EU_EXCHANGE_SUFFIXES) else f"{ticker}.DE"
        return sym, comp

    return _fetch_wiki_table(
        name="DAX40",
        url="https://en.wikipedia.org/wiki/DAX",
        cache_file="dax40_data.json",
        required_headers=("Ticker", "Company"),
        min_count=38,
        row_parser=_parse,
    )


def get_ftse100_data() -> dict:
    """抓取英國倫敦富時 100 指數成分股"""
    def _parse(tds):
        if len(tds) < 2:
            return None
        comp = tds[0].get_text(strip=True)
        ticker = tds[1].get_text(strip=True)
        if not ticker or not comp:
            return None
        sym = ticker if ticker.endswith(".L") else f"{ticker}.L"
        return sym, comp

    return _fetch_wiki_table(
        name="FTSE100",
        url="https://en.wikipedia.org/wiki/FTSE_100_Index",
        cache_file="ftse100_data.json",
        required_headers=("Ticker", "Company"),
        min_count=95,
        row_parser=_parse,
    )


def get_eurostoxx50_data() -> dict:
    """抓取歐洲藍籌 50 指數成分股 (EURO STOXX 50)"""
    def _parse(tds):
        if len(tds) < 3:
            return None
        ticker = tds[0].get_text(strip=True)
        comp = tds[2].get_text(strip=True)
        if not ticker or not comp:
            return None
        return ticker, comp

    return _fetch_wiki_table(
        name="EUROSTOXX50",
        url="https://en.wikipedia.org/wiki/EURO_STOXX_50",
        cache_file="eurostoxx50_data.json",
        required_headers=("Ticker", "Name"),
        min_count=48,
        row_parser=_parse,
    )


def get_us_slickcharts_data(index_key: str) -> dict:
    """從 Slickcharts 抓取標普500、那斯達克100、道瓊30"""
    urls = {
        "sp500": "https://www.slickcharts.com/sp500",
        "nasdaq100": "https://www.slickcharts.com/nasdaq100",
        "dowjones": "https://www.slickcharts.com/dowjones",
    }
    if index_key not in urls:
        return {}

    min_count = US_MIN_COUNTS[index_key]
    stock_dict = {}
    try:
        url = urls[index_key]
        logger.info("Fetching %s from %s", index_key.upper(), url)
        response = SESSION.get(url, timeout=30)
        response.raise_for_status()
        soup = BeautifulSoup(response.text, "html.parser")
        table = soup.find("table")
        if table:
            for row in table.find_all("tr")[1:]:
                cols = row.find_all("td")
                if len(cols) >= 3:
                    company_name = cols[1].get_text(strip=True)
                    symbol = cols[2].get_text(strip=True)
                    if symbol and company_name:
                        stock_dict[symbol] = company_name

        if len(stock_dict) >= min_count:
            if index_key == "sp500":
                for sym, name in FRONTIER_US_STOCKS.items():
                    stock_dict.setdefault(sym, name)
            return stock_dict

        logger.warning(
            "Slickcharts %s yielded only %d items (min=%d); falling back to cache",
            index_key.upper(), len(stock_dict), min_count,
        )
    except Exception as exc:
        logger.warning("Slickcharts %s fetch error: %s; falling back to cache", index_key.upper(), exc)

    local_data = load_cached_json(f"{index_key}_data.json")
    if local_data:
        logger.warning("Using cached %s_data.json (%d items)", index_key, len(local_data))
        if index_key == "sp500":
            for sym, name in FRONTIER_US_STOCKS.items():
                local_data.setdefault(sym, name)
    return local_data


def get_moneydj_etf_data(
    etf_code: str,
    cache_file: str,
    fallback_dict: dict,
    min_count: int = 20,
    mops_file: str | None = None,
) -> dict:
    """從 MoneyDJ 抓取台股 ETF 每日成分股（失敗依序降級至 MOPS 季報、本地快取、內嵌備援）"""
    url = f"https://www.moneydj.com/ETF/X/Basic/Basic0007B.xdjhtm?etfid={etf_code}.TW"
    logger.info("Fetching %s from MoneyDJ: %s", etf_code, url)
    stock_dict = {}
    try:
        response = SESSION.get(url, timeout=15)
        response.raise_for_status()
        response.encoding = "utf-8"
        soup = BeautifulSoup(response.text, "html.parser")
        for tr in soup.find_all("tr"):
            a = tr.find("a", href=re.compile(r"etfid=|Basic0004|tstock", re.I))
            if not a:
                continue
            href = a.get("href", "")
            m = re.search(r"([0-9]{4,6}[A-Za-z]?)\.TW", href)
            if not m or m.group(1).startswith("00"):
                continue
            code = m.group(1)
            label = a.get_text(strip=True)
            name = re.sub(r"\([^)]*\)$", "", label).strip()
            if code and name:
                stock_dict[code] = name
        if len(stock_dict) >= min_count:
            return stock_dict
        logger.warning(
            "MoneyDJ %s yielded only %d items (min=%d); falling back",
            etf_code, len(stock_dict), min_count,
        )
    except Exception as exc:
        logger.warning("MoneyDJ %s fetch failed: %s; falling back", etf_code, exc)

    if mops_file:
        mops_data = load_cached_json(mops_file)
        if len(mops_data) >= min_count:
            logger.warning("Using MOPS quarterly fallback %s (%d items) for %s", mops_file, len(mops_data), etf_code)
            return mops_data

    cached = load_cached_json(cache_file)
    if len(cached) >= min_count:
        logger.warning("Using cached %s (%d items)", cache_file, len(cached))
        return cached
    logger.warning("Using embedded fallback for %s (%d items)", etf_code, len(fallback_dict))
    return dict(fallback_dict)


def get_tpex50_data() -> dict:
    """從櫃買中心官方 OpenAPI 抓取富櫃 50 指數成分股 (TPEX50)"""
    url = "https://www.tpex.org.tw/openapi/v1/tpex50_constituents"
    logger.info("Fetching TPEX50 from TPEx OpenAPI: %s", url)
    try:
        response = SESSION.get(url, timeout=15)
        response.raise_for_status()
        raw = response.json()
        result = {}
        for item in raw:
            code = (item.get("SecuritiesCompanyCode") or "").strip()
            name = (item.get("CompanyName") or "").strip()
            if code and name:
                result[code] = name
        if len(result) >= 45:
            return result
        logger.warning("TPEX50 OpenAPI returned only %d items (min=45); falling back", len(result))
    except Exception as exc:
        logger.warning("TPEX50 OpenAPI failed: %s; falling back", exc)

    cached = load_cached_json("tpex50_data.json")
    if len(cached) >= 45:
        logger.warning("Using cached tpex50_data.json (%d items)", len(cached))
        return cached
    logger.warning("Using embedded fallback for TPEX50 (%d items)", len(FALLBACK_TPEX50))
    return dict(FALLBACK_TPEX50)


def get_sox_data() -> dict:
    """從 Wikipedia 抓取費城半導體指數成分股 (SOX)"""
    url = "https://en.wikipedia.org/wiki/PHLX_Semiconductor_Sector"
    logger.info("Fetching SOX from %s", url)
    stock_dict = {}
    try:
        response = SESSION.get(url, headers=WIKI_HEADERS, timeout=15)
        response.raise_for_status()
        soup = BeautifulSoup(response.text, "html.parser")
        for ul in soup.find_all("ul"):
            txt = ul.get_text(" ", strip=True)
            lis = ul.find_all("li")
            if "NVDA" in txt and "AMD" in txt and len(lis) >= 25:
                for li in lis:
                    line = re.sub(r"\s*,\s*", ", ", li.get_text(" ", strip=True))
                    line = re.sub(r"\s+", " ", line).strip()
                    m = re.match(r"^(.+?),\s*([A-Z0-9.-]{1,6})$", line)
                    if m:
                        stock_dict[m.group(2)] = m.group(1).strip()
                break
        if 25 <= len(stock_dict) <= 35:
            return stock_dict
        logger.warning("SOX scrape yielded %d items (expected 25-35); falling back", len(stock_dict))
    except Exception as exc:
        logger.warning("SOX scrape failed: %s; falling back", exc)

    cached = load_cached_json("sox_data.json")
    if len(cached) >= 25:
        logger.warning("Using cached sox_data.json (%d items)", len(cached))
        return cached
    logger.warning("Using embedded fallback for SOX (%d items)", len(FALLBACK_SOX))
    return dict(FALLBACK_SOX)


def get_hstech_data() -> dict:
    """從中文維基百科抓取恒生科技指數成分股 (HSTECH)"""
    url = "https://zh.wikipedia.org/wiki/%E6%81%92%E7%94%9F%E7%A7%91%E6%8A%80%E6%8C%87%E6%95%B8"
    logger.info("Fetching HSTECH from %s", url)
    stock_dict = {}
    try:
        response = SESSION.get(url, headers=WIKI_HEADERS, timeout=15)
        response.raise_for_status()
        soup = BeautifulSoup(response.text, "html.parser")
        for tbl in soup.find_all("table", {"class": "multicol"}):
            txt = tbl.get_text(" ", strip=True)
            if "00700" in txt and "09988" in txt:
                for li in tbl.find_all("li"):
                    line = li.get_text(" ", strip=True)
                    m = re.match(r"^(\d{4,5})\s+(.+)$", line)
                    if m:
                        code = f"{m.group(1).lstrip('0').zfill(4)}.HK"
                        stock_dict[code] = m.group(2).strip()
                if not stock_dict:
                    for tr in tbl.find_all("tr"):
                        for m in re.finditer(r"(\d{5})\s+([^\d|]+)", tr.get_text(" ", strip=True)):
                            code = f"{m.group(1).lstrip('0').zfill(4)}.HK"
                            stock_dict[code] = m.group(2).strip()
                break
        if 25 <= len(stock_dict) <= 35:
            return stock_dict
        logger.warning("HSTECH scrape yielded %d items (expected 25-35); falling back", len(stock_dict))
    except Exception as exc:
        logger.warning("HSTECH scrape failed: %s; falling back", exc)

    cached = load_cached_json("hstech_data.json")
    if len(cached) >= 25:
        logger.warning("Using cached hstech_data.json (%d items)", len(cached))
        return cached
    logger.warning("Using embedded fallback for HSTECH (%d items)", len(FALLBACK_HSTECH))
    return dict(FALLBACK_HSTECH)


def collect_all_indices() -> dict:
    """收集全球與台灣所有指數與市場數據"""
    results = {}

    # 1. 台灣大盤全市場 (TWSE / TPEx / TW_ALL)
    taiex = get_twse_taiex_data()
    if len(taiex) >= 900:
        save_stock_data(taiex, "taiex_data.json", index_name="TAIEX")
        results["TAIEX"] = len(taiex)
    else:
        logger.warning("Skipping TAIEX update (count=%d)", len(taiex))

    tpex = get_tpex_otc_data()
    if len(tpex) >= 700:
        save_stock_data(tpex, "tpex_data.json", index_name="TPEX")
        results["TPEX"] = len(tpex)
    else:
        logger.warning("Skipping TPEX update (count=%d)", len(tpex))

    # 必須同時具備上市與上櫃完整清單才覆寫 TW_ALL，避免半邊市場覆蓋
    if len(taiex) >= 900 and len(tpex) >= 700:
        twall = {**taiex, **tpex}
        save_stock_data(twall, "twall_data.json", index_name="TW_ALL")
        results["TW_ALL"] = len(twall)
    else:
        logger.warning("Skipping TW_ALL update because TAIEX or TPEX data is incomplete")

    # 2. 台灣熱門指數與全體 MOPS ETF（由 indices.json 單一來源驅動）
    manifest_path = BASE_DIR / "indices.json"
    tw_mops_sources = []
    if manifest_path.is_file():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            for entry in manifest.get("markets", {}).get("TW", []):
                mops_file = entry.get("mops_file")
                if mops_file:
                    tw_mops_sources.append((entry["canonical"], entry["filename"], (mops_file,)))
        except (OSError, json.JSONDecodeError) as exc:
            logger.warning("Failed to read indices.json for MOPS sources: %s", exc)

    if not tw_mops_sources:
        tw_mops_sources = [
            ("0050", "tw0050_data.json", ("fund_0050.json",)),
            ("0100", "tw0100_data.json", ("fund_0100.json",)),
            ("0056", "tw0056_data.json", ("fund_0056.json",)),
            ("00713", "tw00713_data.json", ("fund_00713.json",)),
            ("00850", "tw00850_data.json", ("fund_00850.json",)),
            ("00940", "tw00940_data.json", ("fund_00940.json",)),
        ]

    for canonical, target_file, src_candidates in tw_mops_sources:
        data = {}
        for src_fund in src_candidates:
            data = load_cached_json(src_fund)
            if data:
                break
        if not data:
            logger.warning("No MOPS source file found for %s (checked %s)", canonical, src_candidates)
            continue
        save_stock_data(data, target_file, index_name=canonical)
        results[canonical] = len(data)

    for canonical, target_file, fallback_dict, min_count, mops_fb in (
        ("00878", "tw00878_data.json", FALLBACK_TW00878, 25, "fund_00878.json"),
        ("00919", "tw00919_data.json", FALLBACK_TW00919, 25, "fund_00919.json"),
        ("00929", "tw00929_data.json", FALLBACK_TW00929, 30, "fund_00929.json"),
    ):
        etf_data = get_moneydj_etf_data(
            canonical, target_file, fallback_dict, min_count=min_count, mops_file=mops_fb,
        )
        if etf_data:
            save_stock_data(etf_data, target_file, index_name=canonical)
            results[canonical] = len(etf_data)

    tpex50_data = get_tpex50_data()
    if tpex50_data:
        save_stock_data(tpex50_data, "tpex50_data.json", index_name="TPEX50")
        results["TPEX50"] = len(tpex50_data)

    # 3. 美股 (SP500, NASDAQ100, DOWJONES, SOX)
    for k in ("sp500", "nasdaq100", "dowjones"):
        us_data = get_us_slickcharts_data(k)
        if us_data:
            save_stock_data(us_data, f"{k}_data.json", index_name=k.upper())
            results[k.upper()] = len(us_data)

    sox_data = get_sox_data()
    if sox_data:
        save_stock_data(sox_data, "sox_data.json", index_name="SOX")
        results["SOX"] = len(sox_data)

    # 4. 日股 (NIKKEI225)
    jp_data = get_nikkei225_data()
    if jp_data:
        save_stock_data(jp_data, "nikkei225_data.json", index_name="NIKKEI225")
        results["NIKKEI225"] = len(jp_data)

    # 5. 港股 (HSI, HSTECH)
    hsi_data = get_hsi_data()
    if hsi_data:
        save_stock_data(hsi_data, "hsi_data.json", index_name="HSI")
        results["HSI"] = len(hsi_data)

    hstech_data = get_hstech_data()
    if hstech_data:
        save_stock_data(hstech_data, "hstech_data.json", index_name="HSTECH")
        results["HSTECH"] = len(hstech_data)

    # 6. 歐股 (DAX40, FTSE100, EUROSTOXX50)
    for canonical, fn, fetcher in (
        ("DAX40", "dax40_data.json", get_dax40_data),
        ("FTSE100", "ftse100_data.json", get_ftse100_data),
        ("EUROSTOXX50", "eurostoxx50_data.json", get_eurostoxx50_data),
    ):
        eu_data = fetcher()
        if eu_data:
            save_stock_data(eu_data, fn, index_name=canonical)
            results[canonical] = len(eu_data)

    # 7. 跨資產 ETF / 期貨 / 外匯 (ETF, FUTURES, FX)
    for canonical, fn, cross_data in collect_cross_asset_universes():
        if cross_data:
            save_stock_data(cross_data, fn, index_name=canonical)
            results[canonical] = len(cross_data)

    return results


# ==============================================================================
# Cross-Asset Universes (ETF / Futures Continuous Contracts / FX)
# Uses canonical Yahoo Finance ticker symbols so all downstream engines can query
# OHLCV directly without symbol remapping.
# ==============================================================================

US_SECTOR_ETF_UNIVERSE = {
    "SPY": "SPDR S&P 500 ETF Trust (標普500大盤)",
    "VOO": "Vanguard S&P 500 ETF (標普500)",
    "VTI": "Vanguard Total Stock Market ETF (美國全市場)",
    "QQQ": "Invesco QQQ Trust (那斯達克100)",
    "DIA": "SPDR Dow Jones Industrial Average ETF (道瓊工業)",
    "IWM": "iShares Russell 2000 ETF (羅素2000小型股)",
    "SOXX": "iShares Semiconductor ETF (費城半導體)",
    "SMH": "VanEck Semiconductor ETF (半導體龍頭)",
    "XLK": "Technology Select Sector SPDR Fund (科技板塊)",
    "XLF": "Financial Select Sector SPDR Fund (金融板塊)",
    "XLE": "Energy Select Sector SPDR Fund (能源板塊)",
    "XLV": "Health Care Select Sector SPDR Fund (醫療保健)",
    "XLI": "Industrial Select Sector SPDR Fund (工業板塊)",
    "XLP": "Consumer Staples Select Sector SPDR Fund (必需消費)",
    "XLU": "Utilities Select Sector SPDR Fund (公用事業)",
    "XLY": "Consumer Discretionary Select Sector SPDR Fund (非必需消費)",
    "XLB": "Materials Select Sector SPDR Fund (原物料板塊)",
    "XLRE": "Real Estate Select Sector SPDR Fund (房地產板塊)",
    "XLC": "Communication Services Select Sector SPDR Fund (通訊服務)",
    "ARKK": "ARK Innovation ETF (破壞式創新)",
    "VT": "Vanguard Total World Stock ETF (全球股市)",
}

BOND_ETF_UNIVERSE = {
    "SGOV": "iShares 0-3 Month Treasury Bond ETF (美國0-3月超短債)",
    "BIL": "SPDR Bloomberg 1-3 Month T-Bill ETF (美國國庫券)",
    "SHY": "iShares 1-3 Year Treasury Bond ETF (美國1-3年短債)",
    "IEI": "iShares 3-7 Year Treasury Bond ETF (美國3-7年中短債)",
    "IEF": "iShares 7-10 Year Treasury Bond ETF (美國7-10年中長債)",
    "TLT": "iShares 20+ Year Treasury Bond ETF (美國20年以上長債)",
    "TIP": "iShares TIPS Bond ETF (美國抗通膨公債)",
    "AGG": "iShares Core U.S. Aggregate Bond ETF (美國綜合債券)",
    "BND": "Vanguard Total Bond Market ETF (美國總體債券)",
    "LQD": "iShares iBoxx Investment Grade Corporate Bond ETF (投資級公司債)",
    "VCIT": "Vanguard Intermediate-Term Corporate Bond ETF (中期投資級債)",
    "HYG": "iShares iBoxx High Yield Corporate Bond ETF (高收益公司債)",
    "JNK": "SPDR Bloomberg High Yield Bond ETF (高收益債)",
    "EMB": "iShares J.P. Morgan USD Emerging Markets Bond ETF (新興市場主權債)",
}

COMMODITY_CRYPTO_ETF_UNIVERSE = {
    "GLD": "SPDR Gold Shares (黃金現貨 ETF)",
    "IAU": "iShares Gold Trust (黃金現貨 ETF)",
    "SLV": "iShares Silver Trust (白銀現貨 ETF)",
    "PPLT": "abrdn Physical Platinum Shares ETF (白金現貨 ETF)",
    "USO": "United States Oil Fund (WTI 原油 ETF)",
    "BNO": "United States Brent Oil Fund (布蘭特原油 ETF)",
    "UNG": "United States Natural Gas Fund (天然氣 ETF)",
    "CPER": "United States Copper Index Fund (期銅 ETF)",
    "DBC": "Invesco DB Commodity Index Tracking Fund (綜合大宗商品 ETF)",
    "DBA": "Invesco DB Agriculture Fund (農產品綜合 ETF)",
    "IBIT": "iShares Bitcoin Trust ETF (比特幣現貨 ETF)",
    "FBTC": "Fidelity Wise Origin Bitcoin Fund (富達比特幣現貨 ETF)",
    "ETHA": "iShares Ethereum Trust ETF (以太幣現貨 ETF)",
    "FETH": "Fidelity Ethereum Fund (富達以太幣現貨 ETF)",
}

TW_CORE_EXTRA_ETFS = {
    "00679B.TWO": "元大美債20年",
    "00687B.TWO": "國泰20年美債",
    "00937B.TWO": "群益ESG投等債20+",
    "00719B.TWO": "元大美債1-3年",
    "00720B.TWO": "元大投資級公司債",
    "00757.TW": "統一FANG+",
    "00662.TW": "富邦NASDAQ",
    "00830.TW": "國泰費城半導體",
    "00646.TW": "元大S&P500",
    "00631L.TW": "元大台灣50正2",
}

ENERGY_FUTURES_UNIVERSE = {
    "CL=F": "WTI Crude Oil Futures (紐約輕原油連續合約)",
    "BZ=F": "Brent Crude Oil Futures (布蘭特原油連續合約)",
    "NG=F": "Henry Hub Natural Gas Futures (美國天然氣連續合約)",
    "RB=F": "RBOB Gasoline Futures (RBOB 汽油連續合約)",
    "HO=F": "NY Harbor ULSD Heating Oil Futures (熱燃油連續合約)",
}

METALS_FUTURES_UNIVERSE = {
    "GC=F": "COMEX Gold Futures (紐約黃金期貨連續合約)",
    "SI=F": "COMEX Silver Futures (紐約白銀期貨連續合約)",
    "HG=F": "COMEX Copper Futures (紐約期銅連續合約)",
    "PL=F": "NYMEX Platinum Futures (白金期貨連續合約)",
    "PA=F": "NYMEX Palladium Futures (鈀金期貨連續合約)",
}

AGRI_FUTURES_UNIVERSE = {
    "ZC=F": "CBOT Corn Futures (芝加哥玉米期貨)",
    "ZW=F": "CBOT Wheat Futures (芝加哥小麥期貨)",
    "ZS=F": "CBOT Soybean Futures (芝加哥黃豆期貨)",
    "ZM=F": "CBOT Soybean Meal Futures (黃豆粉期貨)",
    "ZL=F": "CBOT Soybean Oil Futures (黃豆油期貨)",
    "KC=F": "ICE Coffee C Futures (咖啡期貨)",
    "SB=F": "ICE Sugar No.11 Futures (原糖期貨)",
    "CT=F": "ICE Cotton No.2 Futures (棉花期貨)",
    "CC=F": "ICE Cocoa Futures (可可期貨)",
}

INDEX_RATES_FUTURES_UNIVERSE = {
    "ES=F": "E-mini S&P 500 Futures (標普500指數期貨)",
    "NQ=F": "E-mini Nasdaq-100 Futures (那斯達克100指數期貨)",
    "YM=F": "Mini Dow Jones Industrial Futures (小道瓊指數期貨)",
    "RTY=F": "E-mini Russell 2000 Futures (羅素2000指數期貨)",
    "NKD=F": "Nikkei 225 USD Futures (日經225指數期貨)",
    "ZN=F": "10-Year US Treasury Note Futures (美國10年期公債期貨)",
    "ZB=F": "30-Year US Treasury Bond Futures (美國30年期公債期貨)",
    "ZT=F": "2-Year US Treasury Note Futures (美國2年期公債期貨)",
    "^VIX": "CBOE Volatility Index (VIX 恐慌指數)",
}

MAJOR_FX_UNIVERSE = {
    "DX-Y.NYB": "US Dollar Index (DXY 美元指數)",
    "EURUSD=X": "EUR/USD (歐元兌美元)",
    "USDJPY=X": "USD/JPY (美元兌日圓)",
    "GBPUSD=X": "GBP/USD (英鎊兌美元)",
    "USDCHF=X": "USD/CHF (美元兌瑞郎)",
    "AUDUSD=X": "AUD/USD (澳幣兌美元)",
    "USDCAD=X": "USD/CAD (美元兌加幣)",
    "NZDUSD=X": "NZD/USD (紐幣兌美元)",
    "EURJPY=X": "EUR/JPY (歐元兌日圓)",
    "EURGBP=X": "EUR/GBP (歐元兌英鎊)",
}

ASIA_FX_UNIVERSE = {
    "TWD=X": "USD/TWD (美元兌新台幣)",
    "CNY=X": "USD/CNY (美元兌在岸人民幣)",
    "CNH=X": "USD/CNH (美元兌離岸人民幣)",
    "HKD=X": "USD/HKD (美元兌港幣)",
    "KRW=X": "USD/KRW (美元兌韓元)",
    "SGD=X": "USD/SGD (美元兌新加坡幣)",
    "INR=X": "USD/INR (美元兌印度盧比)",
    "THB=X": "USD/THB (美元兌泰銖)",
    "JPYTWD=X": "JPY/TWD (日圓兌新台幣)",
}


def get_tw_popular_etf_data() -> dict:
    """Dynamically assemble Taiwan popular ETF tickers from MOPS funds_summary.json + core bond/US ETFs."""
    etfs = dict(TW_CORE_EXTRA_ETFS)
    summary_path = DATA_DIR / "funds_summary.json"
    if summary_path.is_file():
        try:
            items = json.loads(summary_path.read_text(encoding="utf-8"))
            if isinstance(items, list):
                for item in items:
                    if not isinstance(item, dict):
                        continue
                    code = str(item.get("fund_code", "")).strip().upper()
                    name = str(item.get("fund_name", "")).strip()
                    if not code or not name:
                        continue
                    # MOPS uses 0100 for Yuanta Mid-Cap 100 (TWSE ticker 0051.TW)
                    ticker = "0051.TW" if code == "0100" else f"{code}.TW"
                    etfs[ticker] = name
        except (OSError, json.JSONDecodeError) as exc:
            logger.warning("Failed to parse funds_summary.json for TW_POPULAR_ETF: %s", exc)
    return dict(sorted(etfs.items()))


def collect_cross_asset_universes() -> list:
    """Return canonical (index_name, filename, data_dict) tuples for ETF, FUTURES, and FX markets."""
    return [
        ("US_SECTOR_ETF", "us_sector_etf_data.json", dict(US_SECTOR_ETF_UNIVERSE)),
        ("BOND_ETF", "bond_etf_data.json", dict(BOND_ETF_UNIVERSE)),
        ("COMMODITY_CRYPTO_ETF", "commodity_crypto_etf_data.json", dict(COMMODITY_CRYPTO_ETF_UNIVERSE)),
        ("TW_POPULAR_ETF", "tw_popular_etf_data.json", get_tw_popular_etf_data()),
        ("ENERGY_FUTURES", "energy_futures_data.json", dict(ENERGY_FUTURES_UNIVERSE)),
        ("METALS_FUTURES", "metals_futures_data.json", dict(METALS_FUTURES_UNIVERSE)),
        ("AGRI_FUTURES", "agri_futures_data.json", dict(AGRI_FUTURES_UNIVERSE)),
        ("INDEX_RATES_FUTURES", "index_rates_futures_data.json", dict(INDEX_RATES_FUTURES_UNIVERSE)),
        ("MAJOR_FX", "major_fx_data.json", dict(MAJOR_FX_UNIVERSE)),
        ("ASIA_FX", "asia_fx_data.json", dict(ASIA_FX_UNIVERSE)),
    ]


if __name__ == "__main__":
    logger.info("Starting data collection for all global & Taiwan indices...")
    summary = collect_all_indices()
    logger.info("Collection Summary:")
    for index_name, count in sorted(summary.items()):
        logger.info("  • %-22s: %5d constituents", index_name, count)
