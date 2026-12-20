from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from geocanoe.execution.silver import (
    FunctionExecutor,
    SILVER_STAGE_DEPENDENCIES,
    SILVER_STAGE_ORDER,
    ScriptExecutor,
    SilverWorkflowDefinition,
    SilverWorkflowState,
    execute_silver_stage,
    run_silver_workflow,
    validate_requested_stages,
    validate_stage_dependencies,
    validate_workflow_definition,
)


def test_gasoline_basemap_stage_follows_both_inputs() -> None:
    positions = {stage: index for index, stage in enumerate(SILVER_STAGE_ORDER)}

    assert SILVER_STAGE_DEPENDENCIES["gasoline_basemap"] == (
        "gasoline_demand",
        "basemaps",
    )
    assert positions["gasoline_demand"] < positions["gasoline_basemap"]
    assert positions["basemaps"] < positions["gasoline_basemap"]


def test_blocked_atlite_stops_workflow_before_any_stage(monkeypatch) -> None:
    from geocanoe.execution import silver

    def blocked(name):
        assert name == "atlite"
        raise ImportError("DLL load failed: An Application Control policy has blocked this file.")

    monkeypatch.setattr(silver.importlib, "import_module", blocked)
    executed = []
    definition = SilverWorkflowDefinition(
        stage_order=("first", "renewables_atlite"),
        stage_modules={},
        dependencies={"first": (), "renewables_atlite": ("first",)},
        external_dependencies={},
        executors={
            stage: FunctionExecutor(lambda config: executed.append(stage))
            for stage in ("first", "renewables_atlite")
        },
    )
    config = _config()
    config.renewables_enabled = True
    state = SilverWorkflowState.empty()
    with pytest.raises(ImportError, match="preflight.*Application Control") as error:
        run_silver_workflow(config=config, definition=definition, state=state)
    assert isinstance(error.value.__cause__, ImportError)
    assert executed == []
    assert not state.completed_stages


@pytest.mark.parametrize("enabled,stages", [(False, ("renewables_atlite",)), (True, ("basemaps",))])
def test_atlite_preflight_skips_unselected_or_disabled_renewables(monkeypatch, enabled, stages):
    from geocanoe.execution import silver

    def unexpected(name):
        pytest.fail(f"Unexpected dependency import: {name}")

    monkeypatch.setattr(silver.importlib, "import_module", unexpected)
    silver.validate_runtime_dependencies(SimpleNamespace(renewables_enabled=enabled), stages)


def test_preflight_checks_configured_netcdf_backend(tmp_path, monkeypatch):
    from geocanoe.execution import silver

    settings = tmp_path / "renewables.toml"
    settings.write_text('netcdf_engine = "h5netcdf"\n')
    config = SimpleNamespace(renewables_enabled=True, renewables_config=str(settings))
    imports = []

    def blocked(name):
        imports.append(name)
        if name == "h5py":
            raise ImportError("DLL blocked")

    monkeypatch.setattr(silver.importlib, "import_module", blocked)
    with pytest.raises(ImportError, match="h5netcdf.*h5py.*DLL blocked"):
        silver.validate_runtime_dependencies(config, ("renewables_atlite",))
    assert imports == ["atlite", "h5netcdf", "h5py"]


def test_basemaps_follow_nrn_road_preparation() -> None:
    assert SILVER_STAGE_DEPENDENCIES["basemaps"] == ("roads",)
    assert SILVER_STAGE_ORDER.index("roads") < SILVER_STAGE_ORDER.index("basemaps")


def test_aboriginal_lands_stage_follows_basemaps() -> None:
    positions = {stage: index for index, stage in enumerate(SILVER_STAGE_ORDER)}

    assert SILVER_STAGE_DEPENDENCIES["aboriginal_lands"] == ("basemaps",)
    assert positions["basemaps"] < positions["aboriginal_lands"]


