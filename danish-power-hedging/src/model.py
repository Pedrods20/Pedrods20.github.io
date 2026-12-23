"""Basis-risk model for a DK2 buyer hedging with a DK1- or DK2-indexed contract.

Setup
-----
* The buyer is a commercial site in DK2 with a known hourly load (synthetic,
  see `shape`). It pays the DK2 day-ahead price for every MWh it consumes.
* It can hedge with a calendar-year baseload fixed-price swap: it pays a fixed
  strike F and receives the floating day-ahead price of the index zone, for a
  constant volume Q MW in every hour of the year.
      hourly cost = L_t * P2_t + Q * (F_z - Pz_t)
* Q = h * (mean load of that year). h is the hedge ratio set in the simulator.
* Strike F_z for year y = time-average day-ahead price of zone z over year y,
  plus an optional premium. That is the fair price in hindsight: no forecast
  skill and no risk premium, so all three strategies have the same expected
  cost and any difference is pure risk (basis and profile), not luck.

Because cost is linear in h, each month reduces to a few sums and the
simulator in the browser evaluates the same formula exactly:
      C_m(h) = A_m + h * Lbar_y * (G_zm + premium_z * N_m)
      A_m  = sum L_t * P2_t        (unhedged cost, EUR)
      G_zm = sum (Fz_y - Pz_t)     (swap payoff per MW, EUR/MW)
      N_m  = hours in the month
"""
from __future__ import annotations

import csv
import math
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

ANNUAL_MWH = 20_000.0  # site consumption, MWh per year (about 2.3 MW average)
DECOUPLED_EUR = 1.0    # |DK2 - DK1| at or above this counts as separated (EUR/MWh)
ANY_DIFF_EUR = 0.01    # any price difference at all (prices are published to the cent)


@dataclass
class Hour:
    local: datetime
    dk1: float
    dk2: float
    load: float = 0.0  # MWh in this hour


def price_gap(hour: Hour) -> float:
    """DK2 - DK1, rounded so a gap of exactly one cent is not lost to binary fractions."""
    return round(hour.dk2 - hour.dk1, 6)


def read_prices(path: Path) -> list[Hour]:
    with path.open() as fh:
        return [Hour(datetime.fromisoformat(r["local"]), float(r["dk1"]), float(r["dk2"]))
                for r in csv.DictReader(fh)]


def shape(t: datetime) -> float:
    """Relative load of a synthetic DK2 commercial site (offices, cold storage).

    Always-on base, a weekday working-day block, a small Saturday block, and a
    winter-peaking seasonal factor. Public holidays are not modelled.
    """
    wd, hr = t.weekday(), t.hour
    s = 0.6
    if wd < 5:
        if 7 <= hr < 18:
            s += 0.6
        elif hr == 6 or 18 <= hr < 20:
            s += 0.3
    elif wd == 5 and 8 <= hr < 14:
        s += 0.2
    doy = t.timetuple().tm_yday
    return s * (1 + 0.12 * math.cos(2 * math.pi * (doy - 15) / 365.25))


def attach_load(hours: list[Hour], annual_mwh: float = ANNUAL_MWH) -> None:
    """Scale the shape so the average hour carries annual_mwh / 8766 MWh."""
    raw = [shape(h.local) for h in hours]
    scale = annual_mwh / 8766.0 / (sum(raw) / len(raw))
    for h, r in zip(hours, raw):
        h.load = r * scale


@dataclass
class Month:
    key: str                 # YYYY-MM (local delivery month)
    year: int
    hours: int = 0
    energy: float = 0.0      # MWh consumed
    cost: float = 0.0        # A_m, unhedged EUR
    g1: float = 0.0          # sum (F1_y - P1_t), EUR per MW of DK1 swap
    g2: float = 0.0          # sum (F2_y - P2_t), EUR per MW of DK2 swap
    lbar: float = 0.0        # mean load of the delivery year, MW
    f1: float = 0.0          # year strike DK1, EUR/MWh
    f2: float = 0.0          # year strike DK2, EUR/MWh
    spreads: list = field(default_factory=list, repr=False)


