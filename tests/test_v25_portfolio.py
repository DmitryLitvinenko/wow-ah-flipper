"""TDD tests for v2.5.0 Portfolio & AHFlipperSync WoW Addon."""
from __future__ import annotations

import os
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

from ah_flipper.portfolio import (
  build_portfolio_summary,
  discover_saved_variables,
  install_wow_addon,
  parse_lua_saved_variables,
)
from ah_flipper.storage import MarketStorage
from desktop.backend import server as srv_mod


SAMPLE_LUA = """
-- AHFlipperSync SavedVariables
AHFlipperSyncDB = {
  ["version"] = 1,
  ["characters"] = {
    ["Forever-EU - Thrall"] = {
      ["updated_at"] = 1797668000,
      ["money"] = 831250,
      ["bags"] = {
        [248698] = 300,
        [19933] = 40,
      },
      ["bank"] = {
        [19933] = 10,
      },
      ["mail"] = {
        ["money"] = 50000,
        ["items"] = {
          [248698] = 50,
        },
      },
      ["auctions"] = {
        {
          ["item_id"] = 248698,
          ["qty"] = 350,
          ["unit_price"] = 285,
          ["time_left"] = 3,
          ["sold"] = false,
        },
        {
          ["item_id"] = 262890,
          ["qty"] = 400,
          ["unit_price"] = 255,
          ["time_left"] = 4,
          ["sold"] = false,
        },
      },
      ["purchases"] = {
        {
          ["ts"] = 1797660000,
          ["item_id"] = 248698,
          ["qty"] = 500,
          ["unit_price"] = 100,
        },
        {
          ["ts"] = 1797662000,
          ["item_id"] = 248698,
          ["qty"] = 200,
          ["unit_price"] = 170,
        },
      },
    },
  },
}
"""


def _seed_portfolio_db(db_path: Path) -> MarketStorage:
  storage = MarketStorage(db_path)
  storage.save_item_meta(
    [
      {
        "item_id": 248698,
        "name_ru": "Перехваченный ящик: текстиль искусника",
        "name_en": "Contraband Crate: Artisan Textile",
        "quality": "COMMON",
        "item_class_ru": "Расходуемые",
        "item_class_en": "Consumable",
        "sell_price": 0,
        "icon_url": "https://render.worldofwarcraft.com/forever-eu/icons/56/132762.jpg",
      },
      {
        "item_id": 262890,
        "name_ru": "Запечатанное задание искусника",
        "name_en": "Sealed Artisan Order",
        "quality": "RARE",
        "item_class_ru": "Расходуемые",
        "item_class_en": "Consumable",
        "sell_price": 0,
        "icon_url": "https://render.worldofwarcraft.com/forever-eu/icons/56/134327.jpg",
      },
      {
        "item_id": 19933,
        "name_ru": "Светящаяся кровь скорпида",
        "name_en": "Glowing Scorpid Blood",
        "quality": "COMMON",
        "item_class_ru": "Задания",
        "item_class_en": "Quest",
        "sell_price": 0,
        "icon_url": "https://render.worldofwarcraft.com/forever-eu/icons/56/132379.jpg",
      },
    ]
  )
  ts = datetime(2026, 12, 19, 10, 0, tzinfo=timezone.utc).isoformat()
  with storage._connect() as conn:
    cur = conn.execute(
      """
      INSERT INTO snapshots (
        fetched_at, region, ruleset_id, house_id, source_type,
        last_modified, raw_lots_count, items_count
      )
      VALUES (?, 'eu', 1, 113, 'commodities', ?, 500, 3)
      """,
      (ts, ts),
    )
    sid = int(cur.lastrowid)
    # 248698: market min 240c (user listed at 285c -> UNDERCUT!)
    conn.execute(
      "INSERT INTO orderbook VALUES (?, 248698, 1, 240, 80, 245, 260, 290, 24000, 100, 70000, 300, 1200, 40)",
      (sid,),
    )
    # 262890: market min 255c (user listed at 255c -> NOT undercut)
    conn.execute(
      "INSERT INTO orderbook VALUES (?, 262890, 1, 255, 50, 260, 280, 310, 20400, 80, 60000, 220, 900, 30)",
      (sid,),
    )
    # 19933: only in bags+bank (50 pcs), market min 2000c
    conn.execute(
      "INSERT INTO orderbook VALUES (?, 19933, 1, 2000, 10, 2100, 2200, 2500, 40000, 20, 90000, 40, 120, 10)",
      (sid,),
    )
  return storage


