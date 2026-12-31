from __future__ import annotations

from pathlib import Path

import pytest

from geocanoe.config import load_model_config


PROJECT_ROOT = Path(__file__).resolve().parents[1]
MODEL_CONFIG_PATH = PROJECT_ROOT / "registry" / "model.toml"
BASELINE_SCENARIO_PATH = (
    PROJECT_ROOT / "registry" / "scenarios" / "baseline.toml"
)


def test_legacy_pipeline_forms_load_as_piecewise_linear(tmp_path):
    scenario = tmp_path / "legacy.toml"
    scenario.write_text(
        '[scenario]\nid = "legacy"\n[pipeline_costs]\n'
        'capex_form = "concave"\nh2_fixed_om_form = "concave"\n',
        encoding="utf-8",
    )
    costs = load_model_config(MODEL_CONFIG_PATH, scenario).pipeline_costs
    assert costs.capex_form == costs.h2_fixed_om_form == "piecewise-linear"


def test_scenario_can_disable_individual_transport_technologies(tmp_path: Path) -> None:
    scenario = tmp_path / "local_h2.toml"
    scenario.write_text(
        '[scenario]\nid = "local-h2"\n[transport_modes]\n'
        'disabled_technologies = ["H2_PIPE", "H2_TRUCK"]\n',
        encoding="utf-8",
    )
    config = load_model_config(MODEL_CONFIG_PATH, scenario)
    assert config.transport_modes.disabled_technologies == ("H2_PIPE", "H2_TRUCK")
    assert load_model_config(MODEL_CONFIG_PATH).transport_modes.disabled_technologies == ()


@pytest.mark.parametrize("value", ['"H2_PIPE"', '[1]', '[""]', '["H2_PIPE", "H2_PIPE"]'])
def test_invalid_disabled_transport_settings(tmp_path: Path, value: str) -> None:
    scenario = tmp_path / "invalid.toml"
    scenario.write_text(
        '[scenario]\nid = "invalid"\n[transport_modes]\n'
        f'disabled_technologies = {value}\n',
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="disabled_technologies"):
        load_model_config(MODEL_CONFIG_PATH, scenario)


def test_committed_model_registry_is_single_period_2025_to_2050() -> None:
    config = load_model_config(MODEL_CONFIG_PATH, BASELINE_SCENARIO_PATH)

    assert config.time.start_year == 2025
    assert config.time.end_year == 2050
    assert config.time.period_years == 25
    assert config.emissions.projection_method == "constant"
    assert config.emissions.policy == "none"
    assert config.emissions.price_per_tonne == 0
    assert config.emissions.fallback_gasoline_emission_factor == 0
    assert config.finance.global_discount_rate == 0.03
    assert config.finance.default_loan_rate == 0.03
    assert config.storage.requirement == "none"
    assert config.storage.minimum_cumulative_activity == 0.0
    assert config.basemap.grid_type == "projected"
    assert config.basemap.resolution == 25.0
    assert config.transport_modes.roads_enabled is True
    assert config.transport_modes.pipelines_enabled is True
    assert config.transport_modes.transmission_enabled is False
    assert config.pipeline_costs.impedance_scope == "eos_capex_only"
    assert load_model_config(MODEL_CONFIG_PATH).pipeline_costs.impedance_scope == "eos_capex_only"
    assert config.pipeline_costs.penalty_profile == "literature_screening_v1"
    assert config.pipeline_costs.eos_stack_counts == {
        "CO2_PIPE": 1,
        "GSL_PIPE": 1,
        "H2_PIPE": 1,
        "METOH_PIPE": 1,
    }
    assert config.scenario.scenario_id == "baseline-25km"


