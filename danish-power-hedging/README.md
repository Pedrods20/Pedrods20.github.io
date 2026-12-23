# Danish Power Portfolio Risk: Hedging Across DK1 and DK2

**How much price risk stays with a buyer that consumes in DK2 but hedges with a contract indexed to DK1?**

## Executive Summary

For a synthetic DK2 commercial buyer, a full-volume DK1 baseload swap left **2.6 times the residual monthly budget variance** of a local DK2 swap from January 2025 to November 2026 (6.3% versus 2.4% of unhedged variance). A buyer choosing between the two indices can use that gap to assess the risk reduction offered by a local swap and test how much a local premium would add to cost.

Across **95 months (69,384 hours) of observed Energinet day-ahead prices from January 2019 to November 2026**, a full-volume DK1 swap reduces monthly budget volatility (standard deviation of monthly unit cost minus annual strategy cost) for a synthetic 20 GWh/year DK2 commercial site from **€43.1/MWh** unhedged to **€8.3/MWh** (leaving **3.7%** of unhedged variance), compared with **€5.4/MWh** (**1.6%** residual variance) under a local DK2 swap. Swap strikes use each delivery year’s realised average day-ahead price. The comparison isolates the effect of the hedge index and load shape at equal benchmark energy cost.

### Key Findings

| Metric | Jan 2019–Nov 2026 | Jan 2025–Nov 2026 | Interpretation |
|---|---|---|---|
| Hours separated (`\|DK2 − DK1\| ≥ €1/MWh`) | 30% | 40% (2025), 56% (2026 to Nov) | Material price gaps became more frequent |
| Hours with any price gap (`≥ €0.01/MWh`) | — | 72% (2025), 87% (2026 to Nov) | Cent-level separation increased after the coupling change |
| Monthly risk: unhedged / DK1 / DK2 | €43.1 / €8.3 / €5.4 /MWh | €35.4 / €8.9 / €5.5 /MWh | DK1 removes level risk; DK2 removes basis risk |
| Residual unhedged variance (DK1 vs. DK2) | 3.7% vs. 1.6% | 6.3% vs. 2.4% | The DK1 proxy hedge left 2.6 times as much residual variance as DK2 in 2025–2026 |
| Worst 1-month DK1 extra cost vs. DK2 | €13.3/MWh (Nov 2022, ~€23k) | €13.0/MWh (Feb 2026) | The DK1 strategy can cost more than DK2 in individual months |
| Best 1-month DK1 saving vs. DK2 | €37.5/MWh (Jul 2022) | €6.5/MWh (Apr 2026) | The cost difference can favour either index |

* **Price separation became more frequent:** Hours with `|DK2 − DK1| ≥ €1/MWh` climbed from **20%** in 2019 and **24%** in 2024 to **56%** from January to November 2026, peaking in **November 2026 (84%)** and at **16:00 local time (36%)**.
* **Near-zero mean masks tail exposure:** Over the full sample, DK2 averaged **€0.72/MWh below DK1**, yet separated hours averaged **€20.1/MWh** in absolute spread (95th percentile: **€74/MWh**).
* **Profile vs. basis decomposition:** Because the DK2 swap eliminates cross-zonal basis, its remaining **1.6%** variance (2019–2026) isolates pure **load-profile risk** against a flat baseload block. The difference in residual variance reflects both cross-zonal basis variance and its covariance with the DK2 residual.

---

## Market Context and Methodology

Denmark clears in two bidding zones linked by the Great Belt HVDC interconnector: **DK1** (Jutland and Funen, connected to Norway, Sweden, Germany, the Netherlands, and Great Britain) and **DK2** (Zealand, Copenhagen, and Bornholm, connected to Sweden and Germany). Cross-zonal transmission constraints can separate day-ahead prices. The study tracks their frequency across the transition to Nordic flow-based market coupling (first delivery 30 October 2024). The analysis is descriptive.

### Model Specification

* **Hourly settlement:**
  `Hourly cost = L_t × P_DK2,t + Q × (F_z − P_z,t)`, where `Q = h × annual mean load (MW)` and `h` is the hedge ratio.
* **Fair-in-hindsight benchmark strike (`F_z`):** Set to the realised time-weighted average day-ahead price of zone `z` in each delivery year (plus an optional DK2 contract premium in the simulator). This removes forecasting skill and risk premia so average unit cost is identical across strategies at zero premium, isolating pure risk.
* **Risk and effectiveness:** Monthly risk is the population standard deviation of `(monthly unit cost − annual strategy unit cost)`. Hedge effectiveness equals `1 − Var(hedged) / Var(unhedged)`.
* **Synthetic C&I load (`20 GWh/year`, ~`2.28 MW` average):** Comprises a baseload floor, a weekday daytime block (07:00–18:00, with shoulders at 06:00 and 18:00–20:00), a short Saturday block (08:00–14:00), and a winter-peaking cosine seasonal factor. Load is known ex ante; public holidays are not modelled.
* **Quarter-hour transition:** From 1 October 2025, 15-minute day-ahead prices (`DayAheadPrices`) are averaged to hourly values in `Europe/Copenhagen` local time, which is exact for a load flat within each hour.
* **Explicit exclusions:** Network tariffs, energy taxes, supplier margins, balancing/imbalance charges, collateral, and credit costs are excluded. Real forward strikes are quoted ex ante and embed market risk premia and bid–ask spreads.

---

## Reproducibility and Repository Structure

Requires **Python 3.11+** (standard library only; zero external dependencies).

```bash
python3 src/fetch_prices.py 2019 2026-12-01      # fetch and cache raw JSON in data/raw/
python3 src/build_prices.py 2019-01-01 2026-12-01 # build gap-checked hourly CSV
python3 src/build_site.py                         # compute data/results.json and render index.html
python3 -m unittest discover -s tests -v          # run unit tests
```

The Energi Data Service API rate-limits bulk requests (`HTTP 429` with retry delay); `fetch_prices.py` honours the wait header, caches responses locally, and skips existing files on reruns.

| Path | Role |
|---|---|
| `src/fetch_prices.py` | Downloads `Elspotprices` (hourly, through 2025-09-30) and `DayAheadPrices` (15-minute, from 2025-10-01) |
| `src/build_prices.py` | Averages quarter-hours to hours, converts to `Europe/Copenhagen` time, and fails on any missing hour |
| `src/model.py` | Synthetic load shape, calendar-year baseload swap settlement, monthly cost series, and variance metrics |
| `src/build_site.py`, `src/template.html` | Generates `data/results.json` and the static interactive report (`index.html`) with an on-load JS-vs-Python self-check |
| `tests/test_model.py` | Verifies 23/25-hour DST transitions, 15-minute aggregation, gap detection, hand-calculated hedge math, energy balance, and linear settlement equivalence |

---

## Data Sources and Licence

* **Source:** Energinet ([energidataservice.dk](https://www.energidataservice.dk/)), datasets *Elspotprices* and *DayAheadPrices*, used under the [Energi Data Service terms of use](https://www.energidataservice.dk/terms-and-conditions) (**CC BY 4.0**). The analysis aggregates quarter-hour prices to hourly values and combines them with a synthetic load profile.
* **Scope note:** Spot prices are observed; the commercial load profile is synthetic. This study is independent research and is not affiliated with Energinet.
