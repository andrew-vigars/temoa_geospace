"""Methanol synthesis investment and operating costs for Gold and comparisons.

Monetary amounts are whole currency units. Capacity is t/year at 8,760 h.
"""

from dataclasses import dataclass

import numpy as np

from geocanoe.costs.economics import model_conversion

# Nyári et al. (2020), Table A4, final column in millions of 2018 EUR.
EQUIPMENT_MEUR = {
    "Heat exchanger network": 19.34,
    "Distillation columns": 4.68,
    "Compressors": 17.95,
    "Flash separators": 0.42,
    "Reactor": 16.43,
    "Gas furnace": 1.67,
}
REFERENCE = 5_000 * 365
DEFAULT_HYBRID_SEGMENTS = 5
REFERENCE_STAFF_COST = 56 * (60_000 + 18_000)
FIXED_FCI_SHARE = 0.015 + 0.005 + 0.005
SCHEMME_BREAKS = (316_236, 474_792)
SCHEMME_EXPONENTS = (0.691, 0.800, 0.991)
PEC = sum(EQUIPMENT_MEUR.values()) * 1e6
CAPEX = 6.32 * PEC  # Eq. 14 includes start-up, R&D and working capital.
FCI = CAPEX / 1.47  # Eq. 17


def v4_schedule(q):
    """Reproduce the Methanol sheet, D4:D22 and H4:H11. Only for comparison."""
    q = np.asarray(q, dtype=float)
    if not np.all(np.isfinite(q) & (q > 0)):
        raise ValueError("V4 unit costs require positive finite output")
    scale = q / REFERENCE
    # V4 extends the exponent to the entire purchased equipment basket.
    purchased = PEC * scale**0.6
    total = 6.32 * purchased
    fixed = total / 1.47
    annual = total * 0.07 / (1 - 1.07**-30)
    staffing = REFERENCE_STAFF_COST * scale
    om = staffing + FIXED_FCI_SHARE * fixed
    return dict(
        pec=purchased,
        capex=total,
        fci=fixed,
        annual_capital=annual,
        fixed_om=om,
        unit_cost=(annual + om) / q,
    )


@dataclass(frozen=True)
class Investment:
    """A synthesis fixed capital scenario in real 2020 CAD."""

    name: str
    reference_tpy: float
    reference_cad: float
    exponent: float

    def __call__(self, q):
        q = np.asarray(q, dtype=float)
        if not np.all(np.isfinite(q) & (q >= 0)):
            raise ValueError("Capacity must be finite and nonnegative")
        return self.reference_cad * (q / self.reference_tpy) ** self.exponent

    def segments(self, count, lower=10_000, upper=1_000_000):
        """Return capacity and cumulative investment endpoints including zero."""
        if type(count) is not int or count < 2 or not 0 < lower < upper < np.inf:
            raise ValueError("Need two or more segments and ordered positive bounds")
        x = np.r_[0.0, np.geomspace(lower, upper, count)]
        return x, self(x)

    def max_error(self, x):
        """Exact maximum relative chord shortfall on [x[1], x[-1]]."""
        # On a positive interval the minimum of (m*q+b)/C(q) occurs at
        # q = exponent*b / ((1-exponent)*m). The origin interval is separate.
        y = self(x)
        m = np.diff(y[1:]) / np.diff(x[1:])
        b = y[1:-1] - m * x[1:-1]
        q = self.exponent * b / ((1 - self.exponent) * m)
        return float(np.max(1 - (m * q + b) / self(q)))


def nyari_schemme_fci(q):
    """Exploratory synthesis FCI in CAD 2020, with q in nameplate t/year.

    Schemme Tables A-60/A-62 cover 78,840–698,172 t/year. Extend the
    outer exponents to the screening limits and the Nyári reference only.
    This continuous cost function is independent of the Gold encoder.
    """
    q = np.asarray(q, dtype=float)
    if not np.all(np.isfinite(q) & (q >= 0) & (q <= REFERENCE)):
        raise ValueError("Expected capacity between zero and the Nyári reference")
    lower, upper = SCHEMME_BREAKS
    small, medium, large = SCHEMME_EXPONENTS
    reference_cad = FCI * model_conversion("EUR", 2018)["multiplier"]
    # Each band starts at the cost reached by the preceding band going down.
    return (
        reference_cad
        * (np.maximum(q, upper) / REFERENCE) ** large
        * (np.clip(q, lower, upper) / upper) ** medium
        * (np.minimum(q, lower) / lower) ** small
    )


