"""McCoy & Rubin (2008), single pure CO2 segment. SI internally, absolute pressures."""

import math
import tomllib
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from geocanoe.costs.economics import conversion_basis
from geocanoe.paths import find_project_root

SECONDS = 365 * 86400
TC, PC, OMEGA = 304.1282, 7377300.0, 0.22394
M, R = 0.0440095, 8.314462618


def default_config_path() -> Path:
    return (
        find_project_root()
        / "data_files/models/cost_models/transport/co2_pipeline.toml"
    )


def load_config(path=None):
    cfg = tomllib.loads((path or default_config_path()).read_text(encoding="utf8"))
    if cfg["schema_version"] != 1 or cfg["economics"]["method"] != "shared_policy":
        raise ValueError("Expected schema 1 and shared_policy")
    if not 0 <= cfg["economics"]["annual_om_usd2004_per_km"] < math.inf:
        raise ValueError("Invalid O&M")
    p = cfg["pipeline"]
    if not (
        0 < p["joint_factor"] <= 1
        and 0 < p["design_factor"] <= 1
        and 0
        < p["maximum_pressure_mpa"]
        < p["yield_strength_mpa"] * p["joint_factor"] * p["design_factor"]
    ):
        raise ValueError("Invalid wall sizing parameters")
    r = cfg["reproduction"]
    if not (0 < r["capacity_factor"] <= 1 and 0 < r["capital_recovery_factor"] <= 1):
        raise ValueError("Invalid reproduction factors")
    sizes = np.array(cfg["sizes"])
    if not (
        np.isfinite(sizes).all()
        and (sizes > 0).all()
        and (np.diff(sizes, axis=0) > 0).all()
    ):
        raise ValueError("Sizes must be positive and increasing")
    return cfg


def properties(temp, pressure):
    """Peng-Robinson Z, density (kg/m3), Chung et al. (1988) viscosity (Pa s)."""
    tr, pr = temp / TC, pressure / PC
    k = 0.37464 + 1.54226 * OMEGA - 0.26992 * OMEGA**2
    a = 0.45724 * pr / tr**2 * (1 + k * (1 - math.sqrt(tr))) ** 2
    b = 0.07780 * pr / tr
    roots = np.roots([1, b - 1, a - 3 * b * b - 2 * b, b**3 + b * b - a * b])
    (z,) = [float(x.real) for x in roots if abs(x.imag) < 1e-9 and x.real > b]
    rho = pressure * M / (z * R * temp)
    # Chung eqs. 6 and 10, Table II. Nonpolar, non-associating fluid.
    vc, mw, ts = 94.07, M * 1000, 1.2593 * tr  # cm³/mol, g/mol, reduced T
    collision = (
        1.16145 * ts**-0.14874
        + 0.52487 * math.exp(-0.7732 * ts)
        + 2.16178 * math.exp(-2.43787 * ts)
        - 6.435e-4 * ts**0.14874 * math.sin(18.0323 * ts**-0.76830 - 7.27371)
    )
    dilute = (
        40.785e-7
        * (1 - 0.2756 * OMEGA)
        * math.sqrt(mw * temp)
        / vc ** (2 / 3)
        / collision
    )
    _, a1, a2, a3, a4, a5, a6, a7, a8, a9, a10 = np.array(
        [
            0,
            6.32402,
            0.0012102,
            5.28346,
            6.62263,
            19.7454,
            -1.89992,
            24.2745,
            0.79716,
            -0.23816,
            0.068629,
        ]
    ) + OMEGA * np.array(
        [
            0,
            50.4119,
            -0.0011536,
            254.209,
            38.0957,
            7.63034,
            -12.5367,
            3.44945,
            1.11764,
            0.067695,
            0.34793,
        ]
    )
    y = rho * vc * 1e-6 / (6 * M)
    g1 = (1 - 0.5 * y) / (1 - y) ** 3
    g2 = (a1 * (1 - math.exp(-a4 * y)) / y + a2 * g1 * math.exp(a5 * y) + a3 * g1) / (
        a1 * a4 + a2 + a3
    )
    dense = (
        36.344e-7
        * math.sqrt(mw * TC)
        / vc ** (2 / 3)
        * a7
        * y
        * y
        * g2
        * math.exp(a8 + a9 / ts + a10 / ts**2)
    )
    return z, rho, dilute * (1 / g2 + a6 * y) + dense


