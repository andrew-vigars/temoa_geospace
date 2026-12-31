"""Shared Bronze publication. Stable paths, checksummed data and UTC provenance."""

from datetime import UTC, datetime
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory


def current_dir(config: Path, technology: str) -> Path:
    """Keep alternate configurations separate from the two production inputs."""
    if config.stem == f"{technology}_pipeline":
        return config.parent / "prepared" / "current" / technology
    return config.parent / "reviews" / technology / config.stem


def verify(folder: Path, config: Path) -> dict:
    manifest = json.loads((folder / "manifest.json").read_bytes())
    if manifest["config_sha256"] != sha256(config.read_bytes()).hexdigest():
        raise ValueError(f"Fixed model config identity mismatch: {config}")
    for name, checksum in manifest["files"].items():
        if (
            Path(name).name != name
            or sha256((folder / name).read_bytes()).hexdigest() != checksum
        ):
            raise ValueError(f"Fixed model CSV checksum mismatch: {name}")
    return manifest


def publish(folder: Path, config: Path, payloads: dict[str, bytes], **metadata) -> Path:
    """Idempotent publication. Require an explicit version change for replacement."""
    manifest = dict(
        metadata,
        config_name=config.name,
        config_sha256=sha256(config.read_bytes()).hexdigest(),
        files={k: sha256(v).hexdigest() for k, v in payloads.items()},
    )
    folder.parent.mkdir(parents=True, exist_ok=True)
    if folder.exists():
        old = json.loads((folder / "manifest.json").read_bytes())
        old.pop("prepared_utc")
        if {p.name for p in folder.iterdir()} != {*old["files"], "manifest.json"}:
            raise ValueError(f"Conflicting files in {folder}")
        for name, digest in old["files"].items():
            if (
                Path(name).name != name
                or sha256((folder / name).read_bytes()).hexdigest() != digest
            ):
                raise ValueError(f"Conflicting fixed model CSV: {name}")
        if old == manifest:
            return folder
        if old["model_version"] == manifest["model_version"]:
            raise ValueError(f"Conflicting model. Update model_version in {config}")
    manifest["prepared_utc"] = datetime.now(UTC).isoformat(timespec="seconds")
    with TemporaryDirectory(dir=folder.parent) as tmp:
        stage = Path(tmp) / "new"
        stage.mkdir()
        for name, data in payloads.items():
            (stage / name).write_bytes(data)
        (stage / "manifest.json").write_bytes(
            json.dumps(manifest, indent=2, allow_nan=False).encode()
        )
        verify(stage, config)
        previous = Path(tmp) / "previous"
        if folder.exists():
            folder.rename(previous)
        try:
            stage.rename(folder)
        except OSError:
            if previous.exists():
                previous.rename(folder)
            raise
    return folder
