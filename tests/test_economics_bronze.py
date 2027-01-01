"""Bronze immutability and offline economic table preparation."""

import hashlib
import tomllib
import io
import zipfile

import pandas as pd
import shutil

import pytest

from geocanoe.acquisition import economics as bronze
from geocanoe.preprocessing.economics import prepare_economics


@pytest.fixture
def economic_project(tmp_path, monkeypatch):
    root = bronze.find_project_root()
    for relative in ("registry/economics.toml", "config/economics/sources.toml"):
        dest = tmp_path / relative
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(root / relative, dest)
    shutil.copytree(root / "registry/economics", tmp_path / "registry/economics")
    # A synthetic full-table ZIP keeps the tests independent of local raw caches.
    frame = pd.read_csv(root / "registry/economics/canada_gdp_implicit_price_index.csv")
    frame = frame.rename(columns={"year": "REF_DATE", "index": "VALUE"})
    frame["GEO"] = "Canada"
    frame["Index"] = "Implicit price indexes"
    frame["Estimates"] = "Gross domestic product at market prices"
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("36100223.csv", frame.to_csv(index=False))
    payload = buffer.getvalue()
    config = tmp_path / "config/economics/sources.toml"
    settings = tomllib.loads(config.read_text())
    fx = pd.read_csv(root / "registry/economics/currency_exchange.csv")
    downloads = {}
    text = config.read_text()
    for spec in settings["sources"]:
        body = payload
        if spec["kind"] == "boc_annual":
            rows = fx[fx.Year.between(spec["first_year"], spec["last_year"])].copy()
            rows["date"] = rows.Year.astype(str) + "-01-01"
            columns = ["date", *spec["series"]]
            body = ("Valet metadata\n" + rows[columns].rename(columns=spec["series"]).to_csv(index=False)).encode()
        downloads[spec["url"]] = body
        text = text.replace(spec["sha256"], hashlib.sha256(body).hexdigest())
    config.write_text(text)
    class Response:
        def __init__(self, url):
            self.payload = downloads[url]

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def raise_for_status(self):
            pass

        def iter_content(self, size):
            yield self.payload

    monkeypatch.setattr(bronze, "find_project_root", lambda: tmp_path)
    monkeypatch.setattr(bronze.requests, "get", lambda url, **k: Response(url))
    return tmp_path


def test_bronze_cache_is_offline_and_preparation_preserves_index_values(economic_project, monkeypatch):
    root = economic_project
    raw = bronze.acquire_economics()
    before = (root / "registry/economics/canada_gdp_implicit_price_index.csv").read_bytes()
    def no_network(*args, **kwargs):
        pytest.fail("Verified economic cache must not access network")
    monkeypatch.setattr(bronze.requests, "get", no_network)
    assert bronze.acquire_economics() == raw
    original = pd.read_csv(root / "registry/economics/currency_exchange.csv")
    index, exchange = prepare_economics()
    assert index.read_bytes() == before
    pd.testing.assert_frame_equal(pd.read_csv(exchange), original)
    bronze.validate_source(raw / "36100223-eng.zip", bronze.load_settings()[2]["sources"][0])


def test_bronze_rejects_tampering(economic_project):
    raw = bronze.acquire_economics()
    (raw / "boc.csv").write_text("corrupted")
    with pytest.raises(ValueError, match="mismatch"):
        bronze.acquire_economics()
    with pytest.raises(ValueError, match="mismatch"):
        prepare_economics()


def test_exchange_checksum_is_portable_across_text_line_endings(tmp_path):
    source = {
        "id": "exchange",
        "kind": "exchange_csv",
        "checksum_mode": "text_lf",
    }
    lf_payload = b"Year,CAD,USD\n2024,1,1.25\n"
    source["sha256"] = hashlib.sha256(lf_payload).hexdigest()
    path = tmp_path / "exchange.csv"

    path.write_bytes(lf_payload)
    bronze.validate_source(path, source)

    path.write_bytes(lf_payload.replace(b"\n", b"\r\n"))
    bronze.validate_source(path, source)

    path.write_bytes(b"Year,CAD,USD\r\n2024,1,9.99\r\n")
    with pytest.raises(ValueError, match="checksum mismatch"):
        bronze.validate_source(path, source)


def test_economics_registered_in_bronze_workflow():
    from geocanoe.execution.bronze import BRONZE_STAGE_ORDER, STAGE_MODULE_NAMES
    assert "economics" in BRONZE_STAGE_ORDER
    assert STAGE_MODULE_NAMES["economics"] == "geocanoe.acquisition.economics"
