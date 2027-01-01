"""Phase 9.2.1 synthesis-only comparisons. No changes to Gold.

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
    staffing = 56 * scale * (60_000 + 18_000)
    om = staffing + (0.015 + 0.005 + 0.005) * fixed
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
    lower, upper = 316_236, 474_792
    reference_cad = FCI * model_conversion("EUR", 2018)["multiplier"]
    # Each band starts at the cost reached by the preceding band going down.
    return (
        reference_cad
        * (np.maximum(q, upper) / REFERENCE) ** 0.991
        * (np.clip(q, lower, upper) / upper) ** 0.800
        * (np.minimum(q, lower) / lower) ** 0.691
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
