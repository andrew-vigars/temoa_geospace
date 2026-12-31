"""Component-level H2 transmission costs, independent of Excel at runtime.

Production follows the Transition Accelerator transmission examples. The
separate validation profile preserves the cached Excel calculations. Native
2009 USD pipeline costs and 2019 CAD compressor costs remain separately auditable.
No capital recovery factor is applied: financing belongs to TEMOA.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
import tomllib

import pandas as pd

from geocanoe.paths import find_project_root
from geocanoe.costs.pipelines import prepared


def default_config_path(root: Path | None = None) -> Path:
    """Locate the controlled H2 assumptions TOML under a supplied or discovered root.

    Return a ``Path`` only; the file is not opened or checked for existence.
    """
    return (root or find_project_root()) / "data_files/models/cost_models/transport/h2_pipeline.toml"


def workbook_config_path() -> Path:
    """Pinned Excel reproduction profile, independent of the Silver default."""
    return default_config_path().with_name("h2_pipeline_workbook.toml")


def load_config(path: Path | None = None) -> dict:
    """Read and validate the controlled engineering assumptions and cost variants.

    ``path`` defaults to ``default_config_path()``. Return the parsed TOML
    dictionary after checking its schema, physical/economic ranges and
    supported calculation conventions. Invalid assumptions raise
    ``ValueError``; missing or malformed files propagate their read/parse
    errors. This does not read Excel, calculate curves or prepare fixed CSVs.
    """
    path = path or default_config_path()
    config = tomllib.loads(path.read_text(encoding="utf-8"))
    if config.get("schema_version") != 1:
        raise ValueError("H2 engineering schema_version must be 1")
    for section in ("pipeline", "compressor", "economics"):
        for key, value in config[section].items():
            values = value if isinstance(value, list) else [value]
            for number in values:
                if isinstance(number, (int, float)) and (
                    isinstance(number, bool) or not math.isfinite(number)
                ):
                    raise ValueError(f"{section}.{key} must be finite")
    p, c, e = (config[k] for k in ("pipeline", "compressor", "economics"))
    for table, keys in (
        (
            p,
            (
                "segment_length_km",
                "base_temperature_k",
                "base_pressure_kpa",
                "inlet_pressure_kpa",
                "outlet_pressure_kpa",
                "flowing_temperature_k",
                "compressibility",
                "specific_gravity",
                "friction_factor",
                "density_kg_per_sm3",
                "days_per_year",
                "yield_strength_mpa",
                "design_factor",
                "location_factor",
                "joint_factor",
                "temperature_factor",
                "outside_diameter_wall_factor",
                "flow_coefficient",
                "km_per_mile",
                "hydrogen_cost_multiplier",
                "material_coefficient",
                "labor_capacity_kg_per_day",
                "labor_rate_cad2019_per_hour",
            ),
        ),
        (
            c,
            (
                "molar_mass_kg_per_mol",
                "heat_capacity_ratio",
                "compressibility",
                "gas_constant_j_per_mol_k",
                "suction_temperature_k",
                "suction_pressure_bar",
                "discharge_pressure_bar",
                "maximum_stage_ratio",
                "motor_efficiency",
                *(("isentropic_efficiency", "maximum_unit_kw") if "isentropic_efficiency" in c
                  else ("maximum_isentropic_efficiency",)),
                "cost_coefficient_cad2019",
                "cost_exponent",
                "installation_factor",
            ),
        ),
        (e, ("usd_per_cad", "gdp_2009", "gdp_2019", "gdp_2020")
         if e["method"] == "workbook_reproduction" else ()),
    ):
        for key in keys:
            value = table.get(key)
            if (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or value <= 0
            ):
                raise ValueError(f"{key} must be positive")
    for key in ("labor_polynomial", "miscellaneous_polynomial", "row_polynomial"):
        if len(p[key]) != 3:
            raise ValueError(
                f"{key} must contain quadratic, linear and constant coefficients"
            )
    for table in (p, c):
        for key, value in table.items():
            if (
                key.endswith("_fraction") or key.endswith("_efficiency")
            ) and not 0 <= value <= 1:
                raise ValueError(f"{key} must lie in [0, 1]")
    if p["inlet_pressure_kpa"] <= p["outlet_pressure_kpa"]:
        raise ValueError("Pipeline inlet pressure must exceed outlet pressure")
    if (
        c["discharge_pressure_bar"] <= c["suction_pressure_bar"]
        or c["maximum_stage_ratio"] <= 1
    ):
        raise ValueError("Compressor pressure and stage ratios must exceed 1")
    if config["normalization"].get("length_basis", "hydraulic") not in {"physical", "hydraulic"}:
        raise ValueError("Unknown cost length basis")
    if ("maximum_unit_kw" in c or "isentropic_efficiency" in c) and (
        "isentropic_efficiency" not in c or c.get("maximum_unit_kw") != 16000
    ):
        raise ValueError("Transition Accelerator transmission units require a 16000 kW limit")
    if c["heat_capacity_ratio"] <= 1:
        raise ValueError("Compressor heat capacity ratio must exceed 1")
    if c["maintenance_basis"] not in {"installed_cost", "total_capital_investment"}:
        raise ValueError("Unsupported compressor maintenance basis")
    if e["method"] not in {"workbook_reproduction", "shared_policy"}:
        raise ValueError("Unsupported H2 economic conversion method")
    diameters = config["diameters_in"]
    if (
        not diameters
        or len(set(diameters)) != len(diameters)
        or any(
            isinstance(d, bool)
            or not isinstance(d, (int, float))
            or not math.isfinite(d)
            or d <= 0
            for d in diameters
        )
    ):
        raise ValueError("diameters_in must contain unique finite positive sizes")
    for name, variant in config["variants"].items():
        f = variant["row_cost_fraction"]
        if (
            isinstance(f, bool)
            or not isinstance(f, (int, float))
            or not math.isfinite(f)
            or not 0 <= f <= 1
        ):
            raise ValueError(f"variants.{name}.row_cost_fraction must lie in [0, 1]")
        if not isinstance(variant["recalculate_fixed_opex"], bool):
            raise ValueError("recalculate_fixed_opex must be boolean")
    if config["default_variant"] not in config["variants"]:
        raise ValueError("Unknown default H2 cost variant")
    if diameters != sorted(diameters):
        raise ValueError("diameters_in must be increasing for OPEX integration")
    if config["normalization"]["opex_method"] not in {
        "cumulative_right_endpoint",
        "design_total",
    }:
        raise ValueError("Unsupported OPEX normalization method")
    return config


def _shared_basis() -> dict:
    """Bind native pipeline and compressor costs to the controlled economic sources."""
    from geocanoe.costs.economics import conversion_basis

    sources = {"pipe": conversion_basis("USD", 2009), "compressor": conversion_basis("CAD", 2019)}
    for source in sources.values():
        if source["target_currency"] != "CAD2020" or source["basis"]["target_scale"] != 1:
            raise ValueError("The current pipeline output contract requires CAD2020 dollars")
    return sources


def _conversion_factors(config: dict) -> tuple[float, float]:
    e = config["economics"]
    if e["method"] == "workbook_reproduction":
        return e["gdp_2020"] / e["gdp_2009"] / e["usd_per_cad"], e["gdp_2020"] / e[
            "gdp_2019"
        ]
    basis = _shared_basis()
    return basis["pipe"]["multiplier"], basis["compressor"]["multiplier"]


def compressor_units(rated_kw: float, compressor: dict) -> tuple[int, float, float]:
    """Tables 6.5-6.6. Return unit count, final unit kW and station UC (CAD 2019).

    Apply the power law to each rated motor individually. Compression stages
    are a separate thermodynamic quantity. Legacy Excel prices one station.
    """
    if not math.isfinite(rated_kw) or rated_kw <= 0:
        raise ValueError("Expected positive station power")
    limit = compressor.get("maximum_unit_kw", rated_kw)
    count = math.ceil(rated_kw / limit)
    last = rated_kw - (count - 1) * limit
    exponent = compressor["cost_exponent"]
    cost = compressor["cost_coefficient_cad2019"] * (
        (count - 1) * limit**exponent + last**exponent
    )
    return count, last, cost


def calculate_costs(config: dict, variant: str | None = None) -> pd.DataFrame:
    """Calculate hydraulics, compression, native cost components and CAD2020 costs.

    ROW removal affects pipeline installed cost and its indirect CAPEX only.
    OPEX stays at the greenfield reference unless explicitly recalculated. Pipe
    capacities, compression energy and compressor CAPEX are invariant to ROW.
    """
    variant = variant or config["default_variant"]
    if variant not in config["variants"]:
        raise ValueError(f"Unknown H2 cost variant: {variant}")
    policy = config["variants"][variant]
    p, c = config["pipeline"], config["compressor"]
    pipe_fx, comp_fx = _conversion_factors(config)
    s = (
        p["elevation_coefficient"]
        * p["specific_gravity"]
        * (p["outlet_elevation_m"] - p["inlet_elevation_m"])
        / (p["flowing_temperature_k"] * p["compressibility"])
    )
    le = p["segment_length_km"] * (math.expm1(s) / s if s else 1.0)
    distance = p["segment_length_km"] if config["normalization"].get("length_basis") == "physical" else le
    pressure_term = (
        p["inlet_pressure_kpa"] ** 2 - math.exp(s) * p["outlet_pressure_kpa"] ** 2
    )
    if pressure_term <= 0:
        raise ValueError(
            "Elevation-adjusted pipeline pressure difference must be positive"
        )
    stage_ratio = c["discharge_pressure_bar"] / c["suction_pressure_bar"]
    stages = math.ceil(math.log(stage_ratio) / math.log(c["maximum_stage_ratio"]))
    records = []
    for diameter in config["diameters_in"]:
        d_mm = diameter * 25.4
        wall = (
            (p["inlet_pressure_kpa"] / 1000)
            * d_mm
            / (
                2
                * p["yield_strength_mpa"]
                * p["design_factor"]
                * p["location_factor"]
                * p["joint_factor"]
                * p["temperature_factor"]
            )
        )
        if p["outside_diameter_wall_factor"] == 2:
            # Solve t = P * OD / (2 S F E T) and OD = ID + 2t simultaneously.
            if 2 * wall >= d_mm:
                raise ValueError("Invalid pressure for pipe wall sizing")
            wall /= 1 - 2 * wall / d_mm
        outside_mm = d_mm + p["outside_diameter_wall_factor"] * wall
        flow = (
            p["flow_coefficient"]
            * p["base_temperature_k"]
            / p["base_pressure_kpa"]
            * math.sqrt(
                pressure_term
                / (
                    p["specific_gravity"]
                    * p["flowing_temperature_k"]
                    * le
                    * p["compressibility"]
                    * p["friction_factor"]
                )
            )
            * d_mm**2.5
        )
        daily = flow * p["density_kg_per_sm3"]
        annual = daily * p["days_per_year"] / 1000
        d = outside_mm / 25.4

        def polynomial(key: str) -> float:
            a, b, constant = p[key]
            return (a * d * d + b * d + constant) / p["km_per_mile"]

        material = (
            p["hydrogen_cost_multiplier"]
            * p["material_coefficient"]
            * math.exp(p["material_exponent"] * d)
            / p["km_per_mile"]
        )
        labor = p["hydrogen_cost_multiplier"] * polynomial("labor_polynomial")
        misc = p["hydrogen_cost_multiplier"] * polynomial("miscellaneous_polynomial")
        row = polynomial("row_polynomial")
        installed = material + labor + misc + policy["row_cost_fraction"] * row
        baseline_tci = (material + labor + misc + row) * (
            1 + p["indirect_capex_fraction"]
        )
        pipe_tci = installed * (1 + p["indirect_capex_fraction"])
        opex_tci = pipe_tci if policy["recalculate_fixed_opex"] else baseline_tci
        pipe_hours = (
            p["annual_labor_hours"]
            * (daily / p["labor_capacity_kg_per_day"]) ** p["labor_exponent"]
        )
        direct_labor = pipe_hours * p["labor_rate_cad2019_per_hour"]
        pipe_labor = direct_labor * (1 + p["indirect_labor_fraction"])
        pipe_labor_per_t_km = pipe_labor * comp_fx / annual / distance
        pipe_fixed = opex_tci * sum(
            p[k]
            for k in (
                "insurance_fraction",
                "property_tax_fraction",
                "permitting_fraction",
                "maintenance_fraction",
            )
        )
        molar = daily / (c["molar_mass_kg_per_mol"] * 86400)
        if "isentropic_efficiency" in c:
            efficiency = c["isentropic_efficiency"]
        else:
            efficiency = min(
                c["maximum_isentropic_efficiency"],
                c["efficiency_log_coefficient"] * math.log10(molar) + c["efficiency_intercept"],
            )
        if not 0 < efficiency <= 1:
            raise ValueError("Calculated compressor efficiency must lie in (0, 1]")
        k = c["heat_capacity_ratio"]
        shaft = (
            stages
            * k
            / (k - 1)
            * c["compressibility"]
            / efficiency
            * c["suction_temperature_k"]
            * molar
            * c["gas_constant_j_per_mol_k"]
            * (stage_ratio ** ((k - 1) / (k * stages)) - 1)
            / 1000
        )
        rated = shaft / c["motor_efficiency"]
        intensity = rated * 24 / daily
        units, last_kw, uninstalled = compressor_units(rated, c)
        comp_installed = uninstalled * c["installation_factor"]
        comp_tci = comp_installed * (1 + c["indirect_capex_fraction"])
        comp_per_km = comp_tci / distance
        maintenance_base = (
            comp_tci
            if c["maintenance_basis"] == "total_capital_investment"
            else comp_installed
        )
        comp_fixed = (
            comp_tci
            * sum(
                c[k]
                for k in (
                    "insurance_fraction",
                    "property_tax_fraction",
                    "permitting_fraction",
                )
            )
            + maintenance_base * c["maintenance_fraction"]
        ) / distance
        comp_hours = (
            c["annual_labor_hours"]
            * (daily / p["labor_capacity_kg_per_day"]) ** p["labor_exponent"]
        )
        comp_direct = comp_hours * p["labor_rate_cad2019_per_hour"]
        comp_labor = comp_direct * (1 + p["indirect_labor_fraction"])
        electric_2019 = rated * 8760 * c["electricity_price_cad2019_per_kwh"]
        pipe_capex, comp_capex = pipe_tci * pipe_fx, comp_per_km * comp_fx
        records.append(
            {
                "diameter_in": diameter,
                "capacity_t_h2_per_year": annual,
                "inner_diameter_mm": d_mm,
                "wall_thickness_mm": wall,
                "outside_diameter_mm": outside_mm,
                "flow_sm3_per_day": flow,
                "capacity_kg_per_day": daily,
                "equivalent_length_km": le,
                "cost_length_km": distance,
                "material_usd2009_per_km": material,
                "construction_labor_usd2009_per_km": labor,
                "miscellaneous_usd2009_per_km": misc,
                "row_usd2009_per_km": row * policy["row_cost_fraction"],
                "installed_usd2009_per_km": installed,
                "pipeline_tci_usd2009_per_km": pipe_tci,
                "pipeline_capex_cad2020_per_km": pipe_capex,
                "pipeline_labor_hours": pipe_hours,
                "pipeline_direct_labor_cad2019": direct_labor,
                "pipeline_labor_cad2019": pipe_labor,
                "pipeline_labor_cad2020_per_t_km": pipe_labor_per_t_km,
                "pipeline_fixed_usd2009_per_year_per_km": pipe_fixed,
                "pipeline_fixed_cad2020_per_year_per_km": pipe_fixed * pipe_fx,
                "molar_flow_mol_per_s": molar,
                "isentropic_efficiency": efficiency,
                "compressor_stages": stages,
                "compressor_shaft_kw": shaft,
                "compressor_rated_kw": rated,
                "compressor_unit_count": units,
                "last_unit_rated_kw": last_kw,
                "electricity_kwh_per_kg": intensity,
                "compressor_uninstalled_cad2019": uninstalled,
                "compressor_installed_cad2019": comp_installed,
                "compressor_tci_cad2019": comp_tci,
                "compressor_tci_cad2019_per_km": comp_per_km,
                "compressor_capex_cad2020_per_km": comp_capex,
                "compressor_fixed_cad2019_per_year_per_km": comp_fixed,
                "compressor_labor_hours": comp_hours,
                "compressor_direct_labor_cad2019": comp_direct,
                "compressor_labor_cad2019": comp_labor,
                "electricity_cost_cad2019_per_year": electric_2019,
                "total_capex_cad2020_per_km": pipe_capex + comp_capex,
                "total_variable_opex_cad2020_per_year_per_km": electric_2019
                * comp_fx
                / distance,
                "total_fixed_opex_cad2020_per_year_per_km": pipe_fixed * pipe_fx
                + comp_fixed * comp_fx
                + (pipe_labor + comp_labor) * comp_fx / distance,
                "variant": variant,
            }
        )
    result = pd.DataFrame(records)
    for cost_type in ("fixed", "variable"):
        column = f"total_{cost_type}_opex_cad2020_per_year_per_km"
        result[f"design_{cost_type}_opex_cad2020_per_year_per_km"] = result[column]
        if config["normalization"]["opex_method"] == "cumulative_right_endpoint":
            capacity = result["capacity_t_h2_per_year"]
            increments = capacity.diff().fillna(capacity.iloc[0])
            result[column] = (result[column] / capacity * increments).cumsum()
    for name in result.select_dtypes(include="number"):
        if not result[name].map(math.isfinite).all() or (result[name] < 0).any():
            raise ValueError(f"Engineering model produced invalid {name}")
    return result


def normalized_costs(config: dict, variant: str | None = None) -> pd.DataFrame:
    """Calculate H2 observations in the capacity-cost contract consumed by C2.

    ``config`` is a validated engineering dictionary; ``variant`` selects one
    named assumption set and defaults to ``config['default_variant']``.
    Return one row per configured pipe size with capacities in tonnes H2/year,
    component-derived CAD2020 costs and the established C1 metadata columns.
    This computes observations in memory, not an EOS fit, and writes no files.
    Workbook reproduction preserves its documented OPEX integration convention.
    """
    from geocanoe.costs.pipelines.h2.capacity_costs import add_cost_model_metadata

    variant = variant or config["default_variant"]
    return add_cost_model_metadata(
        calculate_costs(config, variant),
        technology="H2_PIPE",
        commodity="h2",
        currency="CAD",
        currency_year=2020,
        source_workbook=(Path(config["reference_workbook"]).name if config["economics"]["method"] == "workbook_reproduction" else "Transition Accelerator (2021), Python"),
        cost_model_version=f"{config['model_version']}:{variant}",
    )


def controlled_model_dir(config_path: Path) -> Path:
    """Resolve the named H2 dataset for a production or review profile."""
    return prepared.current_dir(config_path, "h2")


def prepare_controlled_tables(config_path: Path) -> Path:
    """Publish auditable component and normalized observations before Silver."""
    config = load_config(config_path)
    tables = {}
    for variant in config["variants"]:
        for suffix, table in (("capacity_costs", normalized_costs(config, variant)),
                              ("components", calculate_costs(config, variant))):
            name = f"{variant}_{suffix}.csv"
            tables[name] = table.to_csv(index=False, lineterminator="\n").encode()
    return prepared.publish(
        controlled_model_dir(config_path), config_path, tables,
        model_version=config["model_version"],
        shared_policy=_shared_basis() if config["economics"]["method"] == "shared_policy" else None,
    )


def load_controlled_tables(config_path: Path) -> tuple[dict, dict[str, pd.DataFrame]]:
    """Read prepared model observations and reject stale or modified inputs.

    Return ``(config, tables)`` for ``config_path``. The table dictionary uses
    CSV basenames such as ``greenfield_components.csv``. The directory must
    already have been created by ``prepare_controlled_tables``; an absent
    manifest raises ``FileNotFoundError`` and mismatched hashes raise
    ``ValueError``. Silver uses this reader instead of evaluating engineering
    equations or silently regenerating maintained model inputs.
    """
    config = load_config(config_path)
    root = controlled_model_dir(config_path)
    if not (root / "manifest.json").is_file():
        raise FileNotFoundError(f"Prepare fixed H2 model CSVs first: python -m geocanoe.costs.pipelines.h2.engineering --config {config_path} --prepare-model")
    manifest = prepared.verify(root, config_path)
    if config["economics"]["method"] == "shared_policy" and manifest.get("shared_policy") != _shared_basis():
        raise ValueError("Stale H2 economic basis. Version the assumptions and prepare the model again.")
    tables = {}
    for variant in config["variants"]:
        for suffix in ("capacity_costs", "components"):
            name = f"{variant}_{suffix}.csv"
            path = root / name
            if name not in manifest["files"]:
                raise ValueError(f"Missing controlled CSV: {name}")
            tables[name] = pd.read_csv(path)
    return config, tables


def build_cost_tables(
    output_path: Path, config_path: Path | None = None
) -> pd.DataFrame:
    """Incorporate verified fixed engineering tables into Silver stage C1.

    ``output_path`` is the canonical capacity-cost CSV consumed by the C2
    fitting stage; ``config_path`` optionally selects alternate assumptions.
    Return the default variant's DataFrame. Write it at ``output_path``, write
    separate observation/component tables under ``variants/<variant>/``, and
    write ``h2_engineering_manifest.json`` beside the canonical output.

    The fixed prepared tables and their checksums must already exist. This
    exports CAD2020 observations but neither reads Excel nor performs EOS
    fitting; C2 fits each exported variant independently.
    """
    from geocanoe.costs.pipelines.h2.capacity_costs import export_cost_table

    config_path = config_path or default_config_path()
    config, tables = load_controlled_tables(config_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    for variant in config["variants"]:
        folder = output_path.parent / "variants" / variant
        folder.mkdir(parents=True, exist_ok=True)
        export_cost_table(tables[f"{variant}_capacity_costs.csv"], folder / output_path.name)
        tables[f"{variant}_components.csv"].to_csv(
            folder / "engineering_components.csv", index=False
        )
    table = tables[f'{config["default_variant"]}_capacity_costs.csv']
    export_cost_table(table, output_path)
    (output_path.parent / "h2_engineering_manifest.json").write_text(
        json.dumps(
            {
                "model_version": config["model_version"],
                "config_path": str(config_path),
                "config_sha256": hashlib.sha256(config_path.read_bytes()).hexdigest(),
                "default_variant": config["default_variant"],
                "controlled_csv_directory": str(controlled_model_dir(config_path)),
                "controlled_manifest_sha256": hashlib.sha256((controlled_model_dir(config_path) / "manifest.json").read_bytes()).hexdigest(),
                "variants": config["variants"],
                "economic_method": config["economics"]["method"],
                "reference_workbook_sha256": config["reference_sha256"],
                "excel_required_at_runtime": False,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    return table


def verify_workbook(
    config: dict, workbook: Path, *, rtol: float = 1e-9, atol: float = 1e-6
) -> pd.DataFrame:
    """Compare independently calculated cells with pinned Excel cached results.

    Use the separate workbook profile for parity. Production has distinct equations.
    Never evaluates Excel formulas. Missing caches, changed source bytes and
    numerical mismatches are errors. The workbook is opened read-only.
    """
    import openpyxl

    if hashlib.sha256(workbook.read_bytes()).hexdigest() != config["reference_sha256"]:
        raise ValueError("Reference workbook SHA256 mismatch")
    model = calculate_costs(config, "greenfield")
    mapping = {
        "Transition Accelerator Pipe": [
            (
                48,
                {
                    "B": "diameter_in",
                    "C": "inner_diameter_mm",
                    "D": "wall_thickness_mm",
                    "E": "outside_diameter_mm",
                    "F": "flow_sm3_per_day",
                    "G": "capacity_kg_per_day",
                    "I": "capacity_t_h2_per_year",
                },
            ),
            (
                65,
                {
                    "C": "material_usd2009_per_km",
                    "D": "construction_labor_usd2009_per_km",
                    "E": "miscellaneous_usd2009_per_km",
                    "F": "row_usd2009_per_km",
                    "G": "installed_usd2009_per_km",
                    "H": "pipeline_tci_usd2009_per_km",
                    "I": "pipeline_capex_cad2020_per_km",
                },
            ),
            (
                82,
                {
                    "D": "pipeline_labor_hours",
                    "E": "pipeline_direct_labor_cad2019",
                    "G": "pipeline_labor_cad2019",
                    "I": "pipeline_labor_cad2020_per_t_km",
                },
            ),
            (99, {"H": "pipeline_fixed_usd2009_per_year_per_km"}),
        ],
        "Transition Accelerator Compress": [
            (
                71,
                {
                    "A": "molar_flow_mol_per_s",
                    "B": "isentropic_efficiency",
                    "C": "compressor_shaft_kw",
                    "D": "compressor_rated_kw",
                    "E": "electricity_kwh_per_kg",
                },
            ),
            (
                88,
                {
                    "D": "compressor_uninstalled_cad2019",
                    "E": "compressor_installed_cad2019",
                    "F": "compressor_tci_cad2019",
                    "G": "compressor_tci_cad2019_per_km",
                    "H": "compressor_capex_cad2020_per_km",
                },
            ),
            (105, {"E": "electricity_cost_cad2019_per_year"}),
            (122, {"H": "compressor_fixed_cad2019_per_year_per_km"}),
            (
                139,
                {
                    "D": "compressor_labor_hours",
                    "E": "compressor_direct_labor_cad2019",
                    "G": "compressor_labor_cad2019",
                },
            ),
        ],
        "Normalized CAPEX": [
            (
                2,
                {
                    "A": "diameter_in",
                    "B": "capacity_t_h2_per_year",
                    "C": "total_capex_cad2020_per_km",
                },
            )
        ],
        "Normalized Fixed OPEX": [
            (2, {"C": "total_fixed_opex_cad2020_per_year_per_km"})
        ],
        "Normalized Variable OPEX": [
            (2, {"C": "total_variable_opex_cad2020_per_year_per_km"})
        ],
    }
    reference = openpyxl.load_workbook(workbook, read_only=True, data_only=True)
    rows = []
    try:
        for sheet, blocks in mapping.items():
            for start, columns in blocks:
                for i, observation in model.iterrows():
                    for column, field in columns.items():
                        cell = f"{column}{start + i}"
                        expected = reference[sheet][cell].value
                        if not isinstance(expected, (int, float)) or not math.isfinite(
                            expected
                        ):
                            raise ValueError(
                                f"Missing numeric Excel cache: {sheet}!{cell}"
                            )
                        actual = float(observation[field])
                        rows.append(
                            {
                                "sheet": sheet,
                                "cell": cell,
                                "field": field,
                                "diameter_in": observation.diameter_in,
                                "excel": expected,
                                "python": actual,
                                "absolute_error": abs(actual - expected),
                                "passed": math.isclose(
                                    actual, expected, rel_tol=rtol, abs_tol=atol
                                ),
                            }
                        )
    finally:
        reference.close()
    report = pd.DataFrame(rows)
    return report


def main() -> None:
    """Prepare controlled H2 inputs or export an independent engineering review.

    Parse CLI options for assumptions, variants, output location, optional
    cached-workbook comparisons and optional EOS fitting. Verification failures
    raise an error after writing their comparison report. The reference
    workbook is read-only and is not needed for ordinary prepared-table use.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path)
    parser.add_argument("--variant")
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--prepare-model", action="store_true")
    parser.add_argument("--verify-workbook", type=Path)
    parser.add_argument(
        "--fit",
        action="store_true",
        help="Also generate EOS and OPEX templates for every selected variant",
    )
    args = parser.parse_args()
    if args.config is None:
        args.config = workbook_config_path() if args.verify_workbook else default_config_path()
    config = load_config(args.config)
    if args.prepare_model:
        print(prepare_controlled_tables(args.config))
        if args.output_dir is None:
            return
    if args.output_dir is None:
        parser.error("--output-dir is required unless --prepare-model is selected")
    args.output_dir.mkdir(parents=True, exist_ok=True)
    if args.verify_workbook:
        report = verify_workbook(config, args.verify_workbook)
        report.to_csv(args.output_dir / "excel_verification.csv", index=False)
        if not report.passed.all():
            raise ValueError(
                f"{int((~report.passed).sum())} Excel comparisons failed; see excel_verification.csv"
            )
        print(f"Verified {len(report)} Excel comparisons")
    variants = [args.variant] if args.variant else list(config["variants"])
    for variant in variants:
        calculate_costs(config, variant).to_csv(
            args.output_dir / f"{variant}_components.csv", index=False
        )
        input_path = args.output_dir / f"{variant}_capacity_costs.csv"
        normalized_costs(config, variant).to_csv(input_path, index=False)
        if args.fit:
            from geocanoe.costs.pipelines.h2.cost_models import (
                build_h2_pipeline_cost_models,
            )

            build_h2_pipeline_cost_models(
                input_path=input_path,
                model_selection_path=args.output_dir
                / f"{variant}_cost_model_selection.csv",
                eos_template_path=args.output_dir / f"{variant}_eos_template.csv",
                opex_coefficient_path=args.output_dir
                / f"{variant}_opex_coefficients.csv",
            )
    (args.output_dir / "manifest.json").write_text(
        json.dumps(
            {
                "config_sha256": hashlib.sha256(args.config.read_bytes()).hexdigest(),
                "model_version": config["model_version"],
                "variants": variants,
                "economic_method": config["economics"]["method"],
                "reference_workbook_sha256": config["reference_sha256"],
                "reference_verified": args.verify_workbook is not None,
            },
            indent=2,
        ),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
