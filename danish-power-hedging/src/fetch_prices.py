"""Download DK1 and DK2 day-ahead prices from Energi Data Service (Energinet).

Two datasets are needed because the market moved to 15-minute products:
  * Elspotprices    hourly,     delivery up to 2025-09-30
  * DayAheadPrices  15 minutes, delivery from 2025-10-01

Each request is cached as one raw JSON file in data/raw/, so a rerun only
downloads what is missing. The API answers HTTP 429 with a wait time when the
rate limit is hit; the script waits and retries.

Usage:  python3 src/fetch_prices.py [first_year] [last_date_exclusive]
"""
from __future__ import annotations

import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

API = "https://api.energidataservice.dk/dataset/"
RAW = Path(__file__).resolve().parent.parent / "data" / "raw"
ZONES = ["DK1", "DK2"]
SWITCH = date(2025, 10, 1)  # first delivery day of DayAheadPrices (15-minute MTU)


def _get(dataset: str, params: dict, tries: int = 12) -> dict:
    url = API + dataset + "?" + urllib.parse.urlencode(params)
    for attempt in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "danish-power-hedging/1.0"})
            with urllib.request.urlopen(req, timeout=120) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")
            if e.code == 429:
                m = re.search(r"(\d+) seconds", body)
                wait = int(m.group(1)) + 3 if m else 30 * (attempt + 1)
                print(f"  rate limited, waiting {wait}s", flush=True)
                time.sleep(wait)
                continue
            if e.code >= 500:
                time.sleep(10 * (attempt + 1))
                continue
            raise RuntimeError(f"{e.code} {body[:300]}") from e
        except (urllib.error.URLError, TimeoutError):
            time.sleep(10 * (attempt + 1))
    raise RuntimeError(f"giving up on {url}")


def fetch(dataset: str, start: date, end: date, sort_col: str) -> Path:
    """Fetch [start, end) for DK1 and DK2. Dates are padded by one day on each
    side because the API's start/end are not documented as UTC or local; the
    build step trims to exact local delivery days."""
    RAW.mkdir(parents=True, exist_ok=True)
    out = RAW / f"{dataset}_{start.isoformat()}_{end.isoformat()}.json"
    if out.exists():
        print(f"cached  {out.name}")
        return out
    pad_start = date.fromordinal(start.toordinal() - 1)
    pad_end = date.fromordinal(end.toordinal() + 1)
    params = {
        "start": pad_start.isoformat(),
        "end": pad_end.isoformat(),
        "filter": json.dumps({"PriceArea": ZONES}),
        "sort": f"{sort_col} asc",
        "limit": 0,
    }
    print(f"fetch   {dataset} {start} .. {end}", flush=True)
    data = _get(dataset, params)
    recs = data.get("records", [])
    if not recs:
        raise RuntimeError(f"no records for {dataset} {start}..{end}")
    out.write_text(json.dumps(recs))
    print(f"  {len(recs)} rows", flush=True)
    time.sleep(5)
    return out


def chunks(first_year: int, last_excl: date):
    """Yield (dataset, start, end, sort column) request windows."""
    y = first_year
    while date(y, 1, 1) < min(SWITCH, last_excl):
        s, e = date(y, 1, 1), min(date(y + 1, 1, 1), SWITCH, last_excl)
        yield "Elspotprices", s, e, "HourUTC"
        y += 1
    # 15-minute data: one request per quarter keeps responses small
    s = SWITCH
    while s < last_excl:
        m = s.month + 3
        e = date(s.year + (m - 1) // 12, (m - 1) % 12 + 1, 1)
        e = min(e, last_excl)
        yield "DayAheadPrices", s, e, "TimeUTC"
        s = e


def main(argv: list[str]) -> None:
    first_year = int(argv[1]) if len(argv) > 1 else 2019
    last_excl = date.fromisoformat(argv[2]) if len(argv) > 2 else date(2026, 12, 1)
    for ds, s, e, col in chunks(first_year, last_excl):
        fetch(ds, s, e, col)


if __name__ == "__main__":
    main(sys.argv)
