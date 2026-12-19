"""TDD tests for v2.3.0 Market Anomalies tab (BELOW_VENDOR, SUPPLY_DRAIN, AIR_POCKET, PUMP)."""

from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

from ah_flipper.analytics import scan_anomalies
from ah_flipper.storage import MarketStorage
from desktop.backend import server as srv_mod


def _seed_anomalies_db(db_path: Path) -> MarketStorage:
  storage = MarketStorage(db_path)
  base = datetime(2026, 12, 16, 0, 0, tzinfo=timezone.utc)

  storage.save_item_meta(
    [
      {
        "item_id": 2001,
        "name_ru": "Рунная ткань",
        "name_en": "Runecloth",
        "quality": "COMMON",
        "item_class_ru": "Хозяйственные товары",
        "item_class_en": "Trade Goods",
        "sell_price": 400,
        "icon_url": "https://render.worldofwarcraft.com/forever-eu/icons/56/132903.jpg",
      },
      {
        "item_id": 2002,
        "name_ru": "Э'ко щербозубов",
        "name_en": "Shardtooth E'ko",
        "quality": "COMMON",
        "item_class_ru": "Задания",
        "item_class_en": "Quest",
        "sell_price": 0,
        "icon_url": "https://render.worldofwarcraft.com/forever-eu/icons/56/135227.jpg",
      },
      {
        "item_id": 2003,
        "name_ru": "Перехваченный ящик: детали ученика",
        "name_en": "Contraband Crate: Apprentice Parts",
        "quality": "UNCOMMON",
        "item_class_ru": "Расходуемые",
        "item_class_en": "Consumable",
        "sell_price": 0,
        "icon_url": "https://render.worldofwarcraft.com/forever-eu/icons/56/132762.jpg",
      },
      {
        "item_id": 2004,
        "name_ru": "Челюсть гиены-ухмыльника",
        "name_en": "Snickerfang Jowl",
        "quality": "COMMON",
        "item_class_ru": "Задания",
        "item_class_en": "Quest",
        "sell_price": 0,
        "icon_url": "https://render.worldofwarcraft.com/forever-eu/icons/56/134300.jpg",
      },
    ]
  )

  with storage._connect() as conn:
    for i in range(24):
      ts = (base + timedelta(hours=i)).isoformat()
      cur = conn.execute(
        """
        INSERT INTO snapshots (
          fetched_at, region, ruleset_id, house_id, source_type,
          last_modified, raw_lots_count, items_count
        )
        VALUES (?, 'eu', 1, 113, 'commodities', ?, 400, 4)
        """,
        (ts, ts),
      )
      sid = int(cur.lastrowid)

      # 2001: BELOW_VENDOR on final snap (min=250 < sell_price=400, qty_at_min=50)
      min1 = 250 if i == 23 else 490
      conn.execute(
        """
        INSERT INTO orderbook VALUES (?, 2001, 1, ?, 50, 490, 500, 510, 12500, 50, 30000, 80, ?, 40)
        """,
        (sid, min1, 5000 - (i % 4) * 300),
      )

      # 2002: SUPPLY_DRAIN on final snap (total_qty drops 1000 -> 450 = -55% while price stays near med 1500)
      qty2 = 450 if i == 23 else (1000 - (i % 3) * 80)
      conn.execute(
        """
        INSERT INTO orderbook VALUES (?, 2002, 1, 1500, 20, 1550, 1650, 1800, 30000, 20, 90000, 60, ?, 30)
        """,
        (sid, qty2),
      )

      # 2003: AIR_POCKET on final snap (p10=600, p25=1250 => 2.08x gap, cheap wall=3g 60s)
      p25_3 = 1250 if i == 23 else 750
      conn.execute(
        """
        INSERT INTO orderbook VALUES (?, 2003, 1, 580, 12, 600, ?, 900, 36000, 60, 70000, 100, ?, 35)
        """,
        (sid, p25_3, 700 - (i % 5) * 60),
      )

      # 2004: PUMP on final snap (normal med=700, jumps to 1800 = 2.57x!)
      min4 = 1800 if i == 23 else 700
      conn.execute(
        """
        INSERT INTO orderbook VALUES (?, 2004, 1, ?, 25, ?, ?, ?, 45000, 25, 90000, 50, ?, 40)
        """,
        (sid, min4, min4 + 20, min4 + 50, min4 + 100, 1400 - (i % 4) * 150),
      )

  return storage


class TestV23Anomalies(unittest.TestCase):
  def setUp(self) -> None:
    self.tmp = tempfile.TemporaryDirectory()
    self.db_path = Path(self.tmp.name) / "market.db"
    self.storage = _seed_anomalies_db(self.db_path)
    self.svc = srv_mod.FlipperService.__new__(srv_mod.FlipperService)
    self.svc.settings = SimpleNamespace(region="eu", ruleset_id=1, house_id=113, client_id="", client_secret="")
    self.svc.storage = self.storage
    self.svc._cache_lock = srv_mod.threading.Lock()
    self.svc._history_cache = {}
    self.svc._swings_cache = {}
    self.svc._blizz_client = None
    self.svc._meta_inflight = set()
    self.svc._meta_lock = srv_mod.threading.Lock()

  def tearDown(self) -> None:
    self.tmp.cleanup()

  def test_detects_all_four_anomaly_types(self) -> None:
    rows = scan_anomalies(
      storage=self.storage,
      region="eu",
      ruleset_id=1,
      house_id=113,
      budget_copper=830000,
      lang="ru",
    )
    by_type = {}
    for r in rows:
      by_type.setdefault(r["anomaly_type"], set()).add(r["item_id"])

    self.assertIn(2001, by_type.get("BELOW_VENDOR", set()), "Should detect BELOW_VENDOR on #2001")
    self.assertIn(2002, by_type.get("SUPPLY_DRAIN", set()), "Should detect SUPPLY_DRAIN on #2002")
    self.assertIn(2003, by_type.get("AIR_POCKET", set()), "Should detect AIR_POCKET on #2003")
    self.assertIn(2004, by_type.get("PUMP", set()), "Should detect PUMP on #2004")

  def test_service_get_anomalies_returns_unified_schema_and_counts(self) -> None:
    res = self.svc.get_anomalies(budget_gold=83.0, lang="ru")
    self.assertIn("items", res)
    self.assertIn("counts", res)
    self.assertGreaterEqual(len(res["items"]), 4)
    required = {
      "item_id",
      "name",
      "icon_url",
      "quality",
      "category",
      "current_min",
      "target_price",
      "min_p05",
      "median_hist",
      "max_p95",
      "range_position_pct",
      "zone",
      "wall_cost",
      "wall_qty",
      "wall_hours",
      "roi_pct",
      "est_daily_vol",
      "anomaly_type",
      "anomaly_metric",
    }
    for row in res["items"]:
      self.assertEqual(required - set(row.keys()), set())


if __name__ == "__main__":
  unittest.main()
