"""Run with:  python3 -m unittest discover -s tests -v"""
import json
import random
import sys
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
import build_prices  # noqa: E402
import model  # noqa: E402
from model import Hour  # noqa: E402

CPH = ZoneInfo("Europe/Copenhagen")


class TestPriceGap(unittest.TestCase):
    def test_hourly_means_keep_a_one_cent_gap(self):
        # Means 10.0025 and 10.0125: three decimals would turn the gap into 0.009 or 0.011.
        with tempfile.TemporaryDirectory() as d:
            raw = Path(d) / "raw"
            raw.mkdir()
            recs = []
            for zone, quarters in (("DK1", (10.0, 10.0, 10.0, 10.01)), ("DK2", (10.01, 10.01, 10.01, 10.02))):
                for hh in build_prices.expected_hours(date(2025, 10, 2), date(2025, 10, 3)):
                    for q, price in enumerate(quarters):
                        recs.append({"TimeUTC": hh.replace(minute=15 * q, tzinfo=None).isoformat(),
                                     "PriceArea": zone, "DayAheadPriceEUR": price})
            (raw / "DayAheadPrices_x.json").write_text(json.dumps(recs))
            out = Path(d) / "p.csv"
            build_prices.build(date(2025, 10, 2), date(2025, 10, 3), raw, out)
            gaps = [model.price_gap(h) for h in model.read_prices(out)]
            self.assertEqual(gaps, [0.01] * 24)

    def test_a_gap_of_exactly_one_cent_counts(self):
        # 50.03 - 50.02 is 0.00999... in binary, below the 0.01 threshold
        gap = model.price_gap(Hour(datetime(2025, 1, 1), 50.02, 50.03))
        self.assertGreaterEqual(gap, model.ANY_DIFF_EUR)


class TestCalendar(unittest.TestCase):
    def test_dst_days_have_23_and_25_hours(self):
        self.assertEqual(len(build_prices.expected_hours(date(2026, 3, 29), date(2026, 3, 30))), 23)
        self.assertEqual(len(build_prices.expected_hours(date(2026, 10, 25), date(2026, 10, 26))), 25)
        self.assertEqual(len(build_prices.expected_hours(date(2026, 1, 1), date(2027, 1, 1))), 8760)
        self.assertEqual(len(build_prices.expected_hours(date(2024, 1, 1), date(2025, 1, 1))), 8784)

    def test_quarter_hours_average_to_hourly_and_gaps_fail(self):
        with tempfile.TemporaryDirectory() as d:
            raw = Path(d) / "raw"
            raw.mkdir()
            recs = []
            # local day 2025-10-02 = UTC 2025-10-01T22:00 .. 2025-10-02T21:45
            for zone, base in (("DK1", 10.0), ("DK2", 20.0)):
                for hh in build_prices.expected_hours(date(2025, 10, 2), date(2025, 10, 3)):
                    for q in range(4):
                        recs.append({"TimeUTC": hh.replace(minute=15 * q, tzinfo=None).isoformat(),
                                     "PriceArea": zone, "DayAheadPriceEUR": base + q})
            (raw / "DayAheadPrices_x.json").write_text(json.dumps(recs))
            out = Path(d) / "p.csv"
            self.assertEqual(build_prices.build(date(2025, 10, 2), date(2025, 10, 3), raw, out), 24)
            row = out.read_text().splitlines()[1].split(",")
            self.assertEqual((row[2], row[3]), ("11.5000", "21.5000"))  # mean of base+0..3
            # the same records in a second, overlapping download must not double-count
            (raw / "DayAheadPrices_y.json").write_text(json.dumps(recs))
            build_prices.build(date(2025, 10, 2), date(2025, 10, 3), raw, out)
            self.assertEqual(out.read_text().splitlines()[1].split(",")[2:], ["11.5000", "21.5000"])
            (raw / "DayAheadPrices_y.json").unlink()
            # drop one quarter: that hour must be reported missing
            (raw / "DayAheadPrices_x.json").write_text(json.dumps(recs[1:]))
            with self.assertRaises(SystemExit):
                build_prices.build(date(2025, 10, 2), date(2025, 10, 3), raw, out)


def flat_hours(prices):
    """One hour per month (Jan, Feb, ...) of one year, flat 1 MWh load."""
    return [Hour(datetime(2023, i + 1, 10, 12, tzinfo=CPH), p1, p2, load=1.0)
            for i, (p1, p2) in enumerate(prices)]


