"""Evaluate published equipment curves and anchored installed capital in source USD."""

from pathlib import Path
import tomllib
import numpy as np
from geocanoe.paths import find_project_root


def default_config_path():
    return (
        find_project_root()
        / "data_files/models/cost_models/production/h2_production.toml"
    )


def load_config(path: Path):
    cfg = tomllib.loads(path.read_text(encoding="utf-8"))
    lo, ref, hi = (
        cfg["minimum_positive_knot_mw"],
        cfg["reference_mw"],
        cfg["maximum_mw"],
    )
    grid = np.asarray(cfg["design_mw"], dtype=float)
    if not (
        grid.ndim == 1
        and grid.size >= 3
        and np.isfinite(grid).all()
        and np.all(np.diff(grid) > 0)
        and 0 < lo == grid[0] < ref < hi == grid[-1]
        and ref in grid
    ):
        raise ValueError(
            "Design grid must increase from the positive knot to the maximum and include the reference"
        )
    knots(cfg["segments"], lo, hi, ref)
    iea = cfg["iea"]
    if (
        iea["source_currency"] != "USD"
        or type(iea["price_year"]) is not int
        or iea["price_year"] <= 0
        or iea["price_year_status"] not in {"inferred", "reported"}
        or not iea["price_year_evidence"]
    ):
        raise ValueError("Expected a documented USD price basis")
    if not (
        0 <= iea["fixed_om_fraction"] < 1
        and 0 < iea["stack_hours"] < np.inf
        and iea["cases"]
    ):
        raise ValueError("Invalid IEA operating inputs")
    for case in iea["cases"].values():
        if not (
            0 < case["low"] <= case["middle"] <= case["high"] < np.inf
            and 0 < case["lhv_efficiency"] <= 1
            and 2000 <= case["year"] <= 2030
        ):
            raise ValueError("Invalid scenario range, efficiency or year")
    shapes = cfg["reksten"]["shapes"]
    if set(shapes) != {"ALK", "PEM"}:
        raise ValueError("Expected ALK and PEM scale references")
    for p in shapes.values():
        if not (
            np.isfinite(list(p.values())).all()
            and 0 < p["equipment"] <= p["installed"]
            and 0 < p["alpha"] < 1
            and p["k0"] > 0
            and p["k"] > 0
        ):
            raise ValueError("Invalid equipment share or scale coefficients")
    return cfg


def equipment(kw, year, p):
    """Reksten Eq. 1, USD2020 per electrical kW. Excludes installation."""
    return (p["k0"] + p["k"] * np.asarray(kw, dtype=float) ** (p["alpha"] - 1)) * (
        year / 2020
    ) ** p["beta"]


def investment(mw, price, p, reference_mw, *, deriv=False):
    """Return thousands of USD or marginal USD/kW. Learning cancels in the ratio."""
    q = np.asarray(mw, dtype=float)
    if not np.isfinite(q).all() or np.any(q < 0) or (deriv and np.any(q == 0)):
        raise ValueError(
            "Capacity must be finite and nonnegative, positive for marginal cost"
        )
    k, h, b, s = p["k0"], p["k"], p["alpha"], p["equipment"] / p["installed"]
    a = h * 1000 ** (b - 1)
    w = s / (k + a * reference_mw ** (b - 1))
    return price * (
        (1 - s + w * k) * (1 if deriv else q)
        + w * a * (b * q ** (b - 1) if deriv else q**b)
    )


def knots(n, lo, hi, ref):
    """Use the Phase 8.8 log spacing while retaining zero and the reference."""
    if type(n) is not int or n < 2 or not 0 < lo < ref < hi < np.inf:
        raise ValueError("Need at least two segments and ordered positive bounds")
    if n == 2:
        return np.array([0.0, ref, hi])
    count = min(
        range(1, n - 1),
        key=lambda i: max(np.log(ref / lo) / i, np.log(hi / ref) / (n - 1 - i)),
    )
    return np.r_[
        0, np.geomspace(lo, ref, count + 1), np.geomspace(ref, hi, n - count)[1:]
    ]
