"""Compute monthly aggregates and headline numbers, then render index.html.

The page embeds only monthly sums (a few kB); the browser simulator applies
the same linear formula as model.unit_costs. Reference results computed here
are embedded too, and the page checks itself against them on load.
"""
from __future__ import annotations

import json
from pathlib import Path

import model

ROOT = Path(__file__).resolve().parent.parent
PRICES = ROOT / "data" / "prices_hourly.csv"
TEMPLATE = ROOT / "src" / "template.html"
OUT_HTML = ROOT / "index.html"
OUT_JSON = ROOT / "data" / "results.json"

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
PERIODS = [(2019, 2026), (2019, 2021), (2022, 2023), (2024, 2026), (2025, 2026)]


def label(key: str) -> str:
    y, m = key.split("-")
    return f"{MONTHS[int(m) - 1]} {y}"


def period_summary(months: list[model.Month], lo: int, hi: int, h: float = 1.0) -> dict:
    sub = [m for m in months if lo <= m.year <= hi]
    un, d1, d2 = model.unit_costs(sub, h)
    basis = [a - b for a, b in zip(d1, d2)]  # extra cost of the DK1 index vs DK2, EUR/MWh
    imax = max(range(len(sub)), key=lambda i: basis[i])
    imin = min(range(len(sub)), key=lambda i: basis[i])
    return {
        "unhedged": model.summary(sub, un, un), "dk1": model.summary(sub, d1, un),
        "dk2": model.summary(sub, d2, un),
        "mv_dk1": model.min_variance_ratio(sub, 1), "mv_dk2": model.min_variance_ratio(sub, 2),
        "basis_max": {"month": sub[imax].key, "value": basis[imax], "eur": basis[imax] * sub[imax].energy},
        "basis_min": {"month": sub[imin].key, "value": basis[imin], "eur": basis[imin] * sub[imin].energy},
        "basis_sd": model.std(basis),
    }


def compute() -> dict:
    hours = model.read_prices(PRICES)
    model.attach_load(hours)
    months = model.build_months(hours)

    spreads = [model.price_gap(h) for h in hours]
    sep = [abs(s) >= model.DECOUPLED_EUR for s in spreads]
    by_hour = [[0, 0] for _ in range(24)]
    by_year: dict[int, list[int]] = {}
    for h, s, d in zip(hours, spreads, sep):
        by_hour[h.local.hour][0] += d
        by_hour[h.local.hour][1] += 1
        v = by_year.setdefault(h.local.year, [0, 0, 0, 0.0])
        v[0] += d
        v[1] += abs(s) >= model.ANY_DIFF_EUR
        v[2] += 1
        v[3] += abs(s)
    hour_share = [a / b for a, b in by_hour]
    sep_spreads = [abs(s) for s, d in zip(spreads, sep) if d]

    month_rows = []
    for m in months:
        sp = m.spreads
        month_rows.append({
            "k": m.key, "y": m.year, "n": m.hours, "e": round(m.energy, 6), "a": round(m.cost, 4),
            "g1": round(m.g1, 4), "g2": round(m.g2, 4), "lb": round(m.lbar, 9),
            "dec": round(sum(abs(s) >= model.DECOUPLED_EUR for s in sp) / len(sp), 4),
            "any": round(sum(abs(s) >= model.ANY_DIFF_EUR for s in sp) / len(sp), 4),
            "up": round(sum(s >= model.DECOUPLED_EUR for s in sp) / len(sp), 4),
            "sp": round(sum(sp) / len(sp), 3),
        })

    periods = {f"{lo}-{hi}": period_summary(months, lo, hi) for lo, hi in PERIODS}
    top = max(month_rows, key=lambda r: r["dec"])
    stats = {
        "first": label(months[0].key), "last": label(months[-1].key), "n_months": len(months),
        "n_hours": len(hours),
        "sep_share": sum(sep) / len(sep),
        "by_year": {y: {"sep": a / n, "any": b / n, "mean_abs": c / n} for y, (a, b, n, c) in sorted(by_year.items())},
        "dk2_above_share": sum(s >= model.DECOUPLED_EUR for s in spreads) / len(spreads),
        "dk1_above_share": sum(s <= -model.DECOUPLED_EUR for s in spreads) / len(spreads),
        "mean_spread": sum(spreads) / len(spreads),
        "mean_abs_spread_when_sep": sum(sep_spreads) / len(sep_spreads),
        "p95_abs_spread_when_sep": model.percentile(sep_spreads, 0.95),
        "hour_share": hour_share,
        "peak_hour": max(range(24), key=lambda i: hour_share[i]),
        "low_hour": min(range(24), key=lambda i: hour_share[i]),
        "annual_mwh": model.ANNUAL_MWH,
        "avg_mw": sum(h.load for h in hours) / len(hours),
        "max_sep_month": label(top["k"]), "max_sep_month_share": top["dec"],
        "periods": periods,
    }
    return {"months": month_rows, "stats": stats}


def eur(x: float, d: int = 1) -> str:
    return f"€{x:,.{d}f}" if x >= 0 else f"−€{-x:,.{d}f}"


def pct(x: float, d: int = 0) -> str:
    return f"{100 * x:.{d}f}%"


