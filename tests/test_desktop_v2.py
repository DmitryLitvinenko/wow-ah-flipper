"""Comprehensive feature tests for Desktop v2.0 backend, scanner, 1c swings, RU/EN, console & lifecycle."""

from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from ah_flipper.storage import MarketStorage
from desktop.backend import server as srv_mod


def _seed_test_db(db_path: Path) -> MarketStorage:
  """Create a realistic multi-day SQLite DB with both 1c-deposit and vendor-priced items."""
  storage = MarketStorage(db_path)
  base = datetime(2026, 12, 14, 0, 0, tzinfo=timezone.utc)

  # Cache both RU and EN locales
  storage.save_item_locales(
    "ru",
    {
      1001: {"name": "Запечатанное задание искусника", "vendor_price": 0},
      1002: {"name": "Эликсир духа", "vendor_price": 150},
      1003: {"name": "Ящик: текстиль умельца", "vendor_price": None},
    },
  )
  storage.save_item_locales(
    "en",
    {
      1001: {"name": "Sealed Artisan Writ", "vendor_price": 0},
      1002: {"name": "Elixir of Spirit", "vendor_price": 150},
      1003: {"name": "Contraband Crate: Expert Textile", "vendor_price": None},
    },
  )

  # Insert 36 hourly snapshots across 2 days (Dec 14..Dec 15)
  with storage._connect() as conn:
    for i in range(36):
      ts = (base + timedelta(hours=i)).isoformat()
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

      # Item 1001 (1c deposit): oscillates 650..950, dips to 400 on final snapshot (~70%+ ROI, >200c unit profit)
      osc1 = 650 + (i % 4) * 90
      min1 = 400 if i == 35 else osc1
      qty1 = 1200 - (i % 6) * 140 if i < 35 else 600
      conn.execute(
        """
        INSERT INTO orderbook (
          snapshot_id, item_id, is_commodity, min_unit, qty_at_min,
          p10_unit, p25_unit, median_unit, reset_cost_to_p10, reset_qty_to_p10,
          reset_cost_to_median, reset_qty_to_median, total_qty, listings
        )
        VALUES (?, 1001, 1, ?, 15, ?, ?, ?, 6000, 15, 20000, 40, ?, 40)
        """,
        (sid, min1, max(min1 + 60, 740), 780, 820, qty1),
      )

      # Item 1002 (vendor_price=150 -> NOT 1c deposit): oscillates 1850..2180, dips to 1500 (~25% ROI)
      osc2 = 1850 + (i % 4) * 110
      min2 = 1500 if i == 35 else osc2
      qty2 = 900 - (i % 5) * 90 if i < 35 else 500
      conn.execute(
        """
        INSERT INTO orderbook (
          snapshot_id, item_id, is_commodity, min_unit, qty_at_min,
          p10_unit, p25_unit, median_unit, reset_cost_to_p10, reset_qty_to_p10,
          reset_cost_to_median, reset_qty_to_median, total_qty, listings
        )
        VALUES (?, 1002, 1, ?, 12, ?, ?, ?, 18000, 12, 45000, 25, ?, 35)
        """,
        (sid, min2, max(min2 + 150, 1950), 2050, 2100, qty2),
      )

      # Item 1003 (1c deposit, currently AT median -> not a dip, should appear in "All 1c" but not "Dips only")
      min3 = 220 + (i % 3) * 30
      qty3 = 800 - (i % 4) * 80
      conn.execute(
        """
        INSERT INTO orderbook (
          snapshot_id, item_id, is_commodity, min_unit, qty_at_min,
          p10_unit, p25_unit, median_unit, reset_cost_to_p10, reset_qty_to_p10,
          reset_cost_to_median, reset_qty_to_median, total_qty, listings
        )
        VALUES (?, 1003, 1, ?, 10, ?, ?, ?, 2200, 10, 6000, 25, ?, 30)
        """,
        (sid, min3, min3 + 20, min3 + 40, min3 + 60, qty3),
      )

  return storage


