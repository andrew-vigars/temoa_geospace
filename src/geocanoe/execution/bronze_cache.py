"""Versioned, immutable cache support for Bronze acquisition stages."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import tomllib
from typing import Literal, Sequence
from uuid import uuid4


MANIFEST_NAME = "_bronze_cache_manifest.json"
VERSION_PATTERN = re.compile(r"^\d{4}\.\d+\.\d+$")
SourcePolicy = Literal["prefer-cache", "cache-only", "refresh"]


@dataclass(frozen=True)
class BronzeCacheEntry:
    """One locked Bronze stage and its immutable cache release."""

    stage: str
    version: str
    raw_path: Path
    cache_path: Path
    legacy_path: Path


def _inside(path: Path, parent: Path) -> bool:
    try:
        path.relative_to(parent)
    except ValueError:
        return False
    return True


def load_bronze_lock(
    path: Path,
    *,
    project_root: Path,
    requested_stages: Sequence[str],
    cache_root: Path | None = None,
) -> dict[str, BronzeCacheEntry]:
    """Load and validate locked versions for every requested stage."""

    lock_path = path if path.is_absolute() else project_root / path
    document = tomllib.loads(lock_path.read_text(encoding="utf-8"))
    stage_rows = document.get("stages")
    if not isinstance(stage_rows, dict):
        raise ValueError(f"Bronze lock must contain a [stages] table: {lock_path}")

    raw_root = (project_root / "data_files" / "raw").resolve()
    selected_cache_root = (
        cache_root if cache_root is not None else project_root / "data_files" / "cache" / "bronze"
    ).resolve()
    entries: dict[str, BronzeCacheEntry] = {}
    for stage in requested_stages:
        row = stage_rows.get(stage)
        if not isinstance(row, dict):
            raise ValueError(f"Bronze lock has no [stages.{stage}] entry")
        version = row.get("version")
        raw_value = row.get("raw_path")
        if not isinstance(version, str) or not VERSION_PATTERN.fullmatch(version):
            raise ValueError(
                f"Bronze version for {stage!r} must use YEAR.MAJOR.PATCH, got {version!r}"
            )
        if not isinstance(raw_value, str) or not raw_value:
            raise ValueError(f"Bronze lock entry {stage!r} needs a nonempty raw_path")
        raw_path = (project_root / raw_value).resolve()
        if not _inside(raw_path, raw_root):
            raise ValueError(f"Bronze raw_path must stay beneath {raw_root}: {raw_path}")
        entries[stage] = BronzeCacheEntry(
            stage=stage,
            version=version,
            raw_path=raw_path,
            cache_path=selected_cache_root / stage / version,
            legacy_path=raw_root / "cache" / raw_path.relative_to(raw_root),
        )
    return entries


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _inventory(root: Path) -> dict[str, dict[str, int | str]]:
    if not root.is_dir():
        raise FileNotFoundError(f"Bronze source directory does not exist: {root}")
    files: dict[str, dict[str, int | str]] = {}
    for path in sorted(item for item in root.rglob("*") if item.is_file()):
        relative = path.relative_to(root).as_posix()
        if relative == MANIFEST_NAME:
            continue
        files[relative] = {"bytes": path.stat().st_size, "sha256": _sha256(path)}
    if not files:
        raise ValueError(f"Bronze source directory is empty: {root}")
    return files


def verify_cache(entry: BronzeCacheEntry) -> dict[str, dict[str, int | str]]:
    """Verify cache identity, inventory, sizes, and hashes."""

    manifest_path = entry.cache_path / MANIFEST_NAME
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Missing Bronze cache manifest: {manifest_path}")
    document = json.loads(manifest_path.read_text(encoding="utf-8"))
    if document.get("schema_version") != 1:
        raise ValueError(f"Unsupported Bronze cache manifest: {manifest_path}")
    if document.get("stage") != entry.stage or document.get("version") != entry.version:
        raise ValueError(f"Bronze cache identity mismatch: {manifest_path}")
    expected = document.get("files")
    if not isinstance(expected, dict) or not expected:
        raise ValueError(f"Bronze cache has no file inventory: {manifest_path}")
    actual = _inventory(entry.cache_path)
    if actual != expected:
        raise ValueError(f"Bronze cache checksum or inventory mismatch: {entry.cache_path}")
    return actual


def _write_tree(source: Path, destination: Path) -> None:
    for source_path in sorted(source.rglob("*")):
        relative = source_path.relative_to(source)
        if relative.as_posix() == MANIFEST_NAME:
            continue
        destination_path = destination / relative
        if source_path.is_dir():
            destination_path.mkdir(parents=True, exist_ok=True)
            continue
        destination_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source_path, destination_path)


def capture_cache(
    entry: BronzeCacheEntry,
    source: Path | None = None,
    *,
    allow_cached_superset: bool = False,
) -> None:
    """Publish a raw stage directory as an immutable cache release."""

    source = entry.raw_path if source is None else source
    raw_inventory = _inventory(source)
    if entry.cache_path.exists():
        cached_inventory = verify_cache(entry)
        matches = cached_inventory == raw_inventory or (
            allow_cached_superset
            and all(cached_inventory.get(name) == record for name, record in raw_inventory.items())
        )
        if not matches:
            raise ValueError(
                f"Immutable Bronze cache release {entry.cache_path} differs from {source}. "
                "Choose a new version."
            )
        print(f"[Cache reuse] {entry.stage} {entry.version}")
        return

    entry.cache_path.parent.mkdir(parents=True, exist_ok=True)
    staging = entry.cache_path.parent / f".{entry.version}.staging-{uuid4().hex}"
    try:
        staging.mkdir()
        _write_tree(source, staging)
        if _inventory(staging) != raw_inventory:
            raise ValueError(f"Bronze cache copy failed checksum verification: {source}")
        manifest = {
            "schema_version": 1,
            "stage": entry.stage,
            "version": entry.version,
            "raw_path": entry.raw_path.as_posix(),
            "files": raw_inventory,
        }
        (staging / MANIFEST_NAME).write_text(
            json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        staging.rename(entry.cache_path)
    finally:
        if staging.exists():
            shutil.rmtree(staging)
    print(f"[Cache publish] {entry.stage} {entry.version} -> {entry.cache_path}")


def materialize_cache(entry: BronzeCacheEntry) -> None:
    """Materialize a verified cache release at its locked raw path."""

    cached_inventory = verify_cache(entry)
    if entry.raw_path.exists():
        try:
            raw_inventory = _inventory(entry.raw_path)
        except ValueError:
            entry.raw_path.rmdir()
        else:
            if raw_inventory == cached_inventory:
                print(f"[Cache ready] {entry.stage} {entry.version}")
                return
            raise ValueError(
                f"Raw path conflicts with locked Bronze cache: {entry.raw_path}. "
                "Move it aside or select refresh with a new version."
            )

    entry.raw_path.parent.mkdir(parents=True, exist_ok=True)
    staging = entry.raw_path.parent / f".{entry.raw_path.name}.materializing-{uuid4().hex}"
    try:
        staging.mkdir()
        _write_tree(entry.cache_path, staging)
        os.replace(staging, entry.raw_path)
    finally:
        if staging.exists():
            shutil.rmtree(staging)
    if _inventory(entry.raw_path) != cached_inventory:
        raise ValueError(f"Materialized Bronze data failed verification: {entry.raw_path}")
    print(f"[Cache restore] {entry.stage} {entry.version} -> {entry.raw_path}")


@dataclass
class BronzeCacheSession:
    """Apply one cache policy around normal Bronze stage execution."""

    entries: dict[str, BronzeCacheEntry]
    policy: SourcePolicy

    def prepare(self, stage: str) -> bool:
        entry = self.entries[stage]
        if self.policy == "refresh":
            return False
        if entry.cache_path.exists():
            materialize_cache(entry)
            return True
        if self.policy == "prefer-cache" and entry.legacy_path.is_dir():
            capture_cache(entry, entry.legacy_path)
            materialize_cache(entry)
            print(f"[Legacy cache import] {entry.stage} <- {entry.legacy_path}")
            return True
        if self.policy == "cache-only":
            raise FileNotFoundError(
                f"Locked Bronze cache release is unavailable: {entry.cache_path}"
            )
        return False

    def finish(self, stage: str) -> None:
        if self.policy != "cache-only":
            capture_cache(self.entries[stage])
