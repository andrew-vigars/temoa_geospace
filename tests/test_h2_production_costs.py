"""Source values, curve accounting and controlled Bronze publication."""

from io import BytesIO

import numpy as np
import pandas as pd
import pytest

from geocanoe.costs.pipelines.prepared import verify
from geocanoe.costs.production.h2.engineering import (
    default_config_path,
    investment,
    load_config,
)
from geocanoe.costs.production.prepare import audit_supplement, prepare, tables
from geocanoe.schema.pipeline_curves import proportional


@pytest.fixture
def config(tmp_path):
    source = default_config_path()
    path = tmp_path / source.name
    path.write_bytes(source.read_bytes())
    return path


@pytest.fixture
def data(config):
    return {k: pd.read_csv(BytesIO(v)) for k, v in tables(load_config(config)).items()}


def test_installed_price_basis_is_independent_of_projection(data):
    for name, frame in data.items():
        if name == "reksten_equipment.csv":
            assert "equipment_usd2020_per_kw" in frame
            assert "price_year" not in frame
            continue
        assert set(frame.source_currency) == {"USD"}
        assert set(frame.price_year) == {2025}
        assert set(frame.price_year_status) == {"inferred"}
        assert set(zip(frame.scenario, frame.projection_year)) == {
            ("base_2025", 2025),
            ("steps_2030", 2030),
        }


def test_linear_and_raw_equipment(data):
    linear = data["iea_linear.csv"]
    assert list(linear.capex_usd_per_kw) == [1920, 2210, 2500, 1440, 1655, 1870]
    assert set(linear.tech) == {"H2_PLANT"}
    np.testing.assert_allclose(
        linear.fixed_usd_per_kw_year, linear.capex_usd_per_kw * 0.03
    )
    raw = data["reksten_equipment.csv"]
    np.testing.assert_allclose(
        raw.loc[raw.capacity_mw == 20, "equipment_usd2020_per_kw"],
        [616.774194, 546.684831, 576.574566, 369.448134],
    )


def test_totals_slopes_and_diagnostic_fit(data):
    curves = data["piecewise_linear.csv"]
    keys = ["scenario", "level", "shape"]
    assert len(curves) == 12 * 7
    rates = data["iea_linear.csv"].set_index(keys[:2])
    diagnostics = data["linear_fit_diagnostics.csv"].set_index(keys)
    designs = data["installed_designs.csv"].groupby(keys)
    for key, frame in curves.groupby(keys):
        price = rates.loc[key[:2], "capex_usd_per_kw"]
        assert frame.iloc[0].cost_lower_usd == 0
        assert frame.iloc[0].capacity_lower_kw == 0
        assert frame.loc[
            frame.capacity_upper_kw == 20000, "cost_upper_usd"
        ].item() == pytest.approx(price * 20000)
        for dim, unit in [("capacity", "kw"), ("cost", "usd")]:
            np.testing.assert_allclose(
                frame[f"{dim}_lower_{unit}"].values[1:],
                frame[f"{dim}_upper_{unit}"].values[:-1],
            )
        assert (np.diff(frame.slope_usd_per_kw) < 0).all()
        np.testing.assert_allclose(
            frame.cost_upper_usd,
            frame.cost_lower_usd
            + frame.slope_usd_per_kw
            * (frame.capacity_upper_kw - frame.capacity_lower_kw),
        )
        np.testing.assert_allclose(
            frame.fixed_upper_usd_per_year, 0.03 * frame.cost_upper_usd
        )
        group = designs.get_group(key)
        rate = proportional(
            group.capacity_kw.to_numpy(), group.smooth_total_usd.to_numpy()
        )
        assert diagnostics.loc[key, "grid_fit_usd_per_kw"] == pytest.approx(rate)
        np.testing.assert_allclose(group.linear_total_usd, price * group.capacity_kw)


def test_segment_choice_and_year_do_not_refit_price(config):
    cfg = load_config(config)
    base = tables(cfg)
    cfg["segments"] = 4
    alternate = tables(cfg)
    assert {k for k in base if base[k] != alternate[k]} == {"piecewise_linear.csv"}
    assert len(pd.read_csv(BytesIO(alternate["piecewise_linear.csv"]))) == 48
    for p in cfg["reksten"]["shapes"].values():
        delta = 1e-4
        derivative = (
            investment(20 + delta, 2210, p, 20) - investment(20 - delta, 2210, p, 20)
        ) / (2 * delta)
        assert derivative == pytest.approx(investment(20, 2210, p, 20, deriv=True))
        p["beta"] = -1
    assert tables(cfg)["piecewise_linear.csv"] == alternate["piecewise_linear.csv"]


def test_publication_and_review_isolation(config):
    folder = prepare(config)
    before = verify(folder, config)
    assert before["status"] == "screening_only"
    assert before["economics"]["target_currency"] == "CAD2020"
    for path in folder.glob("*.csv"):
        if path.name == "reksten_equipment.csv":
            continue
        frame = pd.read_csv(path)
        assert len(frame.filter(like="_cad2020").columns)
        for col in frame.filter(like="_usd"):
            np.testing.assert_allclose(
                frame[col.replace("_usd", "_cad2020")], frame[col] * 1.3978 * 104.3 / 129.7
            )
    assert verify(prepare(config), config) == before
    variant = config.with_name("sensitivity.toml")
    variant.write_text(config.read_text().replace("middle = 2210", "middle = 2100"))
    assert prepare(variant) != folder
    assert verify(folder, config) == before
    with pytest.raises(ValueError, match="checksum"):
        audit_supplement(config, config, load_config(config))


@pytest.mark.parametrize(
    "old,new",
    [
        ("middle = 2210", "middle = 999"),
        ("segments = 7", "segments = 1"),
        ("equipment = 1016", "equipment = 9999"),
        ("reference_mw = 20", "reference_mw = 0"),
    ],
)
def test_bad_inputs(config, old, new):
    config.write_text(config.read_text().replace(old, new))
    with pytest.raises(ValueError):
        prepare(config)
