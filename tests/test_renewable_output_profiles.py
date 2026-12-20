import json
import sqlite3

import pandas as pd
import pytest

from geocanoe.acquisition.era5_renewables import sha256
from geocanoe.analysis.renewables import export_renewable_profiles, weighted_profiles


def test_province_profile_uses_capacity_and_sums_vintages():
    capacity = pd.DataFrame(
        [
            dict(scenario="s", period=2030, region=r, tech="WIND_GEN", capacity=c)
            for r, c in [("a", 1), ("a", 2), ("b", 9), ("c", 0)]
        ]
    )
    profiles = pd.DataFrame(
        [
            dict(region=r, tech="WIND_GEN", month=1, hours=744, factor=f)
            for r, f in [("a", 0.2), ("b", 0.6), ("c", 0)]
        ]
    )
    grid, province = weighted_profiles(
        capacity, profiles, pd.Series({"a": "AB", "b": "AB", "c": "BC"})
    )
    assert len(grid) == 2
    assert province.capacity.item() == 12
    assert province.factor.item() == pytest.approx(0.5)
    assert province.available_mwh.item() == pytest.approx(6 * 744)
    with pytest.raises(ValueError, match="Missing renewable"):
        weighted_profiles(
            capacity, profiles.iloc[:1], pd.Series({"a": "AB", "b": "AB"})
        )
    partial = pd.concat([profiles, profiles.iloc[[0]].assign(month=2, hours=672)])
    with pytest.raises(ValueError, match="Missing renewable profile months"):
        weighted_profiles(capacity, partial, pd.Series({"a": "AB", "b": "AB"}))


def test_export_reads_backend_recorded_in_silver_manifest(tmp_path, monkeypatch):
    xr = pytest.importorskip("xarray")
    pytest.importorskip("h5py")
    pytest.importorskip("h5netcdf")
    import geopandas as gpd

    database = tmp_path / "run.sqlite"
    source = tmp_path / "silver"
    source.mkdir()
    database.with_suffix(".manifest.json").write_text(json.dumps({
        "resolved_gold_configuration": {
            "renewables_bundle_dir": str(source / "temoa_inputs"),
            "gasoline_demand_path": "unused.gpkg",
        }
    }))
    with sqlite3.connect(database) as connection:
        capacity = pd.DataFrame([
            dict(scenario="s", period=2030, region="a", tech="WIND_GEN", capacity=2)
        ])
        capacity.to_sql("output_net_capacity", connection, index=False)
    geography = pd.DataFrame({"region": ["a"], "province": ["AB"]})
    monkeypatch.setattr(gpd, "read_file", lambda *args, **kwargs: geography)
    hashes = {}
    for month in range(1, 13):
        path = source / f"month_{month:02}.nc"
        dataset = xr.Dataset(
            {"wind_cf": (("time", "region"), [[0.5]])},
            coords={"time": [pd.Timestamp(2018, month, 1)], "region": ["a"]},
        )
        dataset.to_netcdf(path, engine="h5netcdf")
        hashes[path.name] = sha256(path)
    (source / "manifest.json").write_text(json.dumps({
        "netcdf_engine": "h5netcdf", "monthly_sha256": hashes,
    }))
    open_dataset = xr.open_dataset

    def open_h5netcdf(path, *, engine):
        assert engine == "h5netcdf"
        return open_dataset(path, engine=engine)

    monkeypatch.setattr(xr, "open_dataset", open_h5netcdf)
    report = export_renewable_profiles(database, tmp_path)
    assert report["status"] == "success"
    result = pd.read_csv(tmp_path / "renewable_profiles" / "province_monthly.csv")
    assert result["month"].tolist() == list(range(1, 13))
    assert result["factor"].eq(0.5).all()
