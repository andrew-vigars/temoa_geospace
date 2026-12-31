"""Select the controlled McCoy baseline and fit both ROW cases for Silver only."""

from hashlib import sha256
import json
from pathlib import Path

import pandas as pd

from geocanoe.costs.economics import conversion_basis
from geocanoe.costs.pipelines import prepared
from geocanoe.costs.pipelines.h2.cost_models import (
    build_pipeline_eos_template,
    fit_power_cost_model,
)
from geocanoe.paths import find_project_root
from .engineering import default_config_path, load_config


def load_baseline(path: Path):
    """Verify the fixed tables before selecting one pressure/length combination."""
    cfg = load_config(path)
    study = cfg["study"]
    case = study["baseline_case"]
    km = study["baseline_length_km"]
    pressures = study["pressures_mpa"][case]
    folder = prepared.current_dir(path, "co2")
    manifest = prepared.verify(folder, path)
    if manifest["economics"][0] != conversion_basis("USD", 2004):
        raise ValueError("Stale CO2 economic basis")
    if manifest["baseline"] != dict(case=case, length_km=km, pressures_mpa=pressures):
        raise ValueError("CO2 baseline mismatch")
    tables = {}
    for variant in ("greenfield", "no_row_capex"):
        name = variant + "_capacity_costs.csv"
        if name not in manifest["files"]:
            raise ValueError(f"Missing controlled table {name}")
        grid = pd.read_csv(folder / name)
        rows = grid.loc[(grid.case == case) & (grid.length_km == km)].reset_index(
            drop=True
        )
        if (
            rows.nps.tolist() != [n for n, _ in cfg["sizes"]]
            or not rows.inlet_mpa.eq(pressures[0]).all()
            or not rows.minimum_outlet_mpa.eq(pressures[1]).all()
            or rows.fixed_om_cad2020_per_year_per_km.nunique(dropna=False) != 1
        ):
            raise ValueError("Inconsistent CO2 baseline rows")
        tables[variant] = rows
    return manifest, tables


def run_co2_pipeline_build(
    output_dir: Path | None = None, config_path: Path | None = None
):
    """Build per-km investment curves. Keep annual O&M per installed line explicit."""
    output_dir = (
        output_dir
        or find_project_root()
        / "data_files/processed/costs/transport/pipelines/co2_pipeline"
    )
    config_path = config_path or default_config_path()
    manifest, tables = load_baseline(config_path)
    files = {}
    for variant, rows in tables.items():
        x = rows.capacity_t_co2_per_year
        y = rows.capex_cad2020_per_km
        fit = fit_power_cost_model(x.to_numpy(), y.to_numpy())
        models = pd.DataFrame(
            [
                dict(
                    technology="CO2_PIPE",
                    cost_type="capex",
                    capacity_min=x.min(),
                    capacity_max=x.max(),
                    capacity_column=x.name,
                    cost_column=y.name,
                    currency="CAD",
                    currency_year=2020,
                    **fit,
                )
            ]
        )
        eos = build_pipeline_eos_template(models)
        om = pd.DataFrame(
            [
                dict(
                    technology="CO2_PIPE",
                    fixed_om_cad2020_per_year_per_km=rows.fixed_om_cad2020_per_year_per_km.iloc[
                        0
                    ],
                    basis="per installed line",
                    compression_included=False,
                )
            ]
        )
        folder = (
            output_dir if variant == "greenfield" else output_dir / "variants" / variant
        )
        folder.mkdir(parents=True, exist_ok=True)
        for suffix, table in [
            ("normalized_capacity_costs", rows),
            ("cost_model_selection", models),
            ("eos_template", eos),
            ("fixed_om", om),
        ]:
            target = folder / f"co2_pipeline_{suffix}.csv"
            data = table.to_csv(index=False, lineterminator="\n").encode()
            target.write_bytes(data)
            files[target.relative_to(output_dir).as_posix()] = sha256(data).hexdigest()
    source = prepared.current_dir(config_path, "co2") / "manifest.json"
    result = {
        k: manifest[k]
        for k in ("model_version", "config_sha256", "baseline", "prepared_utc")
    }
    result.update(
        controlled_manifest_sha256=sha256(source.read_bytes()).hexdigest(),
        files=files,
        gold_enabled=False,
    )
    (output_dir / "co2_cost_models_manifest.json").write_text(
        json.dumps(result, indent=2), encoding="utf8"
    )
    return result