@pytest.mark.parametrize(
    ("filename", "scenario_id", "co2_stacks", "roads_enabled"),
    [
        ("net_zero.toml", "net-zero-25km", 1, True),
        ("net_zero_co2_4x.toml", "net-zero-co2-4x", 4, True),
        ("net_zero_co2_5x.toml", "net-zero-co2-5x", 5, True),
        (
            "net_zero_co2_4x_no_trucks.toml",
            "nz-co2-4x-no-truck",
            4,
            False,
        ),
        ("net_zero_co2_5x_no_trucks.toml", "nz-co2-5x-no-truck", 5, False),
    ],
)
def test_net_zero_pipeline_scenarios(
    tmp_path: Path,
    filename: str,
    scenario_id: str,
    co2_stacks: int,
    roads_enabled: bool,
) -> None:
    scenario = PROJECT_ROOT / "registry/scenarios" / filename
    if filename not in {"baseline.toml", "net_zero.toml"}:
        scenario = tmp_path / filename
        storage = ('[storage]\nrequirement="minimum_cumulative_activity"\n'
                   'minimum_cumulative_activity=6800000000\n') if filename.startswith('net_zero') else ''
        scenario.write_text(
            f'[scenario]\nid="{scenario_id}"\n' + storage +
            f'[transport_modes]\nroads_enabled={str(roads_enabled).lower()}\n'
            f'[pipeline_costs.eos_stack_counts]\nCO2_PIPE={co2_stacks}\n', encoding='utf-8')
    config = load_model_config(MODEL_CONFIG_PATH, scenario)

    assert config.scenario.scenario_id == scenario_id
    if filename == "net_zero.toml":
        assert config.storage.requirement == "minimum_point_source_fraction"
        assert config.storage.point_source_fraction == 0.75
        assert config.storage.minimum_cumulative_activity == 0
    else:
        assert config.storage.requirement == "minimum_cumulative_activity"
        assert config.storage.minimum_cumulative_activity == 6_800_000_000.0
    assert config.transport_modes.roads_enabled is roads_enabled
    assert config.transport_modes.pipelines_enabled is True
    assert config.pipeline_costs.eos_stack_counts == {
        "CO2_PIPE": co2_stacks,
        "GSL_PIPE": 1,
        "H2_PIPE": 1,
        "METOH_PIPE": 1,
    }


@pytest.mark.parametrize(
    ("filename", "scenario_id", "co2_stacks", "roads_enabled"),
    [
        ("baseline.toml", "baseline-25km", 1, True),
        ("baseline_co2_4x.toml", "baseline-co2-4x", 4, True),
        ("baseline_co2_5x.toml", "baseline-co2-5x", 5, True),
        (
            "baseline_co2_4x_no_trucks.toml",
            "base-co2-4x-no-truck",
            4,
            False,
        ),
        ("baseline_co2_5x_no_trucks.toml", "base-co2-5x-no-truck", 5, False),
    ],
)
def test_baseline_pipeline_scenarios(
    tmp_path: Path,
    filename: str,
    scenario_id: str,
    co2_stacks: int,
    roads_enabled: bool,
) -> None:
    scenario = PROJECT_ROOT / "registry/scenarios" / filename
    if filename not in {"baseline.toml", "net_zero.toml"}:
        scenario = tmp_path / filename
        storage = ('[storage]\nrequirement="minimum_cumulative_activity"\n'
                   'minimum_cumulative_activity=6800000000\n') if filename.startswith('net_zero') else ''
        scenario.write_text(
            f'[scenario]\nid="{scenario_id}"\n' + storage +
            f'[transport_modes]\nroads_enabled={str(roads_enabled).lower()}\n'
            f'[pipeline_costs.eos_stack_counts]\nCO2_PIPE={co2_stacks}\n', encoding='utf-8')
    config = load_model_config(MODEL_CONFIG_PATH, scenario)

    assert config.scenario.scenario_id == scenario_id
    assert config.storage.requirement == "none"
    assert config.storage.minimum_cumulative_activity == 0.0
    assert config.transport_modes.roads_enabled is roads_enabled
    assert config.transport_modes.pipelines_enabled is True
    assert config.pipeline_costs.eos_stack_counts == {
        "CO2_PIPE": co2_stacks,
        "GSL_PIPE": 1,
        "H2_PIPE": 1,
        "METOH_PIPE": 1,
    }


def test_scenario_overrides_global_model_defaults(tmp_path: Path) -> None:
    scenario_path = tmp_path / "required-storage.toml"
    scenario_path.write_text(
        """[scenario]
id = "required-storage"
description = "Require cumulative storage activity"

[storage]
requirement = "minimum_cumulative_activity"
minimum_cumulative_activity = 7_500_000_000
""",
        encoding="utf-8",
    )

    config = load_model_config(MODEL_CONFIG_PATH, scenario_path)

    assert config.time.period_years == 25
    assert config.emissions.projection_method == "constant"
    assert config.storage.requirement == "minimum_cumulative_activity"
    assert config.storage.minimum_cumulative_activity == 7_500_000_000.0
    assert config.scenario.scenario_id == "required-storage"