@dataclass(frozen=True)
class Segment:
    """Rearrange Eq. 2 as ID^5 = resistance * f_F * mass_flow^2."""

    resistance: float
    roughness: float
    z: float
    density: float
    viscosity: float

    @classmethod
    def create(cls, p, km, inlet, outlet):
        temp = p["temperature_c"] + 273.15
        if not (
            0 < km < math.inf
            and 8.6 <= outlet < inlet <= p["maximum_pressure_mpa"]
            and 273.15 <= temp <= 303.15
            and p["roughness_mm"] > 0
        ):
            raise ValueError("Outside single-segment study range")
        p1, p2 = inlet * 1e6, outlet * 1e6
        avg = 2 / 3 * (p1 + p2 - p1 * p2 / (p1 + p2))
        z, rho, mu = properties(temp, avg)
        v = z * R * temp / M
        budget = v * (p1**2 - p2**2) - 2 * 9.80665 * avg**2 * p["elevation_gain_m"]
        if not budget > 0:
            raise ValueError("Insufficient head for elevation gain")
        return cls(
            64 * v * v * km * 1000 / (math.pi**2 * budget),
            p["roughness_mm"] / 1000,
            z,
            rho,
            mu,
        )

    def friction(self, d, flow):
        re = 4 * flow / (self.viscosity * math.pi * d)
        if not re > 4000:
            raise ValueError("Turbulent flow required")
        x = self.roughness / (3.7 * d)
        term = x + 13 / re
        for _ in range(2):
            term = x - 5.02 / re * math.log10(term)
        return (-4 * math.log10(term)) ** -2

    def solve(self, *, diameter_m=None, flow_kg_s=None):
        """Supply exactly one of internal diameter or mass flow and solve for the other."""
        if (diameter_m is None) == (flow_kg_s is None):
            raise ValueError("Supply one hydraulic input")
        inverse = diameter_m is not None
        given = diameter_m if inverse else flow_kg_s
        if not 0 < given < math.inf:
            raise ValueError("Positive finite hydraulic input required")
        f = 0.003
        for _ in range(50):
            if inverse:
                d = given
                flow = math.sqrt(d**5 / (f * self.resistance))
            else:
                flow = given
                d = (self.resistance * f * flow**2) ** 0.2
            updated = self.friction(d, flow)
            if math.isclose(updated, f, rel_tol=1e-11):
                return flow if inverse else d
            f = updated
        raise ArithmeticError("Friction iteration failed")


def calculate_costs(cfg, km, inlet, outlet):
    """Return all discrete hydraulic limits and costs for one experiment."""
    p = cfg["pipeline"]
    segment = Segment.create(p, km, inlet, outlet)
    conversion = conversion_basis("USD", 2004)
    if conversion["target_currency"] != "CAD2020":
        raise ValueError("CAD2020 required")
    fx = conversion["multiplier"]
    om = cfg["economics"]["annual_om_usd2004_per_km"]
    rows = []
    for nps, od in cfg["sizes"]:
        outside = od * 0.0254
        wall = (
            p["maximum_pressure_mpa"]
            * outside
            / (2 * p["yield_strength_mpa"] * p["joint_factor"] * p["design_factor"])
        )
        d = outside - 2 * wall
        flow = segment.solve(diameter_m=d)
        costs = {
            name: 10**a * km**b * nps**c
            for name, (a, b, c) in cfg["coefficients"].items()
        }
        total = sum(costs.values())
        rows.append(
            dict(
                length_km=km,
                inlet_mpa=inlet,
                minimum_outlet_mpa=outlet,
                nps=nps,
                outside_diameter_in=od,
                wall_mm=wall * 1000,
                inner_diameter_m=d,
                z=segment.z,
                density_kg_m3=segment.density,
                viscosity_pa_s=segment.viscosity,
                velocity_m_s=4 * flow / (math.pi * d * d * segment.density),
                capacity_t_co2_per_year=flow * SECONDS / 1000,
                **{k + "_usd2004": v for k, v in costs.items()},
                **{k + "_cad2020_per_km": v * fx / km for k, v in costs.items()},
                capex_usd2004=total,
                capex_cad2020_per_km=total * fx / km,
                fixed_om_usd2004_per_year=om * km,
                fixed_om_cad2020_per_year_per_km=om * fx,
            )
        )
    return pd.DataFrame(rows)
