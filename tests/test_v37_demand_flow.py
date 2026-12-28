"""TDD tests for v3.7 hourly demand & bulk-buyout (whale) flow analytics."""

from __future__ import annotations

import unittest

from ah_flipper.analytics import compute_demand_flow


class TestDemandFlow(unittest.TestCase):
  def test_empty_or_single_point_series(self) -> None:
    res = compute_demand_flow([])
    self.assertEqual(res["points"], [])
    self.assertEqual(res["summary"]["bulk_events_count"], 0)
    self.assertEqual(res["summary"]["median_hourly_buy"], 0)

    res1 = compute_demand_flow([
      {"fetched_at": "2026-12-28T10:00:00+00:00", "min_unit": 1000, "total_qty": 500}
    ])
    self.assertEqual(res1["points"], [])

  def test_detects_normal_buys_listings_and_whale_bulk_buyout(self) -> None:
    # Normal hourly buyouts ~20-30 pcs, then a massive 240-pc buyout that spikes price +35%
    series = [
      {"fetched_at": "2026-12-28T10:00:00+00:00", "min_unit": 1000, "total_qty": 500},
      {"fetched_at": "2026-12-28T11:00:00+00:00", "min_unit": 1000, "total_qty": 475},  # -25 bought
      {"fetched_at": "2026-12-28T12:00:00+00:00", "min_unit": 1010, "total_qty": 450},  # -25 bought
      {"fetched_at": "2026-12-28T13:00:00+00:00", "min_unit": 990, "total_qty": 510},   # +60 listed
      {"fetched_at": "2026-12-28T14:00:00+00:00", "min_unit": 1000, "total_qty": 480},  # -30 bought
      {"fetched_at": "2026-12-28T15:00:00+00:00", "min_unit": 1350, "total_qty": 240},  # -240 WHALE RESET!
      {"fetched_at": "2026-12-28T16:00:00+00:00", "min_unit": 1320, "total_qty": 220},  # -20 bought
    ]
    res = compute_demand_flow(series)
    pts = res["points"]
    summary = res["summary"]

    self.assertEqual(len(pts), 6)
    self.assertEqual(pts[0]["bought_qty"], 25)
    self.assertEqual(pts[0]["listed_qty"], 0)
    self.assertEqual(pts[2]["listed_qty"], 60)
    self.assertEqual(pts[2]["bought_qty"], 0)

    # Index 4 is the 15:00 whale buyout
    whale_pt = pts[4]
    self.assertEqual(whale_pt["bought_qty"], 240)
    self.assertTrue(whale_pt["is_bulk"])
    self.assertTrue(whale_pt["is_whale_reset"])
    self.assertGreaterEqual(whale_pt["price_change_pct"], 30.0)

    self.assertEqual(summary["bulk_events_count"], 1)
    self.assertEqual(summary["whale_resets_count"], 1)
    self.assertEqual(summary["max_hourly_buy"], 240)
    self.assertEqual(summary["total_bought"], 340)
    self.assertEqual(summary["total_listed"], 60)
    self.assertEqual(summary["pressure"], "buying")

  def test_flooding_pressure_when_listings_dominate(self) -> None:
    series = [
      {"fetched_at": "2026-12-28T10:00:00+00:00", "min_unit": 1000, "total_qty": 100},
      {"fetched_at": "2026-12-28T11:00:00+00:00", "min_unit": 950, "total_qty": 250},
      {"fetched_at": "2026-12-28T12:00:00+00:00", "min_unit": 900, "total_qty": 420},
      {"fetched_at": "2026-12-28T13:00:00+00:00", "min_unit": 890, "total_qty": 400},
    ]
    res = compute_demand_flow(series)
    self.assertEqual(res["summary"]["pressure"], "flooding")
    self.assertEqual(res["summary"]["total_bought"], 20)
    self.assertEqual(res["summary"]["total_listed"], 320)


if __name__ == "__main__":
  unittest.main()