class TestDesktopV2Features(unittest.TestCase):
  def setUp(self) -> None:
    self.tmp = tempfile.TemporaryDirectory()
    self.db_path = Path(self.tmp.name) / "market.db"
    self.log_path = Path(self.tmp.name) / "watch.log"
    self.storage = _seed_test_db(self.db_path)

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

  def test_buy_scanner_names_and_roi_slider_filtering(self) -> None:
    sc_low = self.svc.get_scanner(budget_gold=100, min_roi=12, lang="ru")
    opps_low = sc_low["opportunities"]
    self.assertGreaterEqual(len(opps_low), 1)
    for op in opps_low:
      self.assertTrue(op["localized_name"], "Buy Scanner must return real item names")
      self.assertGreaterEqual(op["roi_pct"], 12.0)

    # Higher ROI threshold must strictly filter out lower-ROI items
    sc_high = self.svc.get_scanner(budget_gold=100, min_roi=45, lang="ru")
    for op in sc_high["opportunities"]:
      self.assertGreaterEqual(op["roi_pct"], 45.0)
    self.assertLessEqual(len(sc_high["opportunities"]), len(opps_low))

    # Impossible ROI must return 0 items
    sc_none = self.svc.get_scanner(budget_gold=100, min_roi=500, lang="ru")
    self.assertEqual(len(sc_none["opportunities"]), 0)

  def test_ru_en_language_switcher(self) -> None:
    sc_ru = self.svc.get_scanner(budget_gold=100, min_roi=12, lang="ru")
    sc_en = self.svc.get_scanner(budget_gold=100, min_roi=12, lang="en")
    ru_names = {o["item_id"]: o["localized_name"] for o in sc_ru["opportunities"]}
    en_names = {o["item_id"]: o["localized_name"] for o in sc_en["opportunities"]}
    if 1001 in ru_names:
      self.assertEqual(ru_names[1001], "Запечатанное задание искусника")
      self.assertEqual(en_names[1001], "Sealed Artisan Writ")
    if 1002 in ru_names:
      self.assertEqual(ru_names[1002], "Эликсир духа")
      self.assertEqual(en_names[1002], "Elixir of Spirit")

  def test_1c_deposit_swings_all_vs_dips_and_excludes_vendor_items(self) -> None:
    sw_all = self.svc.get_1c_swings(min_daily_vol=100, min_roi=-100, lang="ru")
    ids_all = {x["item_id"] for x in sw_all["items"]}
    self.assertIn(1001, ids_all)
    self.assertIn(1003, ids_all)
    self.assertNotIn(1002, ids_all, "Vendor-priced item must NOT appear in 1c-Deposit Swings")

    for x in sw_all["items"]:
      self.assertLessEqual(x["min_p05"], x["median_hist"])
      self.assertLessEqual(x["median_hist"], x["max_p95"])

    sw_dips = self.svc.get_1c_swings(min_daily_vol=100, min_roi=20, lang="ru")
    ids_dips = {x["item_id"] for x in sw_dips["items"]}
    self.assertIn(1001, ids_dips)
    self.assertNotIn(1003, ids_dips)

  def test_date_range_since_filter(self) -> None:
    full = self.svc.get_scanner(budget_gold=100, min_roi=12, lang="ru")
    filtered = self.svc.get_scanner(budget_gold=100, min_roi=12, lang="ru", since_iso="2026-12-15")
    self.assertEqual(full["snapshots_count"], 36)
    self.assertEqual(filtered["snapshots_count"], 12)

  def test_item_inspector_heatmap_and_ladder(self) -> None:
    ins = self.svc.get_item_inspector(1001, lang="ru", limit=168, qty=100, buy_price=140)
    self.assertEqual(ins["name"], "Запечатанное задание искусника")
    self.assertTrue(ins["is_1c_deposit"])
    self.assertEqual(len(ins["series"]), 36)
    self.assertIsNotNone(ins["heatmap"]["best_buy_window"])
    self.assertEqual(sum(t["qty"] for t in ins["ladder"]["tiers"]), 100)
    self.assertEqual(ins["ladder"]["recommended_duration_hours"], 24)

  def test_status_2gb_limit_and_date_bounds(self) -> None:
    with patch.object(srv_mod, "DB_PATH", self.db_path), patch.object(srv_mod, "WATCH_LOG_PATH", self.log_path):
      st = self.svc.get_status()
      self.assertEqual(st["db_limit_mb"], 2048.0)
      self.assertEqual(st["min_date"], "2026-12-14")
      self.assertEqual(st["max_date"], "2026-12-15")
      self.assertEqual(st["total_snapshots"], 36)
      self.assertFalse(st["db_warning"])

  def test_console_start_and_stop_toggle(self) -> None:
    with (
      patch.object(srv_mod, "ROOT_DIR", Path(self.tmp.name)),
      patch.object(srv_mod, "WATCH_LOG_PATH", self.log_path),
      patch.object(self.svc, "get_status", return_value={"watch_running": False}),
      patch.object(srv_mod.subprocess, "run") as mock_run,
    ):
      mock_run.return_value = MagicMock(returncode=0)
      res_start = self.svc.launch_watch_console(minute=4)
      self.assertTrue(res_start["ok"])
      runner = Path(self.tmp.name) / "data" / "run_watch.command"
      self.assertTrue(runner.exists())
      self.assertIn("cli.py watch --analyze --minute 4", runner.read_text(encoding="utf-8"))
      mock_run.assert_called_once()
      self.assertEqual(mock_run.call_args[0][0][:3], ["open", "-a", "Terminal"])

      res_stop = self.svc.stop_watch_console()
      self.assertTrue(res_stop["ok"])
      self.assertEqual(mock_run.call_args[0][0], ["pkill", "-TERM", "-f", "cli.py watch"])

      log_txt = self.log_path.read_text(encoding="utf-8")
      self.assertIn("Watch console STARTED", log_txt)
      self.assertIn("Watch console STOPPED", log_txt)

  def test_unified_table_schema_across_all_three_tabs(self) -> None:
    required_keys = {
      "item_id",
      "name",
      "is_1c_deposit",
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
    }
    self.storage.upsert_watchlist(1001)
    self.storage.upsert_watchlist(1002)

    sc = self.svc.get_scanner(budget_gold=100, min_roi=12, lang="ru")
    sw = self.svc.get_1c_swings(min_daily_vol=100, min_roi=-100, lang="ru")
    fav = self.svc.get_watchlist_enriched(lang="ru")

    self.assertGreaterEqual(len(sc["opportunities"]), 1)
    self.assertGreaterEqual(len(sw["items"]), 2)
    self.assertEqual(len(fav["items"]), 2)

    for tab_name, rows in [
      ("scanner", sc["opportunities"]),
      ("swings", sw["items"]),
      ("favorites", fav["items"]),
    ]:
      for row in rows:
        missing = required_keys - set(row.keys())
        self.assertEqual(missing, set(), f"Tab {tab_name} missing unified keys: {missing}")
        self.assertGreater(row["target_price"], 0)
        self.assertGreaterEqual(row["wall_cost"], 0)

  def test_favorites_search_add_and_remove(self) -> None:
    res_ru = self.storage.search_items("искусника", lang="ru")
    self.assertEqual(len(res_ru), 1)
    self.assertEqual(res_ru[0]["item_id"], 1001)

    res_en = self.storage.search_items("Spirit", lang="en")
    self.assertEqual(len(res_en), 1)
    self.assertEqual(res_en[0]["item_id"], 1002)

    res_id = self.storage.search_items("1003", lang="ru")
    self.assertEqual(len(res_id), 1)
    self.assertEqual(res_id[0]["item_id"], 1003)

    self.storage.upsert_watchlist(1001)
    self.assertEqual(self.svc.get_watchlist_enriched(lang="ru")["count"], 1)
    self.storage.remove_watchlist(1001)
    self.assertEqual(self.svc.get_watchlist_enriched(lang="ru")["count"], 0)

  def test_shutdown_and_restart_do_not_kill_console_watch(self) -> None:
    fake_srv = MagicMock()
    with (
      patch.object(srv_mod, "SERVER_INSTANCE", fake_srv),
      patch.object(srv_mod.subprocess, "run") as mock_run,
    ):
      srv_mod.schedule_app_shutdown(delay_sec=0.01)
      srv_mod.time.sleep(0.05)
      self.assertFalse(srv_mod.RESTART_REQUESTED)
      fake_srv.shutdown.assert_called()
      mock_run.assert_not_called()  # Never calls pkill on cli.py watch!

      fake_srv.reset_mock()
      srv_mod.schedule_app_restart(delay_sec=0.01)
      srv_mod.time.sleep(0.05)
      self.assertTrue(srv_mod.RESTART_REQUESTED)
      fake_srv.shutdown.assert_called_once()
      mock_run.assert_not_called()
      srv_mod.RESTART_REQUESTED = False

  def test_blizzard_item_meta_icons_quality_and_categories(self) -> None:
    self.storage.save_item_meta(
      [
        {
          "item_id": 1001,
          "name_ru": "Запечатанное задание искусника",
          "name_en": "Sealed Artisan's Writ",
          "quality": "RARE",
          "item_class_ru": "Расходуемые",
          "item_class_en": "Consumable",
          "sell_price": 0,
          "icon_url": "https://render.worldofwarcraft.com/forever-eu/icons/56/134328.jpg",
        },
        {
          "item_id": 1002,
          "name_ru": "Эликсир духа",
          "name_en": "Elixir of Spirit",
          "quality": "COMMON",
          "item_class_ru": "Расходуемые",
          "item_class_en": "Consumable",
          "sell_price": 150,
          "icon_url": "https://render.worldofwarcraft.com/forever-eu/icons/56/134830.jpg",
        },
      ]
    )

    sc_ru = self.svc.get_scanner(budget_gold=100, min_roi=12, lang="ru")
    by_id = {o["item_id"]: o for o in sc_ru["opportunities"]}
    self.assertIn(1001, by_id)
    self.assertEqual(by_id[1001]["quality"], "RARE")
    self.assertEqual(by_id[1001]["category"], "Расходуемые")
    self.assertTrue(by_id[1001]["icon_url"].endswith("134328.jpg"))
    self.assertTrue(by_id[1001]["is_1c_deposit"])

    ins_en = self.svc.get_item_inspector(1001, lang="en")
    self.assertEqual(ins_en["name"], "Sealed Artisan's Writ")
    self.assertEqual(ins_en["category"], "Consumable")
    self.assertEqual(ins_en["quality"], "RARE")
    self.assertTrue(ins_en["icon_url"].endswith("134328.jpg"))

  def test_cyrillic_case_insensitive_and_multiword_search(self) -> None:
    # Capitalized Cyrillic 'Я' must match lowercase 'я' inside 'Перехваченный ящик...'
    self.storage.save_item_locales(
      "ru",
      {1004: {"name": "Перехваченный ящик: текстиль искусника", "vendor_price": 0}},
    )
    res_caps = self.storage.search_items("Ящик: текстиль искусника", lang="ru")
    self.assertEqual([r["item_id"] for r in res_caps], [1004])

    # Multi-word non-contiguous tokens must also match
    res_tokens = self.storage.search_items("ящик искусника", lang="ru")
    self.assertEqual([r["item_id"] for r in res_tokens], [1004])

  def test_empty_search_returns_suggestions_with_meta(self) -> None:
    self.storage.save_item_meta(
      [
        {
          "item_id": 1001,
          "name_ru": "Запечатанное задание искусника",
          "name_en": "Sealed Artisan's Writ",
          "quality": "RARE",
          "item_class_ru": "Расходуемые",
          "item_class_en": "Consumable",
          "sell_price": 0,
          "icon_url": "https://render.worldofwarcraft.com/forever-eu/icons/56/134328.jpg",
        }
      ]
    )
    suggestions = self.svc.search_items_enriched("", lang="ru", limit=10)
    self.assertGreaterEqual(len(suggestions), 1)
    by_id = {x["item_id"]: x for x in suggestions}
    self.assertIn(1001, by_id)
    self.assertTrue(by_id[1001]["icon_url"].endswith("134328.jpg"))
    self.assertEqual(by_id[1001]["quality"], "RARE")

  def test_status_includes_next_snapshot_countdown(self) -> None:
    # Before :04 -> same hour
    t_before = datetime(2026, 12, 19, 10, 1, 54, tzinfo=timezone.utc)
    nxt, sec = srv_mod.compute_next_snapshot_eta(t_before, minute=4)
    self.assertEqual(nxt, datetime(2026, 12, 19, 10, 4, 0, tzinfo=timezone.utc))
    self.assertEqual(sec, 126)

    # After :04 -> next hour
    t_after = datetime(2026, 12, 19, 10, 5, 0, tzinfo=timezone.utc)
    nxt2, sec2 = srv_mod.compute_next_snapshot_eta(t_after, minute=4)
    self.assertEqual(nxt2, datetime(2026, 12, 19, 11, 4, 0, tzinfo=timezone.utc))
    self.assertEqual(sec2, 3540)

    # Exact :04:00 -> next hour (3600s)
    t_exact = datetime(2026, 12, 19, 10, 4, 0, tzinfo=timezone.utc)
    nxt3, sec3 = srv_mod.compute_next_snapshot_eta(t_exact, minute=4)
    self.assertEqual(nxt3, datetime(2026, 12, 19, 11, 4, 0, tzinfo=timezone.utc))
    self.assertEqual(sec3, 3600)

    st = self.svc.get_status()
    self.assertIn("next_snapshot_at", st)
    self.assertIn("next_snapshot_in_sec", st)
    self.assertEqual(st["watch_minute"], 4)
    self.assertGreater(st["next_snapshot_in_sec"], 0)
    self.assertLessEqual(st["next_snapshot_in_sec"], 3600)


if __name__ == "__main__":
  unittest.main()