def test_scenario_overrides_basemap_resolution(tmp_path: Path) -> None:
    scenario_path = tmp_path / "coarse-resolution.toml"
    scenario_path.write_text(
        """[scenario]
id = "coarse-resolution"
description = "Build Gold from the 40km provinces_only basemap"

[basemap]
grid_type = "projected"
resolution = 40
""",
        encoding="utf-8",
    )

    config = load_model_config(MODEL_CONFIG_PATH, scenario_path)

    assert config.basemap.grid_type == "projected"
    assert config.basemap.resolution == 40.0
    assert config.scenario.scenario_id == "coarse-resolution"


@pytest.mark.parametrize(
    ("roads_enabled", "pipelines_enabled"),
    [(False, True), (True, False), (False, False)],
)
def test_scenario_overrides_transport_mode_switches(
    tmp_path: Path,
    roads_enabled: bool,
    pipelines_enabled: bool,
) -> None:
    scenario_path = tmp_path / "transport-switches.toml"
    scenario_path.write_text(
        f'''[scenario]
id = "transport-switches"

[transport_modes]
roads_enabled = {str(roads_enabled).lower()}
pipelines_enabled = {str(pipelines_enabled).lower()}
''',
        encoding="utf-8",
    )

    config = load_model_config(MODEL_CONFIG_PATH, scenario_path)

    assert config.transport_modes.roads_enabled is roads_enabled
    assert config.transport_modes.pipelines_enabled is pipelines_enabled


def test_model_registry_rejects_nonboolean_transport_switch(tmp_path: Path) -> None:
    source = MODEL_CONFIG_PATH.read_text(encoding="utf-8")
    path = tmp_path / "invalid-transport-switch.toml"
    path.write_text(
        source.replace("roads_enabled = true", 'roads_enabled = "no"', 1),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="roads_enabled"):
        load_model_config(path)


@pytest.mark.parametrize(
    "scope",
    ["none", "eos_capex_only", "all_km_dependent"],
)
def test_scenario_overrides_pipeline_impedance_scope(
    tmp_path: Path,
    scope: str,
) -> None:
    scenario_path = tmp_path / f"pipeline-{scope}.toml"
    scenario_path.write_text(
        f'''[scenario]
id = "pipeline-costs"

[pipeline_costs]
impedance_scope = "{scope}"
''',
        encoding="utf-8",
    )

    config = load_model_config(MODEL_CONFIG_PATH, scenario_path)

    assert config.pipeline_costs.impedance_scope == scope


def test_model_registry_rejects_invalid_pipeline_impedance_scope(
    tmp_path: Path,
) -> None:
    source = MODEL_CONFIG_PATH.read_text(encoding="utf-8")
    path = tmp_path / "invalid-pipeline-scope.toml"
    path.write_text(
        source.replace(
            'impedance_scope = "eos_capex_only"',
            'impedance_scope = "capex_and_magic"',
            1,
        ),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="impedance_scope"):
        load_model_config(path)


def test_penalty_profile_overlay_works_with_older_model_registry(tmp_path: Path) -> None:
    source = MODEL_CONFIG_PATH.read_text(encoding="utf-8")
    model_path = tmp_path / "old-model.toml"
    model_path.write_text(source.replace('penalty_profile = "literature_screening_v1"\n', ""), encoding="utf-8")
    scenario_path = tmp_path / "morgan.toml"
    scenario_path.write_text(
        '[scenario]\nid = "morgan"\n[pipeline_costs]\npenalty_profile = "morgan_screening_v1"\n',
        encoding="utf-8",
    )
    assert load_model_config(model_path, scenario_path).pipeline_costs.penalty_profile == "morgan_screening_v1"


def test_scenario_overrides_one_pipeline_eos_stack_count(
    tmp_path: Path,
) -> None:
    scenario_path = tmp_path / "triple-co2-pipeline.toml"
    scenario_path.write_text(
        '''[scenario]
id = "triple-co2"

[pipeline_costs.eos_stack_counts]
CO2_PIPE = 3
''',
        encoding="utf-8",
    )

    config = load_model_config(MODEL_CONFIG_PATH, scenario_path)

    assert config.pipeline_costs.eos_stack_counts == {
        "CO2_PIPE": 3,
        "GSL_PIPE": 1,
        "H2_PIPE": 1,
        "METOH_PIPE": 1,
    }


