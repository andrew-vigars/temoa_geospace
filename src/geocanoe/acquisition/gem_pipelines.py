"""Verify the tracked raw gas-pipeline source, or import a supplied local package."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import tempfile
import zipfile

from geocanoe.paths import find_project_root

SNAPSHOT = "2026-10-1fce928e32c1"
RAW_ROOT = Path("data_files/raw/existing_natural_gas_pipelines/gem")
SOURCE = RAW_ROOT / SNAPSHOT


def sha256(path: Path) -> str:
    """Return the hexadecimal SHA-256 identity of a local file's exact bytes."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_package(root: Path) -> dict:
    """Verify a manually supplied GEM gas-pipeline snapshot without modifying it.

    Parameters
    ----------
    root : Path
        Package directory containing the source manifest, attribution notice,
        original pipeline workbook and ZIP-packaged GeoJSON payload.

    Returns
    -------
    dict
        The source manifest after checking package filenames and checksums,
        original GeoJSON member bytes, required properties and unique IDs.

    Raises
    ------
    ValueError
        Identity, attribution, payload checksums or source schema are invalid.
    OSError
        A required local input cannot be read.

    Notes
    -----
    This is Bronze verification, not acquisition from the web. Canadian
    selection, reprojection and modeling eligibility belong to Silver.
    """
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    if manifest["source_id"] != "gem_ggit_gas_pipelines" or manifest["acquisition_mode"] != "manual_import":
        raise ValueError("Unexpected GEM source identity")
    for name, expected in manifest["files"].items():
        if Path(name).name != name or sha256(root / name) != expected:
            raise ValueError(f"GEM package checksum or filename mismatch: {name}")
    if not (root / "NOTICE.txt").is_file():
        raise ValueError("GEM attribution notice is missing")
    with zipfile.ZipFile(root / "pipelines.geojson.zip") as archive:
        payload = archive.read(manifest["geojson_payload"]["packaged_member"])
    if hashlib.sha256(payload).hexdigest() != manifest["geojson_payload"]["sha256"]:
        raise ValueError("GEM original member checksum mismatch")
    data = json.loads(payload)
    required = {"ProjectID", "PipelineName", "Status", "RouteAccuracy", "CountriesOrAreas", "Owner", "OwnerEntityIDs", "Parent", "ParentEntityIDs"}
    ids = []
    for feature in data["features"]:
        if not required <= set(feature["properties"]):
            raise ValueError("GEM source schema mismatch")
        ids.append(feature["properties"]["ProjectID"])
    if any(not key for key in ids) or len(ids) != len(set(ids)):
        raise ValueError("GEM ProjectID must be nonempty and unique")
    return manifest


def acquire_gem_pipelines(source: Path | None = None, output_dir: Path | None = None) -> Path:
    """Verify the pinned source in place or import a local package into Bronze.

    ``source`` defaults to the tracked package; ``output_dir`` defaults to its
    snapshot directory under ``data_files/raw``. Return that target directory
    after verifying every file. Missing files are copied atomically, identical
    files are reused, and conflicting bytes raise ``ValueError``. The first
    successful ingestion writes ``ingestion.json``; later calls preserve it.
    No download, source filtering or spatial transformation is performed.
    """
    root = find_project_root()
    source = source or root / SOURCE
    if not source.is_dir():
        raise FileNotFoundError(f"Manually import the pinned GEM package at {source}; no scraper is used")
    manifest = verify_package(source)
    target = output_dir or root / RAW_ROOT / manifest["snapshot_id"]
    target.mkdir(parents=True, exist_ok=True)
    for name in [*manifest["files"], "manifest.json", "NOTICE.txt", "README.md"]:
        payload = (source / name).read_bytes()
        dest = target / name
        if dest.exists():
            if dest.read_bytes() != payload:
                raise ValueError(f"Conflicting GEM snapshot: {dest}")
            continue
        with tempfile.NamedTemporaryFile(dir=target, delete=False) as stream:
            temp = Path(stream.name)
            stream.write(payload)
        try:
            os.replace(temp, dest)
        finally:
            temp.unlink(missing_ok=True)
    verify_package(target)
    record = target / "ingestion.json"
    if not record.exists():
        record.write_text(json.dumps({"snapshot_id": manifest["snapshot_id"], "ingested_at": datetime.now(timezone.utc).isoformat(), "source_manifest_sha256": sha256(source / "manifest.json")}, indent=2), encoding="utf-8")
    return target


def main():
    """Parse an optional local source directory, verify/import it, and print its path."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path)
    args = parser.parse_args()
    print(acquire_gem_pipelines(args.source))


if __name__ == "__main__":
    main()
