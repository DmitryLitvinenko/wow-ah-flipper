"""Unit tests for v2.0 deterministic analytics, WAL storage, watchlist, and Event Guard."""

from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ah_flipper.analytics import (
  compute_auto_ladder,
  compute_heatmap,
  compute_troll_filtered_stats,
)
from ah_flipper.storage import MarketStorage


class TestV2AnalyticsAndStorage(unittest.TestCase):
  def test_troll_filtered_stats_ignores_1c_and_999g_outliers(self) -> None:
    base = datetime(2026, 12, 15, 0, 0, tzinfo=timezone.utc)
    series = []
    # 20 normal snapshots around 200-350c, plus 1c bait and 99999c troll wall
    prices = [1] + [200 + (i % 5) * 35 for i in range(18)] + [99999]
    qtys = [1000 - i * 20 for i in range(20)]
    for i, (px, q) in enumerate(zip(prices, qtys)):
      series.append(
        {
          "snapshot_id": i + 1,
          "fetched_at": (base + timedelta(hours=i)).isoformat(),
          "min_unit": px,
          "qty_at_min": 10,
          "p10_unit": min(px + 20, 400) if px < 1000 else 360,
          "p25_unit": 320,
          "median_unit": 340,
          "total_qty": q,
        }
      )

    stats = compute_troll_filtered_stats(series)
    self.assertGreater(stats["min_p05"], 50)
    self.assertLess(stats["max_p95"], 1000)
    self.assertGreater(stats["est_daily_vol"], 200)

  def test_bait_2c_listing_does_not_inflate_current_roi(self) -> None:
    """Reproduces #262890 at 02:05 where 7 bait units at 2c inflated ROI to +7072%."""
    base = datetime(2026, 12, 18, 0, 0, tzinfo=timezone.utc)
    series = []
    for i in range(20):
      series.append(
        {
          "snapshot_id": i + 1,
          "fetched_at": (base + timedelta(hours=i)).isoformat(),
          "min_unit": 150,
          "qty_at_min": 40,
          "p10_unit": 200,
          "p25_unit": 244,
          "median_unit": 350,
          "total_qty": 5800 - i * 100,
          "reset_cost_to_p10": 80000,
          "reset_qty_to_p10": 500,
        }
      )
    # Final snapshot has a 2c bait lot (7 pcs) while real wall up to p10 (200c) averages 163c
    series.append(
      {
        "snapshot_id": 21,
        "fetched_at": (base + timedelta(hours=20)).isoformat(),
        "min_unit": 2,
        "qty_at_min": 7,
        "p10_unit": 200,
        "p25_unit": 244,
        "median_unit": 889,
        "total_qty": 5843,
        "reset_cost_to_p10": 81084,
        "reset_qty_to_p10": 497,
      }
    )

    stats = compute_troll_filtered_stats(series)
    self.assertGreaterEqual(stats["current_min"], 150)
    self.assertLess(stats["roi_to_med_pct"], 50.0)

  def test_zone_never_shows_accumulate_when_above_median(self) -> None:
    """When current_min > median_hist (negative ROI), zone must NOT be ACCUMULATE."""
    base = datetime(2026, 12, 18, 0, 0, tzinfo=timezone.utc)
    series = []
    # Skewed history: med=150, but early high p95=700; current=163 (> med, ROI=-12%)
    prices = [700, 700, 680] + [150] * 16 + [163]
    for i, px in enumerate(prices):
      series.append(
        {
          "snapshot_id": i + 1,
          "fetched_at": (base + timedelta(hours=i)).isoformat(),
          "min_unit": px,
          "qty_at_min": 50,
          "p10_unit": px + 10,
          "p25_unit": px + 20,
          "median_unit": px + 30,
          "total_qty": 3000 - i * 50,
          "reset_cost_to_p10": 5000,
          "reset_qty_to_p10": 30,
        }
      )
    stats = compute_troll_filtered_stats(series)
    self.assertLess(stats["roi_to_med_pct"], 0)
    self.assertNotEqual(stats["zone"], "ACCUMULATE")

  def test_heatmap_and_auto_ladder_deterministic(self) -> None:
    base = datetime(2026, 12, 15, 0, 0, tzinfo=timezone.utc)
    series = []
    for h in range(48):
      # Cheap at night (UTC 0-3 = local 02-05), expensive midday (UTC 10-13 = local 12-15)
      local_h = (h + 2) % 24
      px = 120 if local_h < 6 else (320 if 12 <= local_h < 16 else 200)
      series.append(
        {
          "snapshot_id": h + 1,
          "fetched_at": (base + timedelta(hours=h)).isoformat(),
          "min_unit": px,
          "qty_at_min": 15,
          "p10_unit": px + 20,
          "p25_unit": px + 40,
          "median_unit": px + 50,
          "total_qty": 1000 - (h % 6) * 50,
        }
      )

    hm = compute_heatmap(series, utc_offset_hours=2)
    self.assertIsNotNone(hm["best_buy_window"])
    self.assertIsNotNone(hm["best_sell_window"])
    self.assertEqual(hm["best_sell_window"]["window"], "12-15")

    stats = compute_troll_filtered_stats(series)
    ladder = compute_auto_ladder(qty=100, buy_price=120, stats=stats, vendor_price=0)
    self.assertTrue(ladder["is_1c_deposit"])
    self.assertEqual(ladder["recommended_duration_hours"], 24)
    self.assertEqual(sum(t["qty"] for t in ladder["tiers"]), 100)
    self.assertGreater(ladder["total_net_profit"], 0)

  def test_wal_watchlist_and_event_guard_blacklist(self) -> None:
    with tempfile.TemporaryDirectory() as tmp:
      db_path = Path(tmp) / "test_market.db"
      storage = MarketStorage(db_path)

      with storage._connect() as conn:
        mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
      self.assertEqual(str(mode).lower(), "wal")

      storage.upsert_watchlist(262890, tag="core", target_buy=120, target_sell=345, notes="Writ")
      wl = storage.list_watchlist()
      self.assertEqual(len(wl), 1)
      self.assertEqual(wl[0]["item_id"], 262890)

      future = (datetime.now(timezone.utc) + timedelta(hours=72)).isoformat()
      past = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
      storage.add_blacklist(19933, reason="Darkmoon dump", event_tag="darkmoon_faire", expires_at=future)
      storage.add_blacklist(21213, reason="Expired", event_tag="winter_veil", expires_at=past)

      active_ids = storage.get_active_blacklisted_ids()
      self.assertIn(19933, active_ids)
      self.assertNotIn(21213, active_ids)

      storage.remove_blacklist(19933)
      self.assertNotIn(19933, storage.get_active_blacklisted_ids())


if __name__ == "__main__":
  unittest.main()
