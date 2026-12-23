"""Turn the raw Energinet downloads into one checked hourly price table.

Output: data/prices_hourly.csv with columns
    utc       start of the delivery hour, UTC (ISO 8601)
    local     same instant in Europe/Copenhagen (ISO 8601 with offset)
    dk1, dk2  day-ahead price, EUR/MWh, to 4 decimals: the mean of four prices
              in cents is a multiple of 0.0025, and 3 decimals would distort it

From 2025-10-01 the day-ahead market clears in 15-minute periods. The hourly
value is the plain mean of the four quarter-hours, which is exactly the
settlement price of a load that is flat within the hour (the load model in
this project is hourly). An hour is kept only if all four quarters exist.

The script fails if any delivery hour in the requested local-time window is
missing for either zone, so gaps cannot pass silently.
"""
from __future__ import annotations

import csv
import json
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
OUT = ROOT / "data" / "prices_hourly.csv"
CPH = ZoneInfo("Europe/Copenhagen")
UTC = timezone.utc


def _utc(s: str) -> datetime:
    return datetime.fromisoformat(s).replace(tzinfo=UTC)


def expected_hours(first_day: date, last_day_excl: date) -> list[datetime]:
    """All UTC hour starts between local midnight of first_day and local
    midnight of last_day_excl. DST days give 23 or 25 hours."""
    t0 = datetime.combine(first_day, datetime.min.time(), CPH).astimezone(UTC)
    t1 = datetime.combine(last_day_excl, datetime.min.time(), CPH).astimezone(UTC)
    n = int((t1 - t0).total_seconds() // 3600)
    return [t0 + timedelta(hours=i) for i in range(n)]


def load_raw(raw_dir: Path = RAW) -> dict[datetime, dict[str, float]]:
    hourly: dict[datetime, dict[str, float]] = defaultdict(dict)
    quarters: dict[tuple[datetime, str], list[float]] = defaultdict(list)
    seen: set[tuple[datetime, str]] = set()  # request windows overlap: dedupe across files
    for f in sorted(raw_dir.glob("*.json")):
        recs = json.loads(f.read_text())
        if f.name.startswith("Elspotprices"):
            for r in recs:
                if r["SpotPriceEUR"] is None:
                    continue
                hourly[_utc(r["HourUTC"])][r["PriceArea"]] = float(r["SpotPriceEUR"])
        elif f.name.startswith("DayAheadPrices"):
            for r in recs:
                t = _utc(r["TimeUTC"])
                key = (t, r["PriceArea"])
                if key in seen or r["DayAheadPriceEUR"] is None:
                    continue
                seen.add(key)
                h = t.replace(minute=0)
                quarters[(h, r["PriceArea"])].append(float(r["DayAheadPriceEUR"]))
    for (h, zone), vals in quarters.items():
        if len(vals) == 4:
            hourly[h][zone] = sum(vals) / 4.0
        elif h in hourly and zone in hourly[h]:
            pass  # hourly record already present (overlap at the switch)
        else:
            hourly[h].pop(zone, None)  # incomplete hour: treat as missing
    return hourly


def build(first_day: date, last_day_excl: date, raw_dir: Path = RAW, out: Path = OUT) -> int:
    hourly = load_raw(raw_dir)
    hours = expected_hours(first_day, last_day_excl)
    missing = [h for h in hours if not {"DK1", "DK2"} <= hourly.get(h, {}).keys()]
    if missing:
        sample = ", ".join(m.isoformat() for m in missing[:10])
        raise SystemExit(f"{len(missing)} hours missing, first: {sample}")
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["utc", "local", "dk1", "dk2"])
        for h in hours:
            p = hourly[h]
            w.writerow([h.strftime("%Y-%m-%dT%H:%MZ"), h.astimezone(CPH).isoformat(),
                        f"{p['DK1']:.4f}", f"{p['DK2']:.4f}"])
    return len(hours)


if __name__ == "__main__":
    a = date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else date(2019, 1, 1)
    b = date.fromisoformat(sys.argv[2]) if len(sys.argv) > 2 else date(2026, 12, 1)
    n = build(a, b)
    print(f"wrote {n} hours to {OUT}")