class TestHedge(unittest.TestCase):
    def test_hand_calculated_two_month_example(self):
        # Jan: DK1 10, DK2 10.  Feb: DK1 30, DK2 50.  Strikes F1 = 20, F2 = 30.
        months = model.build_months(flat_hours([(10, 10), (30, 50)]))
        un, d1, d2 = model.unit_costs(months, h=1.0)
        self.assertEqual(un, [10.0, 50.0])
        self.assertEqual(d1, [20.0, 40.0])   # 10 + (20-10),  50 + (20-30)
        self.assertEqual(d2, [30.0, 30.0])   # 10 + (30-10),  50 + (30-50)
        s1 = model.summary(months, d1, un)
        self.assertAlmostEqual(s1["risk"], 10.0)
        self.assertAlmostEqual(s1["effectiveness"], 0.75)  # 1 - 10^2/20^2
        self.assertAlmostEqual(model.summary(months, d2, un)["effectiveness"], 1.0)
        self.assertEqual(s1["worst"][0]["month"], "2023-02")

    def test_no_hedge_equals_unhedged_and_fair_strike_keeps_average(self):
        rnd = random.Random(1)
        hours = []
        for d in range(1, 366, 3):
            t = datetime.fromordinal(date(2023, 1, 1).toordinal() + d - 1).replace(hour=d % 24, tzinfo=CPH)
            p1 = rnd.uniform(-20, 200)
            hours.append(Hour(t, p1, p1 + rnd.uniform(-30, 60)))
        model.attach_load(hours)
        months = model.build_months(hours)
        un, d1, d2 = model.unit_costs(months, h=0.0)
        self.assertEqual(un, d1)
        self.assertEqual(un, d2)
        # Strike at the year's mean price: the swap pays zero over the year,
        # so total cost is unchanged by the hedge ratio.
        total = lambda c: sum(x * m.energy for x, m in zip(c, months))  # noqa: E731
        for h in (0.5, 1.0, 1.3):
            _, a, b = model.unit_costs(months, h)
            self.assertAlmostEqual(total(a), total(un), places=6)
            self.assertAlmostEqual(total(b), total(un), places=6)

    def test_linear_formula_matches_hour_by_hour_settlement(self):
        rnd = random.Random(7)
        hours = [Hour(datetime(2024, 1 + i // 200, 1 + (i % 200) // 8, i % 24, tzinfo=CPH),
                      rnd.uniform(0, 150), rnd.uniform(0, 150)) for i in range(2000)]
        model.attach_load(hours)
        months = model.build_months(hours)
        h, prem = 0.8, 2.5
        q = h * sum(x.load for x in hours) / len(hours)
        f2 = sum(x.dk2 for x in hours) / len(hours) + prem
        direct = {}
        for x in hours:
            k = f"{x.local.year}-{x.local.month:02d}"
            c, e = direct.get(k, (0.0, 0.0))
            direct[k] = (c + x.load * x.dk2 + q * (f2 - x.dk2), e + x.load)
        _, _, d2 = model.unit_costs(months, h, prem2=prem)
        for m, v in zip(months, d2):
            c, e = direct[m.key]
            self.assertAlmostEqual(v, c / e, places=9)

    def test_load_energy_balance(self):
        hours = [Hour(t.astimezone(CPH), 0, 0)
                 for t in build_prices.expected_hours(date(2023, 1, 1), date(2024, 1, 1))]
        model.attach_load(hours)
        self.assertAlmostEqual(sum(h.load for h in hours), model.ANNUAL_MWH * 8760 / 8766, places=6)
        self.assertTrue(all(h.load > 0 for h in hours))
        months = model.build_months(hours)
        self.assertAlmostEqual(sum(m.energy for m in months), sum(h.load for h in hours), places=6)
        self.assertEqual(sum(m.hours for m in months), 8760)

    def test_min_variance_ratio_is_one_for_identical_zones_and_flat_load(self):
        months = model.build_months(flat_hours([(p, p) for p in (10, 40, 25, 90, 5, 60)]))
        self.assertAlmostEqual(model.min_variance_ratio(months, 1), 1.0)


if __name__ == "__main__":
    unittest.main()