def iea_methanol_rate():
    """2026 annex p. 8, 2025 synthesis including distillation, CAD2020 per t/year."""
    # USD price year inferred as for H2_PLANT. No electrolyser or annual O&M.
    return 220.0 * model_conversion("USD", 2025)["multiplier"]


def hybrid_segments(count=DEFAULT_HYBRID_SEGMENTS, lower=10_000, upper=1_000_000):
    """Cumulative CAD2020 knots and peak relative shortfall from lower to upper.

    Pin both engineering breaks. Within each power-law band the relative
    chord error depends only on endpoint ratio. Equal ratios minimize the
    peak for a fixed interval count. Refine the worst band first.
    """
    if type(count) is not int or count < 4:
        raise ValueError("Need an origin segment and at least one per scaling band")
    if not 0 < lower < SCHEMME_BREAKS[0] or not SCHEMME_BREAKS[1] < upper <= REFERENCE:
        raise ValueError(
            "Positive range must span both breaks and end by the reference"
        )
    bounds = np.array([lower, *SCHEMME_BREAKS, upper], dtype=float)
    d = np.array(SCHEMME_EXPONENTS)
    intervals = np.ones(3, dtype=int)

    def errors():
        # Evaluate the worst point on each normalized chord from 1 to r.
        log_ratio = np.diff(np.log(bounds)) / intervals
        slope = np.expm1(d * log_ratio) / np.expm1(log_ratio)
        peak = d * (1 - slope) / ((1 - d) * slope)
        return 1 - (1 + slope * (peak - 1)) / peak**d

    for _ in range(count - 4):
        intervals[errors().argmax()] += 1
    bands = [
        np.geomspace(left, right, n + 1)[1:]
        for left, right, n in zip(bounds[:-1], bounds[1:], intervals, strict=True)
    ]
    x = np.concatenate(([0.0, lower], *bands))
    return x, nyari_schemme_fci(x), float(errors().max())


def nyari_variable_rates():
    """Residual CAD2020 per tonne produced, Nyári Tables 2 and 5, Eq. 19."""
    # Treat catalyst density as particle density and deduct bed voids once.
    bed_m3 = 4000 * np.pi * (0.1 / 2) ** 2 * 12
    load_kg = bed_m3 * (1 - 0.68) * 1500
    factor = model_conversion("EUR", 2018)["multiplier"] / REFERENCE
    return dict(cooling=1_131_214 * factor, catalyst=load_kg * 8.8 / 3 * factor)


def payroll_rate():
    """V4 proportional staffing, annual CAD2020 per tonne/year of capacity."""
    return REFERENCE_STAFF_COST * model_conversion("EUR", 2018)["multiplier"] / REFERENCE


def synthesis_fixed_costs(q):
    """Alternative annual CAD2020 bills at nameplate q, including idle plants.

    Evaluate at hybrid_segments() capacities to share the investment knots.
    Only the hybrid uses V4 proportional staffing and Nyári Eq. 18.
    """
    fci = nyari_schemme_fci(q)
    q = np.asarray(q, dtype=float)
    return dict(
        hybrid=FIXED_FCI_SHARE * fci + payroll_rate() * q,
        iea=0.03 * iea_methanol_rate() * q,
    )


def candidates():
    """Compare FCI on a common hourly nameplate basis, without site adjustments."""
    nyari = FCI * model_conversion("EUR", 2018)["multiplier"]
    # Pratschner et al. (2023), Tables 3 and 5. Preserve published hourly rate.
    alternative = 18.3e6 * model_conversion("EUR", 2022)["multiplier"]
    return (
        Investment("Nyári / V4", REFERENCE, nyari, 0.60),
        Investment("Pratschner", 43_663 * 8760 / 8000, alternative, 0.80),
    )
