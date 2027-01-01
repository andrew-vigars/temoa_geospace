"""Independent checks against V4 cached values and published investment estimates."""

from pathlib import Path
from xml.etree import ElementTree
from zipfile import ZipFile

import numpy as np
import pytest

from geocanoe.costs.production.methanol import (
    CAPEX,
    FCI,
    PEC,
    REFERENCE,
    candidates,
    hybrid_segments,
    iea_methanol_rate,
    nyari_schemme_fci,
    nyari_variable_rates,
    synthesis_fixed_costs,
    v4_schedule,
)


def test_default_hybrid_fixed_costs_share_five_investment_intervals():
    x, y, peak = hybrid_segments()
    np.testing.assert_allclose(x, [0, 10000, 56234.8646, 316236, 474792, 1000000])
    assert peak == pytest.approx(0.07423, abs=5e-6)
    bills = synthesis_fixed_costs(x)
    np.testing.assert_allclose(bills["hybrid"], 0.025 * y + 3.75604956 * x)
    np.testing.assert_allclose(bills["iea"], 7.41879386 * x)
    assert synthesis_fixed_costs(REFERENCE)["hybrid"] == pytest.approx(17_057_954.98)
    q = np.geomspace(10000, 1000000, 1001)
    # Linear payroll is exact, so only the FCI share contributes chord error.
    np.testing.assert_allclose(
        synthesis_fixed_costs(q)["hybrid"] - np.interp(q, x, bills["hybrid"]),
        0.025 * (nyari_schemme_fci(q) - np.interp(q, x, y)),
        atol=1e-8,
    )


def test_nyari_residual_excludes_upstream_inputs():
    rates = nyari_variable_rates()
    assert rates == pytest.approx(dict(cooling=0.97273257, catalyst=0.45643870))
    assert sum(rates.values()) * REFERENCE == pytest.approx(2_608_237.56)


def test_nyari_schemme_reference_and_interval_scaling():
    q = np.array([0, 10_000, 78_840, 316_236, 474_792, 698_172, 1_000_000, REFERENCE])
    cost = nyari_schemme_fci(q)
    assert cost[0] == 0
    assert cost[-1] == pytest.approx(408.126581e6)
    assert cost[-2] == pytest.approx(224.845e6, rel=1e-5)
    np.testing.assert_allclose(
        np.diff(np.log(cost[1:])) / np.diff(np.log(q[1:])),
        [0.691, 0.691, 0.800, 0.991, 0.991, 0.991],
    )
    for boundary in (316_236, 474_792):
        nearby = nyari_schemme_fci(boundary + np.array([-0.001, 0, 0.001]))
        np.testing.assert_allclose(nearby, nearby[1], rtol=1e-8)
    for invalid in (-1, np.nan, REFERENCE + 1):
        with pytest.raises(ValueError):
            nyari_schemme_fci(invalid)


def test_iea_synthesis_rate_and_crossover():
    rate = iea_methanol_rate()
    assert rate == pytest.approx(220 * 1.3978 * 104.3 / 129.7)
    q = 308971.31
    assert nyari_schemme_fci(q) == pytest.approx(q * rate)


@pytest.mark.parametrize("count", range(4, 11))
def test_hybrid_interpolation(count):
    x, y, peak = hybrid_segments(count)
    assert len(x) == count + 1
    assert x[0] == y[0] == 0
    assert x[1] == 10_000 and x[-1] == 1_000_000
    assert {316_236, 474_792}.issubset(x)
    slopes = np.diff(y) / np.diff(x)
    assert (slopes > 0).all() and slopes[-1] > slopes[-2]
    q = np.geomspace(x[1], x[-1], 100_001)
    error = 1 - np.interp(q, x, y) / nyari_schemme_fci(q)
    assert error.min() >= -1e-12
    assert error.max() == pytest.approx(peak, abs=1e-8)
    assert (peak < 0.02) == (count >= 7)
    assert (peak < 0.01) == (count >= 9)
    assert 1 - np.interp(5000, x, y) / nyari_schemme_fci(5000) == pytest.approx(
        0.192799
    )


def test_hybrid_small_plant_range():
    assert hybrid_segments(7, lower=5000)[2] > 0.02
    assert hybrid_segments(8, lower=5000)[2] < 0.02
    with pytest.raises(ValueError):
        hybrid_segments(3)
    with pytest.raises(ValueError):
        hybrid_segments(7, upper=300_000)


def test_nyari_reference_and_v4_live_cells():
    assert REFERENCE == 1_825_000
    assert PEC == pytest.approx(60_490_000)
    assert CAPEX == pytest.approx(382_296_800)
    assert FCI == pytest.approx(260_065_850.34)
    # D8 is twice D9. D17:D20 and H11 are cached in millions of EUR.
    case = v4_schedule(3_650_000)
    assert case == pytest.approx(
        dict(
            pec=91.6856951082e6,
            capex=579.453593084e6,
            fci=394.186117744e6,
            annual_capital=46.6960810682e6,
            fixed_om=18.5906529436e6,
            unit_cost=17.886776442,
        ),
        rel=1e-9,
    )


def test_all_v4_methanol_chart_observations():
    book = (
        Path(__file__).resolve().parents[1]
        / "data_files/old_files/Copy of Gasoline_model_Draft_V4.xlsx"
    )
    with ZipFile(book) as archive:
        chart = ElementTree.fromstring(archive.read("xl/charts/chart1.xml"))
    series = chart.find(".//{*}ser")

    def values(axis):
        return {
            int(p.attrib["idx"]): float(p.findtext("{*}v"))
            for p in series.findall(f".//{{*}}{axis}Val//{{*}}pt")
        }

    x, y = values("x"), values("y")
    assert len(x) == 40 and x.keys() == y.keys()
    actual = v4_schedule(list(x.values()))["unit_cost"]
    np.testing.assert_allclose(actual, [y[i] for i in x], rtol=1e-10)


def test_fci_bases_and_capacity_convention():
    nyari, alternative = candidates()
    assert nyari(REFERENCE) == pytest.approx(408.126581e6)
    assert alternative.reference_tpy / 8760 == pytest.approx(43663 / 8000)
    assert alternative(alternative.reference_tpy) == pytest.approx(21.551046e6)
    assert alternative(
        2 * alternative.reference_tpy
    ) / alternative.reference_cad == pytest.approx(31.8 / 18.3, rel=0.003)


@pytest.mark.parametrize("count", [4, 7, 9])
def test_cumulative_segments(count):
    for curve in candidates():
        x, y = curve.segments(count)
        assert len(x) == count + 1 and x[0] == y[0] == 0
        slopes = np.diff(y) / np.diff(x)
        assert (slopes > 0).all() and (np.diff(slopes) < 0).all()
        q = np.geomspace(x[1], x[-1], 50001)
        observed = 1 - np.interp(q, x, y) / curve(q)
        assert observed.min() >= -1e-12
        assert observed.max() == pytest.approx(curve.max_error(x), abs=1e-8)
        assert (curve.max_error(x) < 0.02) == (count >= 7)