def test_nhn_impedance_stage_follows_hydrography() -> None:
    positions = {stage: index for index, stage in enumerate(SILVER_STAGE_ORDER)}

    assert SILVER_STAGE_DEPENDENCIES["nhn_impedance"] == ("hydrography",)
    assert positions["hydrography"] < positions["nhn_impedance"]


def test_population_impedance_stage_follows_basemaps() -> None:
    positions = {stage: index for index, stage in enumerate(SILVER_STAGE_ORDER)}

    assert SILVER_STAGE_DEPENDENCIES["population_impedance"] == ("basemaps",)
    assert positions["basemaps"] < positions["population_impedance"]


def test_pipeline_edge_impedance_follows_graph_and_evidence() -> None:
    positions = {stage: index for index, stage in enumerate(SILVER_STAGE_ORDER)}
    dependencies = SILVER_STAGE_DEPENDENCIES["pipeline_edge_impedance"]

    assert dependencies == (
        "adjacency",
        "aboriginal_lands",
        "population_impedance",
        "nhn_impedance",
    )
    assert all(
        positions[dependency] < positions["pipeline_edge_impedance"]
        for dependency in dependencies
    )


def _config() -> SimpleNamespace:
    return SimpleNamespace(
        source_path=Path("profile.toml"),
        study_area=SimpleNamespace(label="test"),
    )


def _definition(
    first,
    second,
    *,
    second_dependencies: tuple[str, ...] = ("first",),
) -> SilverWorkflowDefinition:
    stages = ("first", "second")
    return SilverWorkflowDefinition(
        stage_order=stages,
        stage_modules={stage: f"example.{stage}" for stage in stages},
        dependencies={"first": (), "second": second_dependencies},
        external_dependencies={stage: () for stage in stages},
        executors={
            "first": FunctionExecutor(first),
            "second": FunctionExecutor(second),
        },
    )


def test_workflow_executes_in_dependency_order_and_records_history() -> None:
    calls: list[str] = []
    definition = _definition(
        lambda _config: calls.append("first") or "one",
        lambda _config: calls.append("second") or "two",
    )
    state = SilverWorkflowState.empty()

    results = run_silver_workflow(
        config=_config(),
        definition=definition,
        state=state,
    )

    assert calls == ["first", "second"]
    assert results == {"first": "one", "second": "two"}
    assert [record["status"] for record in state.history] == [
        "completed",
        "completed",
    ]


def test_workflow_stops_on_failure_and_preserves_completed_state() -> None:
    def fail(_config) -> None:
        raise RuntimeError("stage failed")

    definition = _definition(lambda _config: "one", fail)
    state = SilverWorkflowState.empty()

    with pytest.raises(RuntimeError, match="stage failed"):
        run_silver_workflow(
            config=_config(),
            definition=definition,
            state=state,
        )

    assert state.completed_stages == {"first"}
    assert [record["status"] for record in state.history] == [
        "completed",
        "failed",
    ]
    assert state.history[-1]["exception_type"] == "RuntimeError"


def test_config_independent_stage_is_called_without_argument() -> None:
    calls: list[str] = []
    definition = SilverWorkflowDefinition(
        stage_order=("only",),
        stage_modules={"only": "example.only"},
        dependencies={"only": ()},
        external_dependencies={"only": ()},
        executors={
            "only": FunctionExecutor(
                lambda: calls.append("only") or 42,
                pass_config=False,
            )
        },
    )
    state = SilverWorkflowState.empty()

    result = execute_silver_stage(
        "only",
        config=_config(),
        definition=definition,
        state=state,
    )

    assert result == 42
    assert calls == ["only"]


def test_stage_dependency_must_be_complete() -> None:
    definition = _definition(lambda _config: None, lambda _config: None)

    with pytest.raises(RuntimeError, match="first"):
        validate_stage_dependencies(
            "second",
            definition,
            SilverWorkflowState.empty(),
        )


