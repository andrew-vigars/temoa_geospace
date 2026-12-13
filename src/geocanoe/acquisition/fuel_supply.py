"""Import a complete CANOE_CLOUD EIA response into GeoCANOE Bronze.

No sibling caches or databases are modified. Resolve the newest acquisition on
a cache miss and record its identity. Verified caches work offline.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import tomllib

import pandas as pd

from geocanoe.acquisition.era5_renewables import acquisition_lock, manifest, sha256
from geocanoe.paths import find_project_root


def load_settings(config_path=None, root=None):
    """Read the EIA import configuration and return root, resolved TOML path and settings.

    Default to ``config/canoe_fuel/bronze.toml`` inside the supplied/discovered
    root. Require the explicit CANOE_CLOUD provider and a basename-only payload
    filename. This validates import settings, not the source response itself.
    """
    root = Path(root) if root else find_project_root()
    path = Path(config_path) if config_path else Path('config/canoe_fuel/bronze.toml')
    path = (root / path).resolve()
    settings = tomllib.loads(path.read_text(encoding='utf-8'))
    if settings['provider'] != 'CANOE_CLOUD':
        raise ValueError('Fuel Bronze requires an explicit CANOE_CLOUD source')
    if Path(settings['filename']).name != settings['filename']:
        raise ValueError('Fuel Bronze filename must be a basename')
    return root, path, settings


def resolve_source(root, settings):
    """Locate the configured EIA artifact without changing the sibling data lake.

    Use an explicit ``source_path`` when supplied; otherwise choose the last
    sorted acquisition-directory match for the configured filename. Return a
    Path or raise ``FileNotFoundError`` when no capture is available. This does
    not fetch current EIA data or guarantee payload completeness.
    """
    if settings.get('source_path'):
        return root / settings['source_path']
    directory = root / settings['source_dir']
    candidates = sorted(directory.glob(f"*/eia/{settings['filename']}"))
    if not candidates:
        raise FileNotFoundError(f'No EIA acquisitions found under {directory}')
    return candidates[-1]


def read_response(path, settings):
    """Validate and decode a complete raw CANOE_CLOUD EIA response.

    ``path`` identifies JSON bytes and ``settings`` pins the edition, scenario,
    table, geographic scope and required years. Return the unconverted response
    rows as a DataFrame. Optional checksum mismatch, truncated pagination,
    duplicate observation keys or incompatible scope raises ``ValueError``.
    Original values and units are retained for later Silver selection.
    """
    if settings.get('source_sha256') and sha256(path) != settings['source_sha256']:
        raise ValueError('EIA source checksum mismatch')
    payload = json.loads(Path(path).read_text(encoding='utf-8'))
    response = payload['response']
    request = payload['request']
    if request['command'].strip('/') != f"v2/aeo/{settings['aeo_year']}/data":
        raise ValueError('EIA request edition mismatch')
    frame = pd.DataFrame(response['data'])
    required = {'period', 'scenario', 'tableId', 'regionId', 'seriesId',
                'seriesName', 'unit', 'value'}
    if not required.issubset(frame.columns) or frame.empty:
        raise ValueError('EIA response lacks required observations/columns')
    if len(frame) != int(response['total']):
        raise ValueError('EIA response is truncated; acquire all pages before import')
    for column, expected in [('scenario', settings['scenario']),
                             ('tableId', str(settings['table_id'])),
                             ('regionId', str(settings['region_id']))]:
        if set(frame[column].astype(str)) != {expected}:
            raise ValueError(f'EIA {column} scope mismatch')
    keys = ['period', 'scenario', 'regionId', 'seriesId', 'unit']
    if frame[keys].isna().any().any() or frame.duplicated(keys).any():
        raise ValueError('EIA observation keys are missing or duplicated')
    years = pd.to_numeric(frame['period'], errors='raise')
    expected_years = set(range(settings['start_year'], settings['end_year'] + 1))
    if set(years) != expected_years:
        raise ValueError('EIA response years do not match release scope')
    return frame


def validate_bronze(config_path=None, root=None):
    """Check the local EIA Bronze capture against current settings and its manifest.

    Return ``(payload_path, response_rows, manifest)`` after verifying byte
    identity, configured source scope and row count. Read/parse failures
    propagate; stale settings or hashes raise ``ValueError``. No files are
    refreshed, downloaded or rewritten during validation.
    """
    root, config_path, settings = load_settings(config_path, root)
    raw = root / settings['raw_dir']
    path = raw / settings['filename']
    record = json.loads((raw / 'manifest.json').read_text(encoding='utf-8'))
    if record['source'] != settings or record['sha256'] != sha256(path):
        raise ValueError('EIA Bronze manifest mismatch')
    frame = read_response(path, settings)
    if record['rows'] != len(frame):
        raise ValueError('EIA Bronze row count mismatch')
    return path, frame, record


def acquire_fuel_supply(config_path=None, root=None):
    """Import a complete local EIA response into GeoCANOE Bronze, or reuse a verified cache.

    Optional ``config_path`` and ``root`` select import settings and repository.
    Return the raw directory after taking its acquisition lock, staging a byte-
    identical local copy, validating completeness and publishing a manifest.
    A present capture is validated rather than silently replaced. The sibling
    CANOE_CLOUD source is read-only; no network fetch or price conversion occurs.
    """
    root, config_path, settings = load_settings(config_path, root)
    raw = root / settings['raw_dir']
    raw.mkdir(parents=True, exist_ok=True)
    path = raw / settings['filename']
    with acquisition_lock(raw):
        if path.exists():
            validate_bronze(config_path, root)
            return raw
        staged = path.with_suffix('.json.part')
        source = resolve_source(root, settings)
        source_digest = sha256(source)
        try:
            shutil.copyfile(source, staged)
            if sha256(staged) != source_digest:
                raise ValueError('EIA source changed during import')
            frame = read_response(staged, settings)
            staged.replace(path)
        finally:
            staged.unlink(missing_ok=True)
        manifest(raw / 'manifest.json', {
            'stage': 'Bronze EIA fuel supply', 'source': settings,
            'sha256': sha256(path), 'bytes': path.stat().st_size,
            'resolved_source': {'path': str(source.resolve()), 'sha256': source_digest},
            'rows': len(frame), 'config_sha256': sha256(config_path),
            'scope': 'Complete unmodified CANOE_CLOUD EIA response; no conversion',
        })
    return raw


def main():
    """Import or verify the configured EIA Bronze capture and print its directory."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path)
    args = parser.parse_args()
    print(acquire_fuel_supply(args.config))


if __name__ == '__main__':
    main()