def build_months(hours: list[Hour]) -> list[Month]:
    years: dict[int, list[Hour]] = {}
    for h in hours:
        years.setdefault(h.local.year, []).append(h)
    strike = {y: (sum(h.dk1 for h in hs) / len(hs), sum(h.dk2 for h in hs) / len(hs),
                  sum(h.load for h in hs) / len(hs)) for y, hs in years.items()}
    months: dict[str, Month] = {}
    for h in hours:
        y = h.local.year
        f1, f2, lbar = strike[y]
        k = f"{y}-{h.local.month:02d}"
        m = months.get(k)
        if m is None:
            m = months[k] = Month(k, y, lbar=lbar, f1=f1, f2=f2)
        m.hours += 1
        m.energy += h.load
        m.cost += h.load * h.dk2
        m.g1 += f1 - h.dk1
        m.g2 += f2 - h.dk2
        m.spreads.append(price_gap(h))
    return [months[k] for k in sorted(months)]


def unit_costs(months: list[Month], h: float, prem1: float = 0.0, prem2: float = 0.0):
    """EUR/MWh per month for (unhedged, DK1-indexed, DK2-indexed)."""
    un, d1, d2 = [], [], []
    for m in months:
        un.append(m.cost / m.energy)
        d1.append((m.cost + h * m.lbar * (m.g1 + prem1 * m.hours)) / m.energy)
        d2.append((m.cost + h * m.lbar * (m.g2 + prem2 * m.hours)) / m.energy)
    return un, d1, d2


def deviations(months: list[Month], costs: list[float]) -> list[float]:
    """Monthly unit cost minus that strategy's energy-weighted cost for the
    delivery year: the budget surprise a buyer would have to explain."""
    by_year: dict[int, list[float]] = {}
    for m, c in zip(months, costs):
        by_year.setdefault(m.year, [0.0, 0.0])
        by_year[m.year][0] += c * m.energy
        by_year[m.year][1] += m.energy
    return [c - by_year[m.year][0] / by_year[m.year][1] for m, c in zip(months, costs)]


def std(xs: list[float]) -> float:
    mu = sum(xs) / len(xs)
    return math.sqrt(sum((x - mu) ** 2 for x in xs) / len(xs))


def summary(months: list[Month], costs: list[float], unhedged: list[float], worst_n: int = 3) -> dict:
    dev = deviations(months, costs)
    dev_u = deviations(months, unhedged)
    energy = sum(m.energy for m in months)
    avg = sum(c * m.energy for m, c in zip(months, costs)) / energy
    var_u = std(dev_u) ** 2
    worst = sorted(range(len(months)), key=lambda i: dev[i], reverse=True)[:worst_n]
    return {
        "avg_cost": avg,
        "risk": std(dev),
        "effectiveness": 1 - std(dev) ** 2 / var_u if var_u else 0.0,
        "worst": [{"month": months[i].key, "cost": costs[i], "overrun": dev[i],
                   "overrun_eur": dev[i] * months[i].energy} for i in worst],
    }


def min_variance_ratio(months: list[Month], zone: int) -> float:
    """Hedge ratio h that minimises the variance of monthly deviations."""
    un = [m.cost / m.energy for m in months]
    per_h = [m.lbar * (m.g1 if zone == 1 else m.g2) / m.energy for m in months]
    u, g = deviations(months, un), deviations(months, per_h)
    mu, mg = sum(u) / len(u), sum(g) / len(g)
    cov = sum((a - mu) * (b - mg) for a, b in zip(u, g))
    var = sum((b - mg) ** 2 for b in g)
    return -cov / var


def percentile(xs: list[float], q: float) -> float:
    s = sorted(xs)
    i = (len(s) - 1) * q
    lo, hi = math.floor(i), math.ceil(i)
    return s[lo] + (s[hi] - s[lo]) * (i - lo)