class TestV25PortfolioAndAddon(unittest.TestCase):
  def test_lua_saved_variables_parser(self) -> None:
    parsed = parse_lua_saved_variables(SAMPLE_LUA)
    self.assertIn("AHFlipperSyncDB", parsed)
    db = parsed["AHFlipperSyncDB"]
    self.assertEqual(db["version"], 1)
    char = db["characters"]["Forever-EU - Thrall"]
    self.assertEqual(char["money"], 831250)
    self.assertEqual(char["bags"][248698], 300)
    self.assertEqual(char["bank"][19933], 10)
    self.assertEqual(char["mail"]["money"], 50000)
    self.assertEqual(len(char["auctions"]), 2)
    self.assertEqual(char["auctions"][0]["unit_price"], 285)
    self.assertFalse(char["auctions"][0]["sold"])
    self.assertEqual(len(char["purchases"]), 2)

  def test_portfolio_valuation_undercut_and_cost_basis(self) -> None:
    with tempfile.TemporaryDirectory() as tmp:
      storage = _seed_portfolio_db(Path(tmp) / "market.db")
      # Manual cost basis override for 262890 (bought before addon: 150c)
      storage.set_cost_basis(262890, 150, "bought manually")

      parsed = parse_lua_saved_variables(SAMPLE_LUA)["AHFlipperSyncDB"]
      result = build_portfolio_summary(
        storage=storage,
        addon_db=parsed,
        region="eu",
        ruleset_id=1,
        house_id=113,
        lang="ru",
        goal_copper=2_000_000,
      )

      # Cash = 831250 + 50000 mail = 881250
      self.assertEqual(result["summary"]["cash_copper"], 881250)
      self.assertEqual(result["summary"]["undercut_count"], 1)
      self.assertEqual(result["summary"]["goal_copper"], 2_000_000)

      by_id = {p["item_id"]: p for p in result["positions"]}
      # 248698: 300 bags + 50 mail + 350 ah = 700 qty
      p_crate = by_id[248698]
      self.assertEqual(p_crate["total_qty"], 700)
      self.assertEqual(p_crate["qty_ah"], 350)
      self.assertEqual(p_crate["qty_bags"], 300)
      self.assertEqual(p_crate["qty_mail"], 50)
      # Weighted avg buy from purchases: (500*100 + 200*170) / 700 = 84000 / 700 = 120c
      self.assertEqual(p_crate["avg_buy_unit"], 120)
      self.assertEqual(p_crate["cost_source"], "addon")
      self.assertTrue(p_crate["is_undercut"])
      self.assertEqual(p_crate["my_ah_min_unit"], 285)
      self.assertEqual(p_crate["market_min_unit"], 240)
      # Breakeven = ceil(120 / 0.95) = 127
      self.assertEqual(p_crate["breakeven_unit"], 127)
      self.assertGreater(p_crate["unrealized_profit_copper"], 0)
      self.assertGreater(p_crate["unrealized_roi_pct"], 80.0)

      # 262890: manual cost basis 150c, NOT undercut
      p_order = by_id[262890]
      self.assertEqual(p_order["avg_buy_unit"], 150)
      self.assertEqual(p_order["cost_source"], "manual")
      self.assertFalse(p_order["is_undercut"])

      # 19933: 40 bags + 10 bank = 50 total
      p_blood = by_id[19933]
      self.assertEqual(p_blood["total_qty"], 50)
      self.assertEqual(p_blood["qty_bank"], 10)

  def test_auto_discover_saved_variables_and_addon_installer(self) -> None:
    with tempfile.TemporaryDirectory() as tmp:
      wow_dir = Path(tmp) / "_forever_"
      addons_dir = wow_dir / "Interface" / "AddOns"
      (addons_dir / "ForeverFishing").mkdir(parents=True)
      (addons_dir / "ForeverFishing" / "ForeverFishing.toc").write_text(
        "## Interface: 11507\n## Title: ForeverFishing\n", encoding="utf-8"
      )

      # Two accounts with SavedVariables; newest should be picked
      sv1 = wow_dir / "WTF" / "Account" / "ACC1" / "SavedVariables"
      sv2 = wow_dir / "WTF" / "Account" / "ACC2" / "SavedVariables"
      sv1.mkdir(parents=True)
      sv2.mkdir(parents=True)
      f1 = sv1 / "AHFlipperSync.lua"
      f2 = sv2 / "AHFlipperSync.lua"
      f1.write_text(SAMPLE_LUA, encoding="utf-8")
      f2.write_text(SAMPLE_LUA, encoding="utf-8")
      os.utime(f1, (1000, 1000))
      os.utime(f2, (2000, 2000))

      found = discover_saved_variables(str(wow_dir))
      self.assertEqual(found, f2)

      # Install addon and verify Interface version auto-detection
      res = install_wow_addon(str(wow_dir))
      self.assertTrue(res["ok"])
      installed_toc = addons_dir / "AHFlipperSync" / "AHFlipperSync.toc"
      installed_lua = addons_dir / "AHFlipperSync" / "AHFlipperSync.lua"
      self.assertTrue(installed_toc.exists())
      self.assertTrue(installed_lua.exists())
      self.assertIn("11507", installed_toc.read_text(encoding="utf-8"))

  def test_service_portfolio_endpoints_and_manual_overrides(self) -> None:
    with tempfile.TemporaryDirectory() as tmp:
      storage = _seed_portfolio_db(Path(tmp) / "market.db")
      wow_dir = Path(tmp) / "_forever_"
      sv_dir = wow_dir / "WTF" / "Account" / "MYACC" / "SavedVariables"
      sv_dir.mkdir(parents=True)
      (wow_dir / "Interface" / "AddOns").mkdir(parents=True)
      (sv_dir / "AHFlipperSync.lua").write_text(SAMPLE_LUA, encoding="utf-8")

      svc = srv_mod.FlipperService.__new__(srv_mod.FlipperService)
      svc.settings = SimpleNamespace(region="eu", ruleset_id=1, house_id=113, client_id="", client_secret="")
      svc.storage = storage
      svc._cache_lock = srv_mod.threading.Lock()
      svc._history_cache = {}
      svc._swings_cache = {}
      svc._blizz_client = None
      svc._meta_inflight = set()
      svc._meta_lock = srv_mod.threading.Lock()

      svc.update_portfolio_settings(wow_dir=str(wow_dir), goal_copper=2_500_000)
      svc.set_cost_basis(248698, 110)

      data = svc.get_portfolio(lang="ru")
      self.assertTrue(data["has_saved_vars"])
      self.assertEqual(data["summary"]["goal_copper"], 2_500_000)
      by_id = {p["item_id"]: p for p in data["positions"]}
      self.assertEqual(by_id[248698]["avg_buy_unit"], 110)
      self.assertEqual(by_id[248698]["cost_source"], "manual")

  def test_latest_orderbook_map_reads_both_commodities_and_auctions_snapshots(self) -> None:
    """Reproduces bug where a newer 'auctions' snapshot hid all 'commodities' market prices."""
    with tempfile.TemporaryDirectory() as tmp:
      storage = _seed_portfolio_db(Path(tmp) / "market.db")
      ts2 = datetime(2026, 12, 19, 10, 1, tzinfo=timezone.utc).isoformat()
      with storage._connect() as conn:
        # Insert a newer 'auctions' (non-commodity) snapshot right after 'commodities'
        cur = conn.execute(
          """
          INSERT INTO snapshots (
            fetched_at, region, ruleset_id, house_id, source_type,
            last_modified, raw_lots_count, items_count
          )
          VALUES (?, 'eu', 1, 113, 'auctions', ?, 100, 1)
          """,
          (ts2, ts2),
        )
        sid_auc = int(cur.lastrowid)
        conn.execute(
          "INSERT INTO orderbook VALUES (?, 6365, 0, 7500, 1, 7500, 7500, 7500, 7500, 1, 7500, 1, 2, 2)",
          (sid_auc,),
        )

      mkt = storage.get_latest_orderbook_map("eu", 1, 113, [248698, 262890, 6365])
      self.assertIn(248698, mkt, "Commodity #248698 must still have live market price")
      self.assertEqual(mkt[248698]["min_unit"], 240)
      self.assertIn(262890, mkt, "Commodity #262890 must still have live market price")
      self.assertEqual(mkt[262890]["min_unit"], 255)
      self.assertIn(6365, mkt, "Non-commodity #6365 must also have live market price")
      self.assertEqual(mkt[6365]["min_unit"], 7500)

  def test_trade_history_sync_dedup_sell_stats_and_memory_cap(self) -> None:
    """TDD: purchases+sales sync into SQLite ledger, deduplicate, compute last/avg sell, and enforce FIFO cap."""
    with tempfile.TemporaryDirectory() as tmp:
      storage = _seed_portfolio_db(Path(tmp) / "market.db")
      now_ts = int(datetime.now(timezone.utc).timestamp())
      lua_with_sales = f"""
      AHFlipperSyncDB = {{
        ["version"] = 2,
        ["characters"] = {{
          ["Forever-EU - Thrall"] = {{
            ["updated_at"] = {now_ts},
            ["money"] = 900000,
            ["bags"] = {{}},
            ["bank"] = {{}},
            ["mail"] = {{ ["money"] = 0, ["items"] = {{}} }},
            ["auctions"] = {{
              {{
                ["auction_id"] = 9001,
                ["item_id"] = 248698,
                ["qty"] = 200,
                ["unit_price"] = 285,
                ["time_left"] = 3,
                ["sold"] = false,
              }},
            }},
            ["purchases"] = {{
              {{ ["ts"] = {now_ts - 7200}, ["item_id"] = 248698, ["qty"] = 400, ["unit_price"] = 120 }},
            }},
            ["sales"] = {{
              {{ ["trade_key"] = "auc:7001", ["ts"] = {now_ts - 3600}, ["item_id"] = 248698, ["qty"] = 100, ["unit_price"] = 250 }},
              {{ ["trade_key"] = "auc:7002", ["ts"] = {now_ts - 1800}, ["item_id"] = 248698, ["qty"] = 100, ["unit_price"] = 290 }},
            }},
          }},
        }},
      }}
      """
      parsed = parse_lua_saved_variables(lua_with_sales)["AHFlipperSyncDB"]

      # Sync twice -> must deduplicate cleanly (still 3 trades total: 1 buy + 2 sells)
      res1 = build_portfolio_summary(
        storage=storage, addon_db=parsed, region="eu", ruleset_id=1, house_id=113, lang="ru"
      )
      res2 = build_portfolio_summary(
        storage=storage, addon_db=parsed, region="eu", ruleset_id=1, house_id=113, lang="ru"
      )

      history = res2["history"]
      self.assertEqual(history["total_count"], 3)
      self.assertEqual(history["max_limit"], 2000)
      self.assertEqual(len(history["items"]), 3)

      # Check sell stats attached to position #248698
      pos = {p["item_id"]: p for p in res2["positions"]}[248698]
      self.assertEqual(pos["last_sell_unit"], 290)
      self.assertEqual(pos["avg_sell_unit"], 270)
      self.assertEqual(pos["sell_count"], 2)

      # Realized 24h profit:
      # 100 * (250*0.95 - 120) + 100 * (290*0.95 - 120) = 100*(117.5) + 100*(155.5) = 27300c
      self.assertGreater(history["stats_24h"]["sold_copper"], 50000)
      self.assertGreater(history["stats_24h"]["realized_profit_copper"], 25000)

      # Test strict FIFO memory cap (e.g. max_rows=5)
      extra = [
        {
          "character": "Forever-EU - Thrall",
          "side": "sell",
          "trade_key": f"cap:{i}",
          "ts": now_ts + i,
          "item_id": 248698,
          "qty": 1,
          "unit_price": 200 + i,
          "cost_unit": 120,
        }
        for i in range(10)
      ]
      storage.ingest_portfolio_trades(extra, max_rows=5)
      capped_rows, capped_total = storage.list_portfolio_trades(limit=50)
      self.assertEqual(capped_total, 5)
      self.assertEqual(len(capped_rows), 5)
      # Newest 5 kept (cap:9 .. cap:5)
      self.assertEqual(capped_rows[0]["unit_price"], 209)
      self.assertEqual(capped_rows[-1]["unit_price"], 205)


if __name__ == "__main__":
  unittest.main()
