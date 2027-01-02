"""TDD tests for v5.3: tighter downtrend threshold, consumable priority, held exclusion, and 1c sale sanity check."""

from __future__ import annotations

import unittest
from datetime import datetime, timedelta, timezone

from ah_flipper.actions import build_buy_actions, classify_item_tier
from ah_flipper.analytics import classify_regime


def _daily_series(prices: list[int]) -> list[dict]:
  start = datetime(2026, 12, 20, 10, 0, tzinfo=timezone.utc)
  out = []
  for idx, p in enumerate(prices):
    for h in (0, 8, 16):
      out.append({"fetched_at": (start + timedelta(days=idx, hours=h)).isoformat(), "min_unit": p, "total_qty": 500})
  return out


class TestV53LogicOverhaul(unittest.TestCase):
  def test_slow_bleed_5pct_per_day_is_classified_as_downtrend(self) -> None:
    # -5% per day slow bleed (not steep enough for old -8% threshold, but clearly falling!)
    series = _daily_series([2000, 1900, 1800, 1710, 1620, 1540, 1460])
    res = classify_regime(series)
    self.assertEqual(res["regime"], "DOWNTREND")
    self.assertTrue(res["block_buy"])

  def test_classify_item_tier_distinguishes_consumables_vs_crates_and_orders(self) -> None:
    self.assertEqual(classify_item_tier("Эликсир зловещей регенерации", "Расходуемые", False), "CONSUMABLE")
    self.assertEqual(classify_item_tier("Перехваченный ящик: слитки подмастерья", "Расходуемые", True), "CRATE_ORDER")
    self.assertEqual(classify_item_tier("Запечатанное задание искусника", "Расходуемые", True), "CRATE_ORDER")
    self.assertEqual(classify_item_tier("Бродильный аппарат", "Расходуемые", False), "CRATE_ORDER")
    self.assertEqual(classify_item_tier("Веселый камень", "Разное", True), "CRATE_ORDER")
    self.assertEqual(classify_item_tier("Глаз мурлока", "Хозяйственные товары", False), "TRADE_GOOD")

  def test_buy_actions_prioritize_consumables_and_exclude_held_items(self) -> None:
    raw = [
      {
        "item_id": 1,
        "name": "Перехваченный ящик: руда ученика",
        "category": "Расходуемые",
        "is_1c_deposit": True,
        "strategy": "swings",
        "buy_unit": 100,
        "sell_unit": 160,
        "est_daily_vol": 1000.0,
        "regime": "RANGE",
        "score": 80.0,
      },
      {
        "item_id": 2,
        "name": "Эликсир зловещей регенерации",
        "category": "Расходуемые",
        "is_1c_deposit": False,
        "strategy": "scanner",
        "buy_unit": 7000,
        "sell_unit": 9500,
        "est_daily_vol": 1200.0,
        "regime": "RANGE",
        "score": 60.0,
      },
      {
        "item_id": 3,
        "name": "Уже на ауке зелье",
        "category": "Расходуемые",
        "is_1c_deposit": False,
        "strategy": "scanner",
        "buy_unit": 1000,
        "sell_unit": 1800,
        "est_daily_vol": 1500.0,
        "regime": "RANGE",
        "score": 120.0,
      },
    ]
    buys = build_buy_actions(raw, cash_copper=500_000, held_item_ids={3})
    ids = [b["item_id"] for b in buys]
    self.assertNotIn(3, ids)
    self.assertEqual(ids[0], 2)  # Consumable ranked above crate even with slightly lower raw score
    self.assertEqual(buys[0]["item_tier"], "CONSUMABLE")
    self.assertEqual(buys[1]["item_tier"], "CRATE_ORDER")


if __name__ == "__main__":
  unittest.main()
