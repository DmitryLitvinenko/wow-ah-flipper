"""TDD tests for v3.4.0 Market Patterns scanner (INTRADAY, RESET_CYCLE, WEEKDAY_PEAK)."""
from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

from ah_flipper.analytics import scan_patterns
from ah_flipper.storage import MarketStorage
from desktop.backend import server as srv_mod


def _seed_patterns_db(db_path: Path) -> MarketStorage:
  storage = MarketStorage(db_path)
  storage.save_item_meta(
    [
      {
        "item_id": 5001,
        "name_ru": "Эликсир прайма",
        "name_en": "Prime Time Elixir",
        "quality": "COMMON",
        "item_class_ru": "Расходуемые",
        "item_class_en": "Consumable",
        "sell_price": 0,
        "icon_url": "https://render.worldofwarcraft.com/forever-eu/icons/56/134857.jpg",
      },
      {
        "item_id": 5002,
        "name_ru": "Челюсть ресета",
        "name_en": "Reset Jowl",
        "quality": "COMMON",
        "item_class_ru": "Задания",
        "item_class_en": "Quest",
        "sell_price": 0,
        "icon_url": "https://render.worldofwarcraft.com/forever-eu/icons/56/134300.jpg",
      },
    ]
  )

  # Seed 7 full days of hourly snapshots (168 hours): Dec 13 00:00 UTC .. Dec 19 23:00 UTC
  base = datetime(2026, 12, 13, 0, 0, tzinfo=timezone.utc)
  with storage._connect() as conn:
    for h in range(168):
      dt_utc = base + timedelta(hours=h)
      dt_local = dt_utc + timedelta(hours=2)
      ts = dt_utc.isoformat()
      cur = conn.execute(
        """
        INSERT INTO snapshots (
          fetched_at, region, ruleset_id, house_id, source_type,
          last_modified, raw_lots_count, items_count
        )
        VALUES (?, 'eu', 1, 113, 'commodities', ?, 500, 2)
        """,
        (ts, ts),
      )
      sid = int(cur.lastrowid)

      # 5001: INTRADAY pattern — cheap every morning (04..11 local = 1000c), expensive every evening (18..23 local = 1600c)
      if 4 <= dt_local.hour <= 11:
        p1 = 1000
      elif 18 <= dt_local.hour <= 23:
        p1 = 1600
      else:
        p1 = 1200
      qty1 = 1000 - (h % 4) * 120
      conn.execute(
        "INSERT INTO orderbook VALUES (?, 5001, 1, ?, 30, ?, ?, ?, 30000, 30, 80000, 80, ?, 30)",
        (sid, p1, p1 + 50, p1 + 100, p1 + 150, qty1),
      )

      # 5002: RESET_CYCLE pattern — floor 500c, resets to 2500c on day 2 (h=48..50) and day 5 (h=120..122), back at 500c by h=167
      if (48 <= h <= 50) or (120 <= h <= 122):
        p2 = 2500
      elif (51 <= h <= 56) or (123 <= h <= 128):
        p2 = 1200
      else:
        p2 = 500
      qty2 = 800 - (h % 3) * 100
      conn.execute(
        "INSERT INTO orderbook VALUES (?, 5002, 1, ?, 40, ?, ?, ?, 20000, 40, 60000, 100, ?, 25)",
        (sid, p2, p2 + 20, p2 + 50, p2 + 100, qty2),
      )
  return storage


class TestV34Patterns(unittest.TestCase):
  def setUp(self) -> None:
    self.tmp = tempfile.TemporaryDirectory()
    self.storage = _seed_patterns_db(Path(self.tmp.name) / "market.db")
    self.svc = srv_mod.FlipperService.__new__(srv_mod.FlipperService)
    self.svc.settings = SimpleNamespace(
      region="eu", ruleset_id=1, house_id=113, client_id="", client_secret=""
    )
    self.svc.storage = self.storage
    self.svc._cache_lock = srv_mod.threading.Lock()
    self.svc._history_cache = {}
    self.svc._swings_cache = {}
    self.svc._anomalies_cache = {}
    self.svc._patterns_cache = {}
    self.svc._blizz_client = None
    self.svc._meta_inflight = set()
    self.svc._meta_lock = srv_mod.threading.Lock()
    self.svc._catalog_syncing = False

  def tearDown(self) -> None:
    self.tmp.cleanup()

  def test_detects_intraday_and_reset_cycle_patterns(self) -> None:
    rows = scan_patterns(
      storage=self.storage,
      region="eu",
      ruleset_id=1,
      house_id=113,
      lang="ru",
      min_daily_vol=100,
    )
    by_key = {(r["item_id"], r["pattern_type"]): r for r in rows}

    # 5001 must be detected as INTRADAY with high win_rate (>= 80%) and ~52% net ROI
    self.assertIn((5001, "INTRADAY"), by_key)
    p1 = by_key[(5001, "INTRADAY")]
    self.assertGreaterEqual(p1["win_rate_pct"], 80.0)
    self.assertGreaterEqual(p1["samples"], 5)
    self.assertGreater(p1["avg_roi_pct"], 40.0)

    # 5002 must be detected as RESET_CYCLE with 2 resets, ~3.0d cycle, and buy_now=True (at 500c floor, ~2d since last)
    self.assertIn((5002, "RESET_CYCLE"), by_key)
    p2 = by_key[(5002, "RESET_CYCLE")]
    self.assertEqual(p2["samples"], 2)
    self.assertAlmostEqual(p2["cycle_days"], 3.0, delta=0.5)
    self.assertTrue(p2["buy_now"])

  def test_service_get_patterns_returns_counts_and_meta(self) -> None:
    res = self.svc.get_patterns(lang="ru", min_daily_vol=100)
    self.assertIn("items", res)
    self.assertIn("counts", res)
    self.assertGreaterEqual(res["count"], 2)
    first = res["items"][0]
    self.assertIn("icon_url", first)
    self.assertIn("vendor_price", first)
    self.assertIn("pattern_type", first)
    self.assertIn("win_rate_pct", first)
    self.assertIn("buy_window", first)
    self.assertIn("sell_window", first)


if __name__ == "__main__":
  unittest.main()