@pytest.mark.parametrize("invalid_count", [0, -1, True, 1.5])
def test_model_registry_rejects_invalid_pipeline_eos_stack_count(
    tmp_path: Path,
    invalid_count: object,
) -> None:
    source = MODEL_CONFIG_PATH.read_text(encoding="utf-8")
    rendered_count = str(invalid_count).lower()
    path = tmp_path / "invalid-pipeline-stack-count.toml"
    path.write_text(
        source.replace("CO2_PIPE = 1", f"CO2_PIPE = {rendered_count}", 1),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="CO2_PIPE"):
        load_model_config(path)


def test_model_registry_loads_minimum_cumulative_storage_policy(
    tmp_path: Path,
) -> None:
    source = MODEL_CONFIG_PATH.read_text(encoding="utf-8")
    configured = source.replace(
        'requirement = "none"',
        'requirement = "minimum_cumulative_activity"',
        1,
    ).replace(
        "minimum_cumulative_activity = 0",
        "minimum_cumulative_activity = 7_500_000_000",
        1,
    )
    path = tmp_path / "model.toml"
    path.write_text(configured, encoding="utf-8")

    config = load_model_config(path)

    assert config.storage.requirement == "minimum_cumulative_activity"
    assert config.storage.minimum_cumulative_activity == 7_500_000_000.0


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ("end_year = 2050", "end_year = 2025", "end_year"),
        (
            'requirement = "none"',
            'requirement = "target"',
            "requirement",
        ),
        (
            'projection_method = "constant"',
            'projection_method = "linear"',
            "projection_method",
        ),
        (
            "minimum_cumulative_activity = 0",
            "minimum_cumulative_activity = -1.0",
            "nonnegative",
        ),
        (
            "global_discount_rate = 0.03",
            "global_discount_rate = 1.0",
            "rate",
        ),
        (
            'grid_type = "projected"',
            'grid_type = "utm"',
            "grid_type",
        ),
        (
            "resolution = 25",
            "resolution = 0",
            "resolution",
        ),
    ],
)
def test_model_registry_rejects_invalid_settings(
    tmp_path: Path,
    old: str,
    new: str,
    message: str,
) -> None:
    source = MODEL_CONFIG_PATH.read_text(encoding="utf-8")
    path = tmp_path / "invalid-model.toml"
    path.write_text(source.replace(old, new, 1), encoding="utf-8")

    with pytest.raises(ValueError, match=message):
        load_model_config(path)


@pytest.mark.parametrize("value", ["0", "-0.1", "1.01", "75", "inf", "nan", "true"])
def test_invalid_point_source_storage_fraction(tmp_path, value):
    overlay = tmp_path / "fraction.toml"
    overlay.write_text(
        '[scenario]\nid="fraction"\n[storage]\n'
        'requirement="minimum_point_source_fraction"\n'
        f'point_source_fraction={value}\nminimum_cumulative_activity=0\n'
    )
    with pytest.raises(ValueError, match="point_source_fraction"):
        load_model_config(MODEL_CONFIG_PATH, overlay)


def test_fractional_storage_rejects_conflicting_absolute_target(tmp_path):
    overlay = tmp_path / "fraction.toml"
    overlay.write_text(
        '[scenario]\nid="fraction"\n[storage]\n'
        'requirement="minimum_point_source_fraction"\n'
        'point_source_fraction=0.75\nminimum_cumulative_activity=1\n'
    )
    with pytest.raises(ValueError, match="minimum_cumulative_activity"):
        load_model_config(MODEL_CONFIG_PATH, overlay)


@pytest.mark.parametrize("enabled", [True, False])
def test_transmission_override_with_older_model_defaults(tmp_path, enabled):
    base = tmp_path / "model.toml"
    base.write_text(MODEL_CONFIG_PATH.read_text(encoding="utf-8").replace(
        "transmission_enabled = false\n", ""), encoding="utf-8")
    assert load_model_config(base).transport_modes.transmission_enabled is False
    scenario = tmp_path / "transmission.toml"
    scenario.write_text('[scenario]\nid="transmission"\n[transport_modes]\n'
                        f'transmission_enabled={str(enabled).lower()}\n', encoding="utf-8")
    assert load_model_config(base, scenario).transport_modes.transmission_enabled is enabled


@pytest.mark.parametrize("value", ['"false"', '0', '[]'])
def test_transmission_switch_rejects_nonboolean_values(tmp_path, value):
    scenario = tmp_path / "invalid.toml"
    scenario.write_text('[scenario]\nid="invalid"\n[transport_modes]\n'
                        f'transmission_enabled={value}\n', encoding="utf-8")
    with pytest.raises(ValueError, match="transmission_enabled"):
        load_model_config(MODEL_CONFIG_PATH, scenario)
