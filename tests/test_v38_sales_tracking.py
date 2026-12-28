"""TDD tests for Phase 1 (v3.8): reliable sale tracking, name resolution, and inferred sales."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from ah_flipper.portfolio import build_portfolio_summary
from ah_flipper.storage import MarketStorage


class TestSalesTrackingV38(unittest.TestCase):
  def setUp(self) -> None:
    self.tmp = tempfile.TemporaryDirectory()
    self.db_path = Path(self.tmp.name) / "market.db"
    self.storage = MarketStorage(self.db_path)
    self.storage.save_item_meta([
      {
        "item_id": 279970,
        "name_ru": "Бродильный аппарат",
        "name_en": "Fermenter",
        "quality": "COMMON",
        "item_class_ru": "Расходуемые",
        "item_class_en": "Consumable",
        "sell_price": 100,
        "icon_url": "",
      }
    ])
    self.storage.set_cost_basis(279970, 800, "manual")

  def tearDown(self) -> None:
    self.tmp.cleanup()

  def test_sold_flag_in_auctions_recorded_as_sale_and_excluded_from_active_ah(self) -> None:
    addon_db = {
      "version": 1,
      "characters": {
        "Forever - Flamio": {
          "updated_at": 1700000100,
          "money": 10000,
          "bags": {},
          "bank": {},
          "mail": {"money": 0, "items": {}},
          "auctions": [
            {"item_id": 279970, "qty": 5, "unit_price": 1200, "sold": True},
            {"item_id": 279970, "qty": 10, "unit_price": 1200, "sold": False},
          ],
          "purchases": [],
          "sales": [],
        }
      },
    }
    res = build_portfolio_summary(
      storage=self.storage,
      addon_db=addon_db,
      region="eu",
      ruleset_id=1,
      house_id=113,
      lang="ru",
    )
    pos = next(p for p in res["positions"] if p["item_id"] == 279970)
    self.assertEqual(pos["qty_ah"], 10)  # sold lot excluded from active AH qty
    sells = [t for t in res["history"]["items"] if t["side"] == "sell"]
    self.assertEqual(len(sells), 1)
    self.assertEqual(sells[0]["qty"], 5)
    self.assertEqual(sells[0]["unit_price"], 1200)
    self.assertEqual(sells[0]["cost_unit"], 800)

  def test_sale_with_zero_item_id_resolves_by_item_name_and_attaches_cost(self) -> None:
    addon_db = {
      "version": 2,
      "characters": {
        "Forever - Flamio": {
          "updated_at": 1700000200,
          "money": 20000,
          "bags": {},
          "bank": {},
          "mail": {"money": 0, "items": {}},
          "auctions": [],
          "purchases": [],
          "sales": [
            {
              "trade_key": "mail:fermenter:1",
              "ts": 1700000150,
              "item_id": 0,
              "item_name": "Бродильный аппарат",
              "qty": 10,
              "unit_price": 1200,
            }
          ],
        }
      },
    }
    res = build_portfolio_summary(
      storage=self.storage,
      addon_db=addon_db,
      region="eu",
      ruleset_id=1,
      house_id=113,
      lang="ru",
    )
    sells = [t for t in res["history"]["items"] if t["side"] == "sell"]
    self.assertEqual(len(sells), 1)
    self.assertEqual(sells[0]["item_id"], 279970)
    self.assertEqual(sells[0]["cost_unit"], 800)
    self.assertGreater(sells[0]["realized_profit_copper"], 0)

  def test_inferred_sale_when_lot_disappears_and_gold_increases(self) -> None:
    # Sync 1: 20 units listed at 1000c, cash+mail = 50000c
    db1 = {
      "version": 2,
      "characters": {
        "Forever - Flamio": {
          "updated_at": 1700001000,
          "money": 50000,
          "bags": {},
          "bank": {},
          "mail": {"money": 0, "items": {}},
          "auctions": [
            {"item_id": 279970, "qty": 20, "unit_price": 1000, "sold": False},
          ],
          "purchases": [],
          "sales": [],
        }
      },
    }
    build_portfolio_summary(self.storage, db1, "eu", 1, 113, "ru")

    # Sync 2: 10 units gone from AH (not in bags/mail), cash+mail grew by 9500c (= 10 * 1000 * 0.95)
    db2 = {
      "version": 2,
      "characters": {
        "Forever - Flamio": {
          "updated_at": 1700002000,
          "money": 59500,
          "bags": {},
          "bank": {},
          "mail": {"money": 0, "items": {}},
          "auctions": [
            {"item_id": 279970, "qty": 10, "unit_price": 1000, "sold": False},
          ],
          "purchases": [],
          "sales": [],
        }
      },
    }
    res2 = build_portfolio_summary(self.storage, db2, "eu", 1, 113, "ru")
    sells = [t for t in res2["history"]["items"] if t["side"] == "sell"]
    self.assertEqual(len(sells), 1)
    self.assertEqual(sells[0]["item_id"], 279970)
    self.assertEqual(sells[0]["qty"], 10)
    self.assertEqual(sells[0]["unit_price"], 1000)


if __name__ == "__main__":
  unittest.main()
