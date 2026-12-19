"""TDD tests for v3.2.0 Search & Charts tab, Blizzard name search fallback, and catalog indexing."""
from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

from ah_flipper.storage import MarketStorage
from desktop.backend import server as srv_mod


class _FakeBlizzardClient:
  def __init__(self) -> None:
    self.search_calls = 0
    self.meta_calls = 0

  def search_items_by_name(self, query: str, lang: str = "ru", limit: int = 10) -> list[dict]:
    self.search_calls += 1
    if "шелк" in query.lower() or "silk" in query.lower():
      return [
        {
          "item_id": 4306,
          "name_ru": "Шелковый материал",
          "name_en": "Silk Cloth",
          "quality": "COMMON",
          "item_class_ru": "Хозяйственные товары",
          "item_class_en": "Trade Goods",
          "sell_price": 150,
          "icon_url": "https://render.worldofwarcraft.com/forever-eu/icons/56/132905.jpg",
        }
      ]
    return []

  def fetch_item_meta(self, item_id: int) -> dict | None:
    self.meta_calls += 1
    if item_id == 4306:
      return {
        "item_id": 4306,
        "name_ru": "Шелковый материал",
        "name_en": "Silk Cloth",
        "quality": "COMMON",
        "item_class_ru": "Хозяйственные товары",
        "item_class_en": "Trade Goods",
        "sell_price": 150,
        "icon_url": "https://render.worldofwarcraft.com/forever-eu/icons/56/132905.jpg",
      }
    return None


class TestV32SearchCharts(unittest.TestCase):
  def setUp(self) -> None:
    self.tmp = tempfile.TemporaryDirectory()
    self.storage = MarketStorage(Path(self.tmp.name) / "market.db")
    ts = datetime(2026, 12, 19, 12, 4, tzinfo=timezone.utc).isoformat()
    with self.storage._connect() as conn:
      cur = conn.execute(
        """
        INSERT INTO snapshots (
          fetched_at, region, ruleset_id, house_id, source_type,
          last_modified, raw_lots_count, items_count
        )
        VALUES (?, 'eu', 1, 113, 'commodities', ?, 500, 1)
        """,
        (ts, ts),
      )
      sid = int(cur.lastrowid)
      # Silk Cloth #4306 is in orderbook, but NOT yet in item_meta or item_locales!
      conn.execute(
        "INSERT INTO orderbook VALUES (?, 4306, 1, 210, 80, 215, 225, 250, 16800, 80, 50000, 200, 2400, 60)",
        (sid,),
      )

    self.fake_blizz = _FakeBlizzardClient()
    self.svc = srv_mod.FlipperService.__new__(srv_mod.FlipperService)
    self.svc.settings = SimpleNamespace(
      region="eu", ruleset_id=1, house_id=113, client_id="id", client_secret="sec"
    )
    self.svc.storage = self.storage
    self.svc._cache_lock = srv_mod.threading.Lock()
    self.svc._history_cache = {}
    self.svc._swings_cache = {}
    self.svc._blizz_client = self.fake_blizz
    self.svc._meta_inflight = set()
    self.svc._meta_lock = srv_mod.threading.Lock()
    self.svc._catalog_syncing = False

  def tearDown(self) -> None:
    self.tmp.cleanup()

  def test_blizzard_search_fallback_caches_missing_item_and_returns_it(self) -> None:
    # First search: not in local DB -> triggers Blizzard fallback, caches it, returns it!
    results = self.svc.search_items_enriched("Шелковый материал", lang="ru", limit=15)
    self.assertEqual(self.fake_blizz.search_calls, 1)
    by_id = {r["item_id"]: r for r in results}
    self.assertIn(4306, by_id)
    self.assertEqual(by_id[4306]["name"], "Шелковый материал")
    self.assertEqual(by_id[4306]["icon_url"], "https://render.worldofwarcraft.com/forever-eu/icons/56/132905.jpg")

    # Second search: already cached locally -> finds it without calling Blizzard again!
    results2 = self.svc.search_items_enriched("шелковый", lang="ru", limit=15)
    self.assertEqual(self.fake_blizz.search_calls, 1)
    self.assertIn(4306, {r["item_id"]: r for r in results2})

  def test_catalog_status_and_uncached_commodity_ids(self) -> None:
    uncached = self.storage.get_uncached_orderbook_item_ids("eu", 1, 113, limit=50)
    self.assertEqual(uncached, [4306])

    st = self.svc.get_catalog_status()
    self.assertEqual(st["total_commodities"], 1)
    self.assertEqual(st["indexed_commodities"], 0)
    self.assertFalse(st["syncing"])


if __name__ == "__main__":
  unittest.main()
