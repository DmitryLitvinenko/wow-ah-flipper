"""TDD tests for v3.3.0 Item Inspector my_position overlay (buy line, qty bought, AH lot line, trade dots)."""
from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

from ah_flipper.storage import MarketStorage
from desktop.backend import server as srv_mod


class TestV33ChartTradeMarkers(unittest.TestCase):
  def setUp(self) -> None:
    self.tmp = tempfile.TemporaryDirectory()
    self.storage = MarketStorage(Path(self.tmp.name) / "market.db")
    self.wow_dir = Path(self.tmp.name) / "_forever_"
    sv_dir = self.wow_dir / "WTF" / "Account" / "ACC1" / "SavedVariables"
    sv_dir.mkdir(parents=True)

    base = datetime(2026, 12, 19, 8, 4, tzinfo=timezone.utc)
    buy_ts = int((base + timedelta(hours=2)).timestamp())
    sell_ts = int((base + timedelta(hours=4)).timestamp())

    self.storage.save_item_meta(
      [
        {
          "item_id": 3387,
          "name_ru": "Слабое зелье неуязвимости",
          "name_en": "Limited Invulnerability Potion",
          "quality": "COMMON",
          "item_class_ru": "Расходуемые",
          "item_class_en": "Consumable",
          "sell_price": 125,
          "icon_url": "https://render.worldofwarcraft.com/forever-eu/icons/56/134857.jpg",
        }
      ]
    )

    with self.storage._connect() as conn:
      for i in range(6):
        ts = (base + timedelta(hours=i)).isoformat()
        cur = conn.execute(
          """
          INSERT INTO snapshots (
            fetched_at, region, ruleset_id, house_id, source_type,
            last_modified, raw_lots_count, items_count
          )
          VALUES (?, 'eu', 1, 113, 'commodities', ?, 200, 1)
          """,
          (ts, ts),
        )
        sid = int(cur.lastrowid)
        conn.execute(
          "INSERT INTO orderbook VALUES (?, 3387, 1, 7900, 20, 8100, 9000, 11000, 160000, 20, 400000, 50, 500, 25)",
          (sid,),
        )

    # Write SavedVariables showing 40 pcs listed @ 1g 00s and bought 40 pcs @ 77s 26c
    (sv_dir / "AHFlipperSync.lua").write_text(
      f"""
      AHFlipperSyncDB = {{
        ["version"] = 2,
        ["characters"] = {{
          ["Forever-EU - Flamio"] = {{
            ["updated_at"] = {sell_ts},
            ["money"] = 346700,
            ["bags"] = {{}},
            ["bank"] = {{}},
            ["mail"] = {{ ["money"] = 0, ["items"] = {{}} }},
            ["auctions"] = {{
              {{
                ["auction_id"] = 5001,
                ["item_id"] = 3387,
                ["qty"] = 40,
                ["unit_price"] = 10000,
                ["time_left"] = 4,
                ["sold"] = false,
              }},
            }},
            ["purchases"] = {{
              {{ ["ts"] = {buy_ts}, ["item_id"] = 3387, ["qty"] = 40, ["unit_price"] = 7726 }},
            }},
            ["sales"] = {{
              {{ ["trade_key"] = "auc:5000", ["ts"] = {sell_ts}, ["item_id"] = 3387, ["qty"] = 5, ["unit_price"] = 10500 }},
            }},
          }},
        }},
      }}
      """,
      encoding="utf-8",
    )

    self.svc = srv_mod.FlipperService.__new__(srv_mod.FlipperService)
    self.svc.settings = SimpleNamespace(
      region="eu", ruleset_id=1, house_id=113, client_id="", client_secret=""
    )
    self.svc.storage = self.storage
    self.svc._cache_lock = srv_mod.threading.Lock()
    self.svc._history_cache = {}
    self.svc._swings_cache = {}
    self.svc._blizz_client = None
    self.svc._meta_inflight = set()
    self.svc._meta_lock = srv_mod.threading.Lock()
    self.svc._catalog_syncing = False
    self.svc.update_portfolio_settings(wow_dir=str(self.wow_dir))

  def tearDown(self) -> None:
    self.tmp.cleanup()

  def test_inspector_includes_my_position_bought_qty_lot_price_and_trade_markers(self) -> None:
    insp = self.svc.get_item_inspector(item_id=3387, lang="ru")
    self.assertIn("my_position", insp)
    mp = insp["my_position"]
    self.assertIsNotNone(mp)
    self.assertEqual(mp["qty_ah"], 40)
    self.assertEqual(mp["total_qty"], 40)
    self.assertEqual(mp["bought_qty"], 40)
    self.assertEqual(mp["avg_buy_unit"], 7726)
    self.assertEqual(mp["my_ah_min_unit"], 10000)
    self.assertGreater(mp["breakeven_unit"], 7726)
    self.assertEqual(len(mp["trades"]), 2)
    self.assertEqual(mp["trades"][0]["side"], "buy")
    self.assertEqual(mp["trades"][0]["qty"], 40)
    self.assertEqual(mp["trades"][0]["unit_price"], 7726)
    self.assertEqual(mp["trades"][1]["side"], "sell")
    self.assertEqual(mp["trades"][1]["qty"], 5)
    self.assertEqual(insp["vendor_price"], 125)

    # Portfolio position also includes vendor_price for icon hover tooltip
    pf = self.svc.get_portfolio(lang="ru")
    pos = {p["item_id"]: p for p in pf["positions"]}[3387]
    self.assertEqual(pos["vendor_price"], 125)


if __name__ == "__main__":
  unittest.main()