def render(res: dict) -> str:
    s = res["stats"]
    by = s["by_year"]
    full, recent = s["periods"]["2019-2026"], s["periods"]["2025-2026"]
    crisis, early = s["periods"]["2022-2023"], s["periods"]["2019-2021"]
    left = lambda p, k: 1 - p[k]["effectiveness"]  # noqa: E731
    subs = {
        "FIRST": s["first"], "LAST": s["last"], "NMONTHS": str(s["n_months"]),
        "SEP_SHARE": pct(s["sep_share"]),
        "SEP_2019": pct(by[2019]["sep"]), "SEP_2024": pct(by[2024]["sep"]),
        "SEP_2025": pct(by[2025]["sep"]), "SEP_2026": pct(by[2026]["sep"]),
        "ANY_2024": pct(by[2024]["any"]), "ANY_2026": pct(by[2026]["any"]),
        "MABS_2024": eur(by[2024]["mean_abs"], 2), "MABS_2026": eur(by[2026]["mean_abs"], 2),
        "MABS_2022": eur(by[2022]["mean_abs"], 2),
        "DK2_ABOVE": pct(s["dk2_above_share"]), "DK1_ABOVE": pct(s["dk1_above_share"]),
        "MEAN_SPREAD_TEXT": f"{eur(abs(s['mean_spread']), 2)}/MWh {'below' if s['mean_spread'] < 0 else 'above'} DK1",
        "ABS_SPREAD_SEP": eur(s["mean_abs_spread_when_sep"], 1),
        "P95_SPREAD_SEP": eur(s["p95_abs_spread_when_sep"], 0),
        "PEAK_HOUR": f"{s['peak_hour']:02d}:00", "PEAK_HOUR_SHARE": pct(s["hour_share"][s["peak_hour"]]),
        "LOW_HOUR": f"{s['low_hour']:02d}:00", "LOW_HOUR_SHARE": pct(s["hour_share"][s["low_hour"]]),
        "MAX_SEP_MONTH": s["max_sep_month"], "MAX_SEP_MONTH_SHARE": pct(s["max_sep_month_share"]),
        "RISK_UN": eur(full["unhedged"]["risk"]), "RISK_DK1": eur(full["dk1"]["risk"]),
        "RISK_DK2": eur(full["dk2"]["risk"]),
        "LEFT_DK1": pct(left(full, "dk1"), 1), "LEFT_DK2": pct(left(full, "dk2"), 1),
        "R_LEFT_DK1": pct(left(recent, "dk1"), 1), "R_LEFT_DK2": pct(left(recent, "dk2"), 1),
        "R_RISK_DK1": eur(recent["dk1"]["risk"]), "R_RISK_DK2": eur(recent["dk2"]["risk"]),
        "R_RATIO": f"{left(recent, 'dk1') / left(recent, 'dk2'):.1f}",
        "C_LEFT_DK1": pct(left(crisis, "dk1"), 1), "C_LEFT_DK2": pct(left(crisis, "dk2"), 1),
        "E_LEFT_DK1": pct(left(early, "dk1"), 1), "E_LEFT_DK2": pct(left(early, "dk2"), 1),
        "BMAX_MONTH": label(full["basis_max"]["month"]), "BMAX": eur(full["basis_max"]["value"]),
        "BMAX_EUR": eur(full["basis_max"]["eur"] / 1000, 0) + "k",
        "BMIN_MONTH": label(full["basis_min"]["month"]), "BMIN": eur(-full["basis_min"]["value"]),
        "R_BMAX_MONTH": label(recent["basis_max"]["month"]), "R_BMAX": eur(recent["basis_max"]["value"]),
        "WORST_DK1_MONTH": label(full["dk1"]["worst"][0]["month"]),
        "WORST_DK1_OVER": eur(full["dk1"]["worst"][0]["overrun"]),
        "WORST_DK2_OVER": eur(full["dk2"]["worst"][0]["overrun"]),
        "MV_DK1": pct(full["mv_dk1"]), "MV_DK2": pct(full["mv_dk2"]),
        "R_MV_DK1": pct(recent["mv_dk1"]), "R_MV_DK2": pct(recent["mv_dk2"]),
        "ANNUAL_GWH": f"{s['annual_mwh'] / 1000:.0f}", "AVG_MW": f"{s['avg_mw']:.2f}",
        "THRESH": eur(1.0, 0),
    }
    html = TEMPLATE.read_text()
    for k, v in subs.items():
        html = html.replace("%%" + k + "%%", str(v))
    ref = {p: {k: {"avg": v[k]["avg_cost"], "risk": v[k]["risk"]} for k in ("unhedged", "dk1", "dk2")}
           for p, v in s["periods"].items()}
    data = {"months": res["months"], "ref": ref}
    html = html.replace("/*DATA*/null", json.dumps(data, separators=(",", ":")))
    assert "%%" not in html, "unfilled placeholder: " + html[html.index("%%"):html.index("%%") + 30]
    return html


if __name__ == "__main__":
    res = compute()
    OUT_JSON.write_text(json.dumps(res["stats"], indent=2, default=str))
    OUT_HTML.parent.mkdir(parents=True, exist_ok=True)
    OUT_HTML.write_text(render(res))
    st = res["stats"]
    print(json.dumps({k: v for k, v in st.items() if k not in ("hour_share", "periods")}, indent=1, default=str))
    for p, v in st["periods"].items():
        print(p, {k: (round(v[k]["risk"], 2), round(1 - v[k]["effectiveness"], 4)) for k in ("unhedged", "dk1", "dk2")},
              "basis max", v["basis_max"], "min", v["basis_min"])
