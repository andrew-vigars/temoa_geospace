from __future__ import annotations

from pathlib import Path

import pytest

from geocanoe.execution import bronze
from geocanoe.execution.bronze_cache import (
    BronzeCacheSession,
    capture_cache,
    load_bronze_lock,
    materialize_cache,
    verify_cache,
)


def write_lock(path: Path, raw_path: str = "data_files/raw/nhn") -> None:
    path.write_text(
        '[stages.nhn]\nversion = "2024.0.0"\n'
        f'raw_path = "{raw_path}"\n',
        encoding="utf-8",
    )


def test_cache_round_trip_and_checksum_validation(tmp_path: Path) -> None:
    raw = tmp_path / "data_files" / "raw" / "nhn"
    raw.mkdir(parents=True)
    (raw / "source.gpkg").write_bytes(b"hydrography")
    lock = tmp_path / "bronze.lock.toml"
    write_lock(lock)
    entry = load_bronze_lock(
        lock, project_root=tmp_path, requested_stages=["nhn"]
    )["nhn"]

    capture_cache(entry)
    assert verify_cache(entry)
    (raw / "source.gpkg").unlink()
    raw.rmdir()
    materialize_cache(entry)
    assert (raw / "source.gpkg").read_bytes() == b"hydrography"

    (entry.cache_path / "source.gpkg").write_bytes(b"corrupt")
    with pytest.raises(ValueError, match="checksum"):
        verify_cache(entry)


def test_cache_only_requires_locked_release(tmp_path: Path) -> None:
    lock = tmp_path / "bronze.lock.toml"
    write_lock(lock)
    entry = load_bronze_lock(
        lock, project_root=tmp_path, requested_stages=["nhn"]
    )["nhn"]
    session = BronzeCacheSession(entries={"nhn": entry}, policy="cache-only")
    with pytest.raises(FileNotFoundError, match="unavailable"):
        session.prepare("nhn")


def test_prefer_cache_imports_legacy_raw_cache(tmp_path: Path) -> None:
    lock = tmp_path / "bronze.lock.toml"
    write_lock(lock)
    entry = load_bronze_lock(
        lock, project_root=tmp_path, requested_stages=["nhn"]
    )["nhn"]
    entry.legacy_path.mkdir(parents=True)
    (entry.legacy_path / "source.gpkg").write_bytes(b"legacy hydrography")

    session = BronzeCacheSession(entries={"nhn": entry}, policy="prefer-cache")
    assert session.prepare("nhn") is True
    assert (entry.raw_path / "source.gpkg").read_bytes() == b"legacy hydrography"
    assert verify_cache(entry)


def test_import_legacy_cli_only_publishes_cache(tmp_path: Path, monkeypatch) -> None:
    lock = tmp_path / "bronze.lock.toml"
    write_lock(lock)
    entry = load_bronze_lock(
        lock, project_root=tmp_path, requested_stages=["nhn"]
    )["nhn"]
    entry.legacy_path.mkdir(parents=True)
    payload = entry.legacy_path / "source.gpkg"
    payload.write_bytes(b"legacy hydrography")
    archive = entry.legacy_path / "source.zip"
    archive.write_bytes(b"source archive")
    monkeypatch.setattr(bronze, "PROJECT_ROOT", tmp_path)

    args = ["--lock", str(lock), "--stages", "nhn", "--import-legacy"]
    bronze.main(args)
    archive.unlink()
    bronze.main(args)

    assert "source.zip" in verify_cache(entry)
    assert payload.is_file()
    assert not entry.raw_path.exists()


def test_cache_only_cli_restores_without_acquisition(tmp_path: Path, monkeypatch) -> None:
    lock = tmp_path / "bronze.lock.toml"
    write_lock(lock)
    entry = load_bronze_lock(
        lock, project_root=tmp_path, requested_stages=["nhn"]
    )["nhn"]
    entry.legacy_path.mkdir(parents=True)
    (entry.legacy_path / "source.gpkg").write_bytes(b"legacy hydrography")
    capture_cache(entry, entry.legacy_path)

    def unexpected_import(*args, **kwargs):
        pytest.fail("Cache-only builds must skip acquisition modules")

    monkeypatch.setattr(bronze, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(bronze, "import_stage_modules", unexpected_import)
    bronze.main(["--lock", str(lock), "--stages", "nhn", "--source-policy", "cache-only"])

    assert (entry.raw_path / "source.gpkg").read_bytes() == b"legacy hydrography"


@pytest.mark.parametrize("version", ("2024", "v2024.0.0", "2024.0"))
def test_lock_rejects_non_calendar_versions(tmp_path: Path, version: str) -> None:
    lock = tmp_path / "bronze.lock.toml"
    lock.write_text(
        f'[stages.nhn]\nversion = "{version}"\nraw_path = "data_files/raw/nhn"\n'
    )
    with pytest.raises(ValueError, match="YEAR.MAJOR.PATCH"):
        load_bronze_lock(lock, project_root=tmp_path, requested_stages=["nhn"])


def test_lock_rejects_raw_path_escape(tmp_path: Path) -> None:
    lock = tmp_path / "bronze.lock.toml"
    write_lock(lock, "outside")
    with pytest.raises(ValueError, match="beneath"):
        load_bronze_lock(lock, project_root=tmp_path, requested_stages=["nhn"])
