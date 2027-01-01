"""Publish verified H2_PLANT rates and continuous curve parameters for Gold."""

from hashlib import sha256
import json

import pandas as pd

from geocanoe.costs.economics import model_conversion
from geocanoe.costs.pipelines.prepared import verify
from geocanoe.paths import find_project_root
from .engineering import default_config_path, load_config


def silver_path():
    return (
        find_project_root() / "data_files/processed/costs/production/h2/production.json"
    )


def bronze_inputs():
    path = default_config_path()
    cfg = load_config(path)
    folder = path.parent / "prepared/current/h2"
    meta = verify(folder, path)
    basis = model_conversion(cfg["iea"]["source_currency"], cfg["iea"]["price_year"])
    if meta["economics"] != basis or meta["source_parameters"] != cfg:
        raise ValueError(
            "Stale H2 production economics. Run python -m geocanoe.costs.production.prepare"
        )
    if "iea_linear.csv" not in meta["files"]:
        raise ValueError("Missing H2 plant rate evidence")
    rates = pd.read_csv(folder / "iea_linear.csv")
    data = dict(
        technology="H2_PLANT",
        currency=basis["target_currency"],
        bronze_config_sha256=meta["config_sha256"],
        bronze_files=meta["files"],
        conversion=basis,
        reference_mw=cfg["reference_mw"],
        shapes=cfg["reksten"]["shapes"],
        rates={},
    )
    scenario = "base_2025"
    case = cfg["iea"]["cases"][scenario]
    if case["year"] != 2025:
        raise ValueError("Expected the 2025 IEA base case for H2 production")
    data["rates"][scenario] = {}
    for level in ("low", "middle", "high"):
        row = rates[
            (rates.scenario == scenario)
            & (rates.level == level)
            & (rates.tech == "H2_PLANT")
        ]
        cap = row.capex_cad2020_per_kw.item()
        fixed = row.fixed_cad2020_per_kw_year.item()
        if not (
            abs(cap - case[level] * basis["multiplier"]) < 1e-7
            and abs(fixed - cap * cfg["iea"]["fixed_om_fraction"]) < 1e-7
        ):
            raise ValueError("Invalid H2 production cost or fixed O&M")
        data["rates"][scenario][level] = dict(
            capex_per_kw=cap, fixed_per_kw_year=fixed
        )
    return data


def build():
    path = silver_path()
    data = bronze_inputs()
    path.parent.mkdir(parents=True, exist_ok=True)
    staged = path.with_suffix(".tmp")
    staged.write_text(
        json.dumps(data, indent=2, sort_keys=True, allow_nan=False),
        encoding="utf-8",
        newline="\n",
    )
    staged.replace(path)
    print(f"Published H2 production costs at {path}")
    return path.parent


def load():
    path = silver_path()
    if not path.is_file():
        raise FileNotFoundError(f"Build Silver stage h2_production_costs first: {path}")
    raw = path.read_bytes()
    data = json.loads(raw)
    if data != bronze_inputs():
        raise ValueError(
            "Stale or altered H2 production costs. Rebuild Silver h2_production_costs."
        )
    return data, sha256(raw).hexdigest()
