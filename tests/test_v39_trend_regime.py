"""TDD tests for Phase 2 (v3.9): 7-14d multi-timeframe trend regime classifier."""

from __future__ import annotations

import unittest
from datetime import datetime, timedelta, timezone

from ah_flipper.analytics import classify_regime


def _make_daily_series(daily_prices: list[int]) -> list[dict]:
  """Build synthetic hourly series (4 snapshots/day) from daily median prices."""
  start = datetime(2026, 12, 15, 10, 0, tzinfo=timezone.utc)
  series = []
  for day_idx, price in enumerate(daily_prices):
    for h in (0, 6, 12, 18):
      dt = start + timedelta(days=day_idx, hours=h)
      series.append({"fetched_at": dt.isoformat(), "min_unit": price, "total_qty": 500})
  return series


class TestTrendRegimeV39(unittest.TestCase):
  def test_shadow_oil_staircase_classified_as_downtrend_or_crash(self) -> None:
    # Real Shadow Oil staircase: 67s -> 55s -> 46s -> 35s -> 31s -> 25s
    series = _make_daily_series([6700, 5500, 4600, 3500, 3100, 2500])
    res = classify_regime(series)
    self.assertIn(res["regime"], ("DOWNTREND", "CRASH"))
    self.assertLess(res["slope_pct_per_day"], -8.0)
    self.assertTrue(res["block_buy"])

  def test_crash_when_last_3_days_below_60_pct_of_prior_week(self) -> None:
    series = _make_daily_series([8000, 7800, 8200, 7900, 4000, 3800, 3500])
    res = classify_regime(series)
    self.assertEqual(res["regime"], "CRASH")
    self.assertTrue(res["block_buy"])

  def test_range_when_prices_oscillate_flat(self) -> None:
    series = _make_daily_series([1000, 1050, 980, 1020, 990, 1030, 1010])
    res = classify_regime(series)
    self.assertEqual(res["regime"], "RANGE")
    self.assertFalse(res["block_buy"])

  def test_uptrend_when_daily_medians_climb(self) -> None:
    series = _make_daily_series([800, 900, 1020, 1150, 1300, 1450])
    res = classify_regime(series)
    self.assertEqual(res["regime"], "UPTREND")
    self.assertGreater(res["slope_pct_per_day"], 4.0)
    self.assertFalse(res["block_buy"])

  def test_recovering_after_downtrend_when_last_two_days_rise(self) -> None:
    series = _make_daily_series([2000, 1700, 1400, 1100, 1250, 1450])
    res = classify_regime(series)
    self.assertEqual(res["regime"], "RECOVERING")
    self.assertFalse(res["block_buy"])

  def test_short_history_returns_range_without_blocking(self) -> None:
    series = _make_daily_series([1000, 950])
    res = classify_regime(series)
    self.assertEqual(res["regime"], "RANGE")
    self.assertFalse(res["block_buy"])


if __name__ == "__main__":
  unittest.main()