@pytest.mark.parametrize(
    "requested",
    [
        ("unknown",),
        ("first", "first"),
        ("second", "first"),
    ],
)
def test_requested_stages_reject_invalid_sequences(
    requested: tuple[str, ...],
) -> None:
    with pytest.raises(ValueError):
        validate_requested_stages(requested, ("first", "second"))


def test_workflow_definition_rejects_dependency_after_consumer() -> None:
    definition = _definition(
        lambda _config: None,
        lambda _config: None,
        second_dependencies=(),
    )
    definition = SilverWorkflowDefinition(
        stage_order=definition.stage_order,
        stage_modules=definition.stage_modules,
        dependencies={"first": ("second",), "second": ()},
        external_dependencies=definition.external_dependencies,
        executors=definition.executors,
    )

    with pytest.raises(ValueError, match="must precede"):
        validate_workflow_definition(definition)


def test_workflow_definition_rejects_missing_script(tmp_path: Path) -> None:
    definition = SilverWorkflowDefinition(
        stage_order=("script",),
        stage_modules={"script": "example.script"},
        dependencies={"script": ()},
        external_dependencies={"script": ()},
        executors={"script": ScriptExecutor(tmp_path / "missing.py")},
    )

    with pytest.raises(FileNotFoundError, match="missing.py"):
        validate_workflow_definition(definition)


def test_existing_renewable_basemaps_validate_profile_and_geometry(tmp_path):
    import geopandas as gpd
    from shapely.geometry import box
    from geocanoe.execution.silver import validate_existing_renewable_basemaps

    config = SimpleNamespace(
        study_area=SimpleNamespace(label="sample", provinces=["ON"]),
        basemaps=SimpleNamespace(
            geographic_resolutions_deg=[],
            projected_resolutions_km=[25],
            keep_method="centroid",
        ),
    )
    path = tmp_path / "sample_basemap_25km_centroid.gpkg"
    frame = gpd.GeoDataFrame(
        {
            "region": ["R0"],
            "study_area": ["sample"],
            "province_codes": ["ON"],
            "grid_type": ["projected"],
            "keep_method": ["centroid"],
            "resolution_km": [25],
        },
        geometry=[box(0, 0, 25000, 25000)],
        crs=3347,
    )
    frame.to_file(path, layer="regions")
    assert validate_existing_renewable_basemaps(config, tmp_path) == [path]
    config.study_area.provinces = ["BC"]
    with pytest.raises(ValueError, match="province_codes"):
        validate_existing_renewable_basemaps(config, tmp_path)
    config.study_area.provinces = ["ON"]
    frame["region"] = None
    frame.to_file(path, layer="regions")
    with pytest.raises(ValueError, match="regions/resolution"):
        validate_existing_renewable_basemaps(config, tmp_path)


def test_resume_option_is_explicit():
    from geocanoe.execution.silver import parse_args

    assert not parse_args([]).reuse_existing_basemaps
    assert parse_args(
        ["--stages", "renewables_atlite", "--reuse-existing-basemaps"]
    ).reuse_existing_basemaps


def test_retired_legacy_inputs_are_not_registered():
    from geocanoe.execution import silver

    assert "legacy_inputs" not in silver.STAGE_MODULE_NAMES
    assert "legacy_inputs" not in silver.SILVER_STAGE_ORDER
    assert "legacy_inputs" not in silver.SILVER_STAGE_DEPENDENCIES
    assert "legacy_inputs" not in silver.EXTERNAL_INPUT_DEPENDENCIES


def test_atb_subset_is_registered_before_renewable_conversion():
    from geocanoe.execution import silver
    modules = silver.import_stage_modules(silver.STAGE_MODULE_NAMES)
    executors = silver.build_stage_executors(modules)
    assert silver.SILVER_STAGE_ORDER.index('atb_subset') < silver.SILVER_STAGE_ORDER.index('renewables_atlite')
    assert 'atb_subset' in silver.SILVER_STAGE_DEPENDENCIES['renewables_atlite']
    assert executors['atb_subset'].callable is modules['atb_subset'].run_atb_subset_build
