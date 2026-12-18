"""Unit tests for the pure Blizzard WoW Forever AH Flipper."""

from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from ah_flipper.backtest import run_walk_forward_backtest
from ah_flipper.config import load_dotenv
from ah_flipper.formatter import render_sparkline_svg
from ah_flipper.localization import parse_wowhead_sell_price
from ah_flipper.orderbook import (
  aggregate_orderbook,
  analyze_orderbook,
  attach_localization,
  build_auctionator_import_string,
  compute_ewma,
  compute_mad_zscore,
  count_median_crossings,
  find_sell_peaks,
  infer_house_fee,
)
from ah_flipper.storage import MarketStorage
from cli import _log_watch, _sleep_until, seconds_until_next_minute


class TestBlizzardFlipper(unittest.TestCase):
  def test_dotenv_parser_and_house_fees(self) -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
      env_file = Path(tmpdir) / ".env"
      env_file.write_text(
        '# comment\nBLIZZARD_CLIENT_ID="abc123"\nBLIZZARD_CLIENT_SECRET=xyz789\n',
        encoding="utf-8",
      )
      parsed = load_dotenv(env_file)
      self.assertEqual(parsed["BLIZZARD_CLIENT_ID"], "abc123")
      self.assertEqual(parsed["BLIZZARD_CLIENT_SECRET"], "xyz789")

    self.assertEqual(infer_house_fee(110), 0.05)
    self.assertEqual(infer_house_fee(113), 0.05)
    self.assertEqual(infer_house_fee(116), 0.15)
    self.assertEqual(infer_house_fee(125), 0.15)

  def test_orderbook_aggregation_and_reset_cost(self) -> None:
    raw_commodities = [
      {"item": {"id": 12360}, "quantity": 2, "unit_price": 10000},
      {"item": {"id": 12360}, "quantity": 8, "unit_price": 15000},
      {"item": {"id": 12360}, "quantity": 30, "unit_price": 25000},
      {"item": {"id": 12360}, "quantity": 20, "unit_price": 26000},
    ]
    summaries = aggregate_orderbook(raw_commodities, is_commodity=True)
    self.assertEqual(len(summaries), 1)
    s = summaries[0]
    self.assertEqual(s.item_id, 12360)
    self.assertEqual(s.min_unit, 10000)
    self.assertEqual(s.qty_at_min, 2)
    self.assertEqual(s.p10_unit, 15000)
    self.assertEqual(s.p25_unit, 25000)
    self.assertEqual(s.median_unit, 25000)
    self.assertEqual(s.reset_qty_to_p10, 2)
    self.assertEqual(s.reset_cost_to_p10, 2 * 10000)
    self.assertEqual(s.reset_qty_to_median, 10)
    self.assertEqual(s.reset_cost_to_median, 2 * 10000 + 8 * 15000)
    self.assertEqual(s.total_qty, 60)
    self.assertEqual(s.listings, 4)

  def test_thin_wall_weighted_reset_and_ru_export(self) -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
      storage = MarketStorage(Path(tmpdir) / "blizz.db")

      for idx, (min_p, qty_min, p10, med, total_q) in enumerate(
        [
          (24000, 10, 24500, 25000, 120),
          (23500, 10, 24000, 25000, 95),
          (15000, 6, 25000, 25000, 70),
        ]
      ):
        raw = [
          {"item": {"id": 12360}, "quantity": qty_min, "unit_price": min_p},
          {"item": {"id": 12360}, "quantity": total_q - qty_min - 3, "unit_price": p10},
          {"item": {"id": 12360}, "quantity": 1, "unit_price": med + 100},
          {"item": {"id": 12360}, "quantity": 1, "unit_price": med + 200},
          {"item": {"id": 12360}, "quantity": 1, "unit_price": med + 300},
        ]
        summaries = aggregate_orderbook(raw, is_commodity=True)
        storage.save_orderbook("eu", 1, 113, "commodities", f"ts-{idx}", len(raw), summaries)

      latest, hist, count, _ = storage.load_history("eu", 1, 113)
      self.assertEqual(count, 3)

      flips = analyze_orderbook(
        latest_rows=latest,
        history_by_item=hist,
        budget_copper=500 * 10000,
        min_listings=5,
        min_total_qty=15,
      )
      self.assertEqual(len(flips), 1)
      op = flips[0]
      expected_reset_cost = 6 * 15000
      self.assertEqual(op.flip_type, "THIN_WALL_RESET")
      self.assertEqual(op.buy_unit, 15000)
      self.assertEqual(op.wall_cost, expected_reset_cost)
      self.assertEqual(op.wall_qty, 6)
      self.assertEqual(op.total_cost, expected_reset_cost)
      self.assertEqual(op.target_sell_unit, 24500)
      self.assertEqual(op.net_profit_unit, int(24500 * 0.95) - 15000)

      localized = attach_localization(
        flips,
        {12360: {"name": "Арканитовый слиток", "vendor_price": 5000}},
      )
      self.assertEqual(localized[0].display_name, "Арканитовый слиток")
      export = build_auctionator_import_string("RuList", localized)
      self.assertEqual(export, 'RuList^"Арканитовый слиток";;;15000')

  def test_troll_wall_at_p50_does_not_inflate_target(self) -> None:
    """Reproduces item #248684 where a 700-unit 1g wall distorted median_unit."""
    raw = [
      {"item": {"id": 248684}, "quantity": 8, "unit_price": 2286},
      {"item": {"id": 248684}, "quantity": 120, "unit_price": 2639},
      {"item": {"id": 248684}, "quantity": 360, "unit_price": 3200},
      {"item": {"id": 248684}, "quantity": 719, "unit_price": 10000},
    ] + [{"item": {"id": 248684}, "quantity": 1, "unit_price": 3300} for _ in range(10)]

    with tempfile.TemporaryDirectory() as tmpdir:
      storage = MarketStorage(Path(tmpdir) / "troll.db")
      summaries = aggregate_orderbook(raw, is_commodity=True)
      self.assertEqual(summaries[0].median_unit, 10000)
      self.assertEqual(summaries[0].p25_unit, 3200)
      storage.save_orderbook("eu", 1, 113, "commodities", "ts-0", len(raw), summaries)

      latest, hist, _, _ = storage.load_history("eu", 1, 113)
      flips = analyze_orderbook(latest, hist, budget_copper=5 * 10000)
      self.assertEqual(len(flips), 1)
      # Target MUST be realistic p25 (3200 = 32s), NEVER the 1g (10000) troll wall
      self.assertEqual(flips[0].target_sell_unit, 3200)
      self.assertLess(flips[0].target_sell_unit, 4500)

  def test_rejects_post_reset_pump_knife(self) -> None:
    """Reproduces item #2748 (page 24) pumped from 4s -> 25s and crashing back to 6.5s."""
    with tempfile.TemporaryDirectory() as tmpdir:
      storage = MarketStorage(Path(tmpdir) / "pump.db")
      history = [
        (396, 60, 396, 420, 131),
        (395, 11, 396, 396, 153),
        (2499, 2, 2500, 3534, 108),
        (652, 7, 2300, 2500, 178),
      ]
      for idx, (min_p, q_min, p10, med, total_q) in enumerate(history):
        raw = [
          {"item": {"id": 2748}, "quantity": q_min, "unit_price": min_p},
          {"item": {"id": 2748}, "quantity": 20, "unit_price": p10},
          {"item": {"id": 2748}, "quantity": max(1, total_q - q_min - 20), "unit_price": med},
        ] + [{"item": {"id": 2748}, "quantity": 1, "unit_price": med + i} for i in range(1, 10)]
        summaries = aggregate_orderbook(raw, is_commodity=True)
        storage.save_orderbook("eu", 1, 113, "commodities", f"ts-{idx}", len(raw), summaries)

      latest, hist, _, _ = storage.load_history("eu", 1, 113)
      flips = analyze_orderbook(latest, hist, budget_copper=5 * 10000)
      self.assertEqual(flips, [])

  def test_rejects_falling_knife_with_rising_supply(self) -> None:
    """Reproduces item #277501 falling 4h straight while supply grows."""
    with tempfile.TemporaryDirectory() as tmpdir:
      storage = MarketStorage(Path(tmpdir) / "knife.db")
      history = [
        (744, 769, 930, 963),
        (699, 742, 899, 1201),
        (549, 695, 777, 1401),
        (345, 500, 775, 1376),
      ]
      for idx, (min_p, p10, med, total_q) in enumerate(history):
        raw = [
          {"item": {"id": 277501}, "quantity": 20, "unit_price": min_p},
          {"item": {"id": 277501}, "quantity": 120, "unit_price": p10},
          {"item": {"id": 277501}, "quantity": total_q - 140, "unit_price": med},
        ] + [{"item": {"id": 277501}, "quantity": 1, "unit_price": med + i} for i in range(1, 10)]
        summaries = aggregate_orderbook(raw, is_commodity=True)
        storage.save_orderbook("eu", 1, 113, "commodities", f"ts-{idx}", len(raw), summaries)

      latest, hist, _, _ = storage.load_history("eu", 1, 113)
      flips = analyze_orderbook(latest, hist, budget_copper=5 * 10000)
      self.assertEqual(flips, [])

  def test_wowhead_sell_price_parser_and_pnl(self) -> None:
    tooltip = (
      '<div class="whtt-sellprice">Цена продажи: '
      '<span class="moneygold">1</span> <span class="moneysilver">25</span> '
      '<span class="moneycopper">50</span></div>'
    )
    self.assertEqual(parse_wowhead_sell_price(tooltip), 12550)

    with tempfile.TemporaryDirectory() as tmpdir:
      storage = MarketStorage(Path(tmpdir) / "pnl.db")
      storage.add_trade(113, "Арканитовый слиток", "buy", 2, 280000)
      storage.add_trade(113, "Арканитовый слиток", "sell", 2, 340000, fee_rate=0.05)
      pnl = storage.get_pnl_summary()
      self.assertEqual(pnl["trades_count"], 2)
      self.assertEqual(pnl["total_spent"], 560000)
      self.assertEqual(pnl["total_revenue"], int(round(680000 * 0.95)))
      self.assertEqual(pnl["net_profit"], int(round(680000 * 0.95)) - 560000)

  def test_watch_next_minute_alignment(self) -> None:
    before = datetime(2026, 12, 11, 14, 20, 0)
    self.assertEqual(seconds_until_next_minute(before, 39), 19 * 60)
    after = datetime(2026, 12, 11, 14, 45, 0)
    self.assertEqual(seconds_until_next_minute(after, 39), 54 * 60)

  def test_watch_sleep_resume_and_file_logging(self) -> None:
    # Target in the past (simulating macOS wake from sleep) returns immediately with woke_late=True
    past = datetime.now() - timedelta(minutes=5)
    self.assertTrue(_sleep_until(past, poll_sec=0.05))

    with tempfile.TemporaryDirectory() as tmpdir:
      log_file = Path(tmpdir) / "watch.log"
      _log_watch("Test heartbeat entry", log_path=log_file)
      text = log_file.read_text(encoding="utf-8")
      self.assertIn("Test heartbeat entry", text)

  def test_quant_mad_ewma_oscillator_and_backtest(self) -> None:
    self.assertAlmostEqual(compute_ewma([100, 100, 200], alpha=0.5), 150.0)
    z, med, mad = compute_mad_zscore([1000, 1100, 900, 1050, 950, 1000], 700)
    self.assertEqual(med, 1000.0)
    self.assertGreater(mad, 0.0)
    self.assertLess(z, -2.0)
    self.assertEqual(count_median_crossings([900, 1100, 900, 1100, 900], 1000.0), 4)

    svg = render_sparkline_svg((100, 150, 120, 180))
    self.assertIn("<svg", svg)
    self.assertIn("<polyline", svg)

    with tempfile.TemporaryDirectory() as tmpdir:
      storage = MarketStorage(Path(tmpdir) / "quant.db")
      # 18 oscillating hourly snapshots (10s <-> 14s) with a clean dip to 8s at idx=12 -> rebounds to 13s
      series = [
        1000, 1300, 1050, 1350, 1000, 1300,
        1050, 1350, 1000, 1300, 1050, 1300,
        800, 1100, 1300, 1350, 1200, 1850,
      ]
      for idx, price in enumerate(series):
        raw = [
          {"item": {"id": 9001}, "quantity": 10, "unit_price": price},
          {"item": {"id": 9001}, "quantity": 80, "unit_price": price + 200},
        ] + [{"item": {"id": 9001}, "quantity": 1, "unit_price": price + 250 + j} for j in range(25)]
        summaries = aggregate_orderbook(raw, is_commodity=True)
        storage.save_orderbook("eu", 1, 113, "commodities", f"ts-{idx}", len(raw), summaries)

      # Walk-forward backtest should detect the dip at idx=12 and win within +3h
      bt_res, count = run_walk_forward_backtest(
        storage=storage,
        region="eu",
        ruleset_id=1,
        house_id=113,
        budget_copper=50 * 10000,
        horizons=[3],
      )
      self.assertEqual(count, len(series))
      self.assertEqual(len(bt_res), 1)
      self.assertGreaterEqual(bt_res[0].signals, 1)
      self.assertEqual(bt_res[0].win_rate_pct, 100.0)

      # Last snapshot at 1500 vs historical ~1100 should surface as a Sell Peak
      latest, hist, _, _ = storage.load_history("eu", 1, 113)
      peaks = find_sell_peaks(latest, hist)
      self.assertEqual(len(peaks), 1)
      self.assertEqual(peaks[0].item_id, 9001)
      self.assertGreater(peaks[0].premium_pct, 20.0)

  def test_rejects_slow_clearing_bottom_wall_dump(self) -> None:
    """Reject a massive dump at min_unit (e.g. 1000 pcs at 250/h = 4h) even if <25% of total supply."""
    # Oscillating 12h history around 600c with ~250 pcs/h net drain
    hist_prices = [580, 620, 590, 630, 575, 615, 585, 625, 595, 610, 590, 605]
    hist_rows = []
    qty = 10000
    for idx, p in enumerate(hist_prices):
      qty = 10000 - (250 if idx % 2 == 1 else 0)
      hist_rows.append(
        {
          "item_id": 262890,
          "is_commodity": 1,
          "min_unit": p,
          "qty_at_min": 20,
          "p10_unit": p + 20,
          "p25_unit": p + 40,
          "median_unit": p + 80,
          "reset_cost_to_p10": 20 * p,
          "reset_qty_to_p10": 20,
          "reset_cost_to_median": 50 * p,
          "reset_qty_to_median": 50,
          "total_qty": qty,
          "listings": 200,
        }
      )

    # Current snapshot: dipped to 280c, but 1000 pcs dumped at 280c (10% of 10000, yet >2.5h to clear)
    dumped_row = {
      "item_id": 262890,
      "is_commodity": 1,
      "min_unit": 280,
      "qty_at_min": 1000,
      "p10_unit": 490,
      "p25_unit": 510,
      "median_unit": 580,
      "reset_cost_to_p10": 1000 * 280,
      "reset_qty_to_p10": 1000,
      "reset_cost_to_median": 2000 * 350,
      "reset_qty_to_median": 2000,
      "total_qty": 10000,
      "listings": 250,
    }
    full_hist = {(262890, 1): hist_rows + [dumped_row]}
    flips = analyze_orderbook([dumped_row], full_hist, budget_copper=50000)
    self.assertEqual(flips, [])

    # With a thin bottom (15 pcs at 280c, < 2.5h to clear), the exact same dip is accepted
    thin_row = dict(dumped_row, qty_at_min=15, reset_qty_to_p10=40, reset_cost_to_p10=40 * 300)
    flips_thin = analyze_orderbook([thin_row], {(262890, 1): hist_rows + [thin_row]}, budget_copper=50000)
    self.assertEqual(len(flips_thin), 1)
    self.assertGreater(flips_thin[0].wall_hours, 0.0)


if __name__ == "__main__":
  unittest.main()
