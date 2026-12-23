import importlib.util
import json
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
MANIFEST_PATH = ROOT_DIR / "indices.json"


def _load_module(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, ROOT_DIR / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


app_mod = _load_module("app_mod", "app.py")
crawler_i18n = _load_module("crawler_i18n", "crawler-i18n.py")
crawler_mops = _load_module("crawler_mops", "crawler-mops-individual.py")

client = TestClient(app_mod.app)


def test_manifest_files_are_valid_non_empty_dicts():
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    markets = manifest["markets"]
    assert set(markets.keys()) == {"TW", "US", "JP", "HK", "EU", "ETF", "FUTURES", "FX"}

    for market, entries in markets.items():
        assert entries, f"Market {market} has no indices"
        for entry in entries:
            file_path = DATA_DIR / entry["filename"]
            assert file_path.is_file(), f"Missing {file_path}"
            data = json.loads(file_path.read_text(encoding="utf-8"))
            assert isinstance(data, dict) and data, f"Invalid or empty {file_path}"
            for code, name in data.items():
                assert isinstance(code, str) and code.strip()
                assert isinstance(name, str) and name.strip()


def test_root_health_and_indices():
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    expected_count = sum(len(entries) for entries in manifest["markets"].values())

    r_root = client.get("/")
    assert r_root.status_code == 200
    assert "/health" in r_root.json()["available_endpoints"]

    r_health = client.get("/health")
    assert r_health.status_code == 200
    body = r_health.json()
    assert body["status"] == "ok"
    assert body["loaded_indices"] == expected_count
    assert body["missing_indices"] == []

    r_indices = client.get("/indices")
    assert r_indices.status_code == 200
    assert "TW" in r_indices.json()["indices"]
    assert "ETF" in r_indices.json()["indices"]
    assert "FUTURES" in r_indices.json()["indices"]
    assert "FX" in r_indices.json()["indices"]


@pytest.mark.parametrize(
    "alias,expected_market,expected_canonical",
    [
        ("TW0050", "TW", "0050"),
        ("TSE", "TW", "TAIEX"),
        ("ALL_TW", "TW", "TW_ALL"),
        ("S&P500", "US", "SP500"),
        ("NDX", "US", "NASDAQ100"),
        ("DJI", "US", "DOWJONES"),
        ("SOXX", "US", "SOX"),
        ("JP225", "JP", "NIKKEI225"),
        ("HANGSENG", "HK", "HSI"),
        ("UK100", "EU", "FTSE100"),
        ("SX5E", "EU", "EUROSTOXX50"),
        ("SECTOR_ETF", "ETF", "US_SECTOR_ETF"),
        ("BONDS_ETF", "ETF", "BOND_ETF"),
        ("CROSS_ASSET_ETF", "ETF", "COMMODITY_CRYPTO_ETF"),
        ("TW_ETF", "ETF", "TW_POPULAR_ETF"),
        ("ENERGY", "FUTURES", "ENERGY_FUTURES"),
        ("GOLD_FUTURES", "FUTURES", "METALS_FUTURES"),
        ("AGRI", "FUTURES", "AGRI_FUTURES"),
        ("MACRO_FUTURES", "FUTURES", "INDEX_RATES_FUTURES"),
        ("G10_FX", "FX", "MAJOR_FX"),
        ("TW_FX", "FX", "ASIA_FX"),
    ],
)
def test_index_alias_resolution(alias, expected_market, expected_canonical):
    r = client.get(f"/stocks/{alias}")
    assert r.status_code == 200
    payload = r.json()
    assert payload["market"] == expected_market
    assert payload["index"] == expected_canonical
    assert len(payload["stocks"]) > 0


def test_stock_info_normalization_and_multi_index():
    r_tw = client.get("/stock/2330.TW")
    assert r_tw.status_code == 200
    assert "TW" in r_tw.json()
    assert "TAIEX" in r_tw.json()["TW"]["indices"]
    assert "TW_ALL" in r_tw.json()["TW"]["indices"]

    r_hk = client.get("/stock/00700.HK")
    assert r_hk.status_code == 200
    assert "HK" in r_hk.json()

    r_jp = client.get("/stock/8035")
    assert r_jp.status_code == 200
    assert "JP" in r_jp.json()

    r_eu = client.get("/stock/SAP")
    assert r_eu.status_code == 200
    assert "EU" in r_eu.json()

    r_oil = client.get("/stock/CL")
    assert r_oil.status_code == 200
    assert "FUTURES" in r_oil.json()

    r_fx = client.get("/stock/TWD")
    assert r_fx.status_code == 200
    assert "FX" in r_fx.json()

    r_etf = client.get("/stock/0050")
    assert r_etf.status_code == 200
    assert "ETF" in r_etf.json()


def test_search_validation_and_limit():
    assert client.get("/search/%20%20").status_code == 400
    r_unlimited = client.get("/search/a")
    assert r_unlimited.status_code == 200
    unlimited_total = sum(
        len(stocks)
        for market_data in r_unlimited.json().values()
        for stocks in market_data.values()
    )
    assert unlimited_total > 500

    r = client.get("/search/a?limit=5")
    assert r.status_code == 200
    total = sum(
        len(stocks)
        for market_data in r.json().values()
        for stocks in market_data.values()
    )
    assert total <= 5


def test_path_traversal_and_bad_index_rejected():
    assert client.get("/stocks/..%2Fpackage").status_code == 404
    assert client.get("/stocks/does_not_exist").status_code == 404


def test_atomic_write_and_corrupt_cache_handling(tmp_path, monkeypatch):
    monkeypatch.setattr(crawler_i18n, "DATA_DIR", tmp_path)
    crawler_i18n.save_stock_data({"2330": "台積電"}, "test.json")
    assert json.loads((tmp_path / "test.json").read_text(encoding="utf-8")) == {"2330": "台積電"}

    (tmp_path / "corrupt.json").write_text("{bad json", encoding="utf-8")
    assert crawler_i18n.load_cached_json("corrupt.json") == {}


def test_mops_umbrella_fund_no_collision(tmp_path, monkeypatch):
    monkeypatch.setattr(crawler_mops, "DATA_DIR", tmp_path)
    html = """
    <html><body>
      <table><tr><td>民國115年第3季 元大台灣ETF傘型證券投資信託基金之電子科技證券投資信託基金 公司代號： A00005 公司名稱： 元大投信</td></tr></table>
      <table><tr><th>股票代號</th><th>股票名稱</th><th>持股比率</th></tr>
             <tr><td>2330</td><td>台積電</td><td>10%</td></tr></table>
      <table><tr><td>民國115年第3季 元大台灣ETF傘型證券投資信託基金之金融證券投資信託基金 公司代號： A00005 公司名稱： 元大投信</td></tr></table>
      <table><tr><th>股票代號</th><th>股票名稱</th><th>持股比率</th></tr>
             <tr><td>2881</td><td>富邦金</td><td>12%</td></tr></table>
      <table><tr><td>民國115年第3季 國泰台灣高股息傘型證券投資信託基金之台灣ESG永續高股息ETF證券投資信託基金 公司代號： A00037 公司名稱： 國泰投信</td></tr></table>
      <table><tr><th>股票代號</th><th>股票名稱</th><th>持股比率</th></tr>
             <tr><td>2454</td><td>聯發科</td><td>8%</td></tr></table>
      <table><tr><td>民國115年第3季 元大臺灣ESG永續ETF證券投資信託基金 公司代號： A00005 公司名稱： 元大投信</td></tr></table>
      <table><tr><th>股票代號</th><th>股票名稱</th><th>持股比率</th></tr>
             <tr><td>2317</td><td>鴻海</td><td>6%</td></tr></table>
    </body></html>
    """
    sections = crawler_mops.parse_individual_funds(html)
    assert len(sections) == 4
    files = {s["file"] for s in sections}
    assert files == {"fund_0053.json", "fund_0055.json", "fund_00878.json", "fund_00850.json"}
    for fname in files:
        assert (tmp_path / fname).is_file()


def test_six_new_scrapers_parse_html_and_json(monkeypatch):
    class _FakeResp:
        def __init__(self, text="", payload=None):
            self.text = text
            self._payload = payload
            self.encoding = "iso-8859-1"

        def raise_for_status(self):
            pass

        def json(self):
            return self._payload

    # MoneyDJ ETF parser
    moneydj_html = """
    <table>
      <tr><td><a href="/ETF/X/Basic/Basic0004.xdjhtm?etfid=2382.TW">廣達(2382.TW)</a></td></tr>
      <tr><td><a href="/ETF/X/Basic/Basic0004.xdjhtm?etfid=2891.TW">中信金(2891.TW)</a></td></tr>
    </table>
    """
    monkeypatch.setattr(crawler_i18n.SESSION, "get", lambda *a, **kw: _FakeResp(text=moneydj_html))
    assert crawler_i18n.get_moneydj_etf_data("00878", "missing.json", {"1101": "台泥"}, min_count=2) == {
        "2382": "廣達",
        "2891": "中信金",
    }

    # TPEX50 OpenAPI parser
    tpex_payload = [{"SecuritiesCompanyCode": f"{1000+i}", "CompanyName": f"公司{i}"} for i in range(50)]
    monkeypatch.setattr(crawler_i18n.SESSION, "get", lambda *a, **kw: _FakeResp(payload=tpex_payload))
    assert len(crawler_i18n.get_tpex50_data()) == 50

    # SOX Wikipedia parser
    sox_items = "".join(
        f"<li>Company {i}, T{i:02d}</li>" for i in range(28)
    ) + "<li>NVIDIA, NVDA</li><li>AMD, AMD</li>"
    sox_html = f"<html><body><ul>{sox_items}</ul></body></html>"
    monkeypatch.setattr(crawler_i18n.SESSION, "get", lambda *a, **kw: _FakeResp(text=sox_html))
    sox = crawler_i18n.get_sox_data()
    assert len(sox) == 30 and sox["NVDA"] == "NVIDIA"

    # HSTECH Wikipedia parser
    hs_items = "".join(
        f"<li>{i:05d} 公司{i}</li>" for i in range(1, 29)
    ) + "<li>00700 騰訊控股</li><li>09988 阿里巴巴</li>"
    hs_html = f'<html><body><table class="multicol"><tr><td><ul>{hs_items}</ul></td></tr></table></body></html>'
    monkeypatch.setattr(crawler_i18n.SESSION, "get", lambda *a, **kw: _FakeResp(text=hs_html))
    hstech = crawler_i18n.get_hstech_data()
    assert len(hstech) == 30 and hstech["0700.HK"] == "騰訊控股"


def test_upload2kv_tolerates_mops_failure_and_respects_data_dir(tmp_path):
    import os
    import shutil
    import subprocess
    import sys

    custom_data = tmp_path / "custom_data"
    custom_data.mkdir()
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    for entries in manifest["markets"].values():
        for entry in entries:
            (custom_data / entry["filename"]).write_text('{"TEST": "Example"}', encoding="utf-8")

    # Fake npx captures bulk payload and writes it out for assertion
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    captured_bulk = tmp_path / "captured_bulk.json"
    fake_npx = fake_bin / "npx"
    fake_npx.write_text(
        f"#!/usr/bin/env bash\ncp \"$5\" \"{captured_bulk}\"\necho \"FAKE_NPX_OK\"\n",
        encoding="utf-8",
    )
    fake_npx.chmod(0o755)

    # Fake python wrapper fails on crawler-mops-individual.py, no-ops crawler-i18n.py, delegates inline validation
    fake_py = fake_bin / "python_stub"
    fake_py.write_text(
        f"""#!/usr/bin/env bash
if [[ "${{1:-}}" == "crawler-mops-individual.py" ]]; then
  exit 1
fi
if [[ "${{1:-}}" == "crawler-i18n.py" ]]; then
  exit 0
fi
exec "{sys.executable}" "$@"
""",
        encoding="utf-8",
    )
    fake_py.chmod(0o755)

    # Provide temporary node_modules dir if repo data/node_modules does not exist
    created_nm = False
    nm_dir = DATA_DIR / "node_modules"
    if not nm_dir.exists():
        nm_dir.mkdir()
        created_nm = True

    try:
        env = os.environ.copy()
        env.update({
            "PATH": f"{fake_bin}:{env['PATH']}",
            "PYTHON_BIN": str(fake_py),
            "DATA_DIR": str(custom_data),
            "CLOUDFLARE_ACCOUNT_ID": "test-account",
            "CLOUDFLARE_API_TOKEN": "test-token",
            "CLOUDFLARE_KV_NAMESPACE_ID": "test-ns",
        })
        proc = subprocess.run(
            ["bash", str(ROOT_DIR / "upload2KV.sh")],
            env=env,
            capture_output=True,
            text=True,
            check=True,
        )
    finally:
        if created_nm:
            shutil.rmtree(nm_dir, ignore_errors=True)

    assert "warning::crawler-mops-individual.py failed" in proc.stderr
    assert "FAKE_NPX_OK" in proc.stdout
    bulk = json.loads(captured_bulk.read_text(encoding="utf-8"))
    expected_keys = set()
    for entries in manifest["markets"].values():
        for entry in entries:
            expected_keys.add(entry["canonical"])
            expected_keys.update(entry.get("aliases", []))
            expected_keys.update(entry.get("kv_aliases", []))
    assert len(bulk) == len(expected_keys)
    assert all(json.loads(item["value"]) == {"TEST": "Example"} for item in bulk)


def test_record_index_change_logs_only_real_diffs(tmp_path, monkeypatch):
    monkeypatch.setattr(crawler_i18n, "HISTORY_DIR", tmp_path)
    log_path = tmp_path / "changes.jsonl"

    # Empty baseline must not dump a fake initial diff
    assert crawler_i18n.record_index_change("0050", {}, {"2330": "台積電"}) is False
    assert not log_path.exists()

    # Identical snapshots must not write anything
    assert crawler_i18n.record_index_change("0050", {"2330": "台積電"}, {"2330": "台積電"}) is False
    assert not log_path.exists()

    # Real diff records added, removed, and renamed entries
    old = {"2330": "台積電", "1101": "台泥", "2883": "開發金"}
    new = {"2330": "台積電", "2454": "聯發科", "2883": "凱基金"}
    assert crawler_i18n.record_index_change("0050", old, new) is True
    lines = log_path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    rec = json.loads(lines[0])
    assert rec["index"] == "0050"
    assert rec["count"] == 3
    assert rec["added"] == {"2454": "聯發科"}
    assert rec["removed"] == {"1101": "台泥"}
    assert rec["renamed"] == {"2883": {"from": "開發金", "to": "凱基金"}}


def test_archive_quarterly_snapshot_is_idempotent(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    hist_dir = tmp_path / "history"
    data_dir.mkdir()
    (data_dir / "fund_0050.json").write_text('{"2330": "台積電"}', encoding="utf-8")
    monkeypatch.setattr(crawler_mops, "DATA_DIR", data_dir)
    monkeypatch.setattr(crawler_mops, "HISTORY_DIR", hist_dir)

    sections = [{"fund_code": "0050", "file": "fund_0050.json", "holdings_count": 1}]
    assert crawler_mops.archive_quarterly_snapshot(115, 3, sections) is True
    snap = hist_dir / "quarterly" / "115Q3"
    assert (snap / "fund_0050.json").is_file()
    assert (snap / "funds_summary.json").is_file()

    # Repeating same quarter skips cleanly without overwriting
    (data_dir / "fund_0050.json").write_text('{"2454": "聯發科"}', encoding="utf-8")
    assert crawler_mops.archive_quarterly_snapshot(115, 3, sections) is False
    assert json.loads((snap / "fund_0050.json").read_text(encoding="utf-8")) == {"2330": "台積電"}



