"""Single-tech investment choices from Bronze through the Gold table encoder."""

import shutil

import numpy as np
import pandas as pd
import pytest

from geocanoe.config.model_config import H2ProductionConfig
from geocanoe.costs.production.h2 import silver
from geocanoe.costs.production.prepare import prepare
from geocanoe.schema import h2_production as gold


@pytest.fixture
def plants(tmp_path, monkeypatch):
    config = tmp_path / "h2_production.toml"
    shutil.copyfile(silver.default_config_path(), config)
    monkeypatch.setattr(silver, "default_config_path", lambda: config)
    monkeypatch.setattr(
        silver, "silver_path", lambda: tmp_path / "silver/production.json"
    )
    prepare(config)
    silver.build()
    return {
        "efficiency": pd.DataFrame(
            dict(
                region=["R0", "R1"],
                tech="H2_PLANT",
                input_comm="elc",
                output_comm="h2",
                vintage=2025,
                efficiency=1 / 51.2,
            )
        )
    }


def test_only_base_year_published(plants):
    folder = silver.default_config_path().parent / "prepared/current/h2"
    assert set(pd.read_csv(folder / "iea_linear.csv").scenario) == {
        "base_2025", "steps_2030"
    }
    data, _ = silver.load()
    assert set(data["rates"]) == {"base_2025"}
    assert gold.selection(H2ProductionConfig())["iea_case"] == "base_2025"


def test_plant_prices(plants):
    source = [1920, 2210, 2500]
    for level, usd in zip(["low", "middle", "high"], source, strict=True):
        rate = usd * 1.3978 * 104.3 / 129.7
        for form, shape, count in [
            ("linear", "ALK", 8),
            ("piecewise-linear", "ALK", 4),
            ("piecewise-linear", "PEM", 8),
        ]:
            db = plants.copy()
            settings = H2ProductionConfig(form, level, shape, count)
            gold.apply_costs(db, settings, 2025, gold.selection(settings))
            assert len(db["cost_fixed"]) == 2
            assert "cost_fixed_eos" not in db
            np.testing.assert_allclose(
                db["cost_fixed"].cost, rate * 0.03 * 51200 / 8760
            )
            if form == "linear":
                assert "cost_invest_eos" not in db
                np.testing.assert_allclose(db["cost_invest"].cost, rate * 51200 / 8760)
            else:
                assert "cost_invest" not in db
                segments = db["cost_invest_eos"]
                assert len(segments) == count * 2
                for _, frame in segments.groupby("region"):
                    assert frame.iloc[0].cost_lower == 0
                    assert frame.iloc[-1].capacity_upper == pytest.approx(
                        1000 * 8760 / 51.2
                    )
                    anchor = frame[np.isclose(frame.capacity_upper, 20 * 8760 / 51.2)]
                    assert anchor.cost_upper.item() == pytest.approx(rate * 20000)
            with pytest.raises(ValueError, match="Conflicting"):
                gold.apply_costs(db, settings, 2025, gold.selection(settings))


def test_stale_silver_rejected(plants):
    silver.silver_path().write_text("{}")
    with pytest.raises(ValueError, match="Stale"):
        gold.selection(H2ProductionConfig())
