"""TDD tests for Phase 3 (v4.0): unified Action Center (/api/actions) sizing and lot advice."""

from __future__ import annotations

import unittest

from ah_flipper.actions import build_buy_actions, build_my_lots_actions


class TestActionCenterV40(unittest.TestCase):
  def test_buy_actions_dedupe_block_downtrend_and_enforce_25pct_cash_cap(self) -> None:
    cash = 400_000  # 40g -> 22% cap = 8.8g (88_000c)
    raw = [
      {
        "item_id": 100,
        "name": "Good Potion",
        "strategy": "scanner",
        "buy_unit": 1000,
        "sell_unit": 1500,
        "roi_pct": 42.5,
        "est_daily_vol": 1000.0,
        "regime": "RANGE",
        "score": 90.0,
      },
      {
        "item_id": 100,
        "name": "Good Potion",
        "strategy": "swings",
        "buy_unit": 1000,
        "sell_unit": 1400,
        "roi_pct": 33.0,
        "est_daily_vol": 1000.0,
        "regime": "RANGE",
        "score": 60.0,
      },
      {
        "item_id": 200,
        "name": "Falling Knife Oil",
        "strategy": "scanner",
        "buy_unit": 2500,
        "sell_unit": 4500,
        "roi_pct": 71.0,
        "est_daily_vol": 2000.0,
        "regime": "DOWNTREND",
        "score": 120.0,
      },
    ]
    buys = build_buy_actions(raw, cash_copper=cash, max_bankroll_share=0.22)
    self.assertEqual(len(buys), 1)
    self.assertEqual(buys[0]["item_id"], 100)
    self.assertEqual(buys[0]["strategy"], "scanner")
    # Never exceeds 25% of cash (100_000c)
    self.assertLessEqual(buys[0]["suggested_budget"], int(cash * 0.25))
    self.assertGreater(buys[0]["est_profit_copper"], 0)

  def test_my_lots_actions_classify_reprice_hold_cut_loss_and_ok(self) -> None:
    positions = [
      {
        "item_id": 1,
        "name": "Top Lot",
        "qty_ah": 50,
        "my_ah_min_unit": 1000,
        "market_min_unit": 1000,
        "breakeven_unit": 800,
        "is_undercut": False,
      },
      {
        "item_id": 2,
        "name": "Profitable Undercut",
        "qty_ah": 40,
        "my_ah_min_unit": 1500,
        "market_min_unit": 1200,
        "breakeven_unit": 900,
        "is_undercut": True,
      },
      {
        "item_id": 3,
        "name": "Stuck Range Dip",
        "qty_ah": 30,
        "my_ah_min_unit": 1500,
        "market_min_unit": 800,
        "breakeven_unit": 1000,
        "is_undercut": True,
      },
      {
        "item_id": 4,
        "name": "Falling Knife Lot",
        "qty_ah": 100,
        "my_ah_min_unit": 1200,
        "market_min_unit": 850,
        "breakeven_unit": 1150,
        "is_undercut": True,
      },
    ]
    regimes = {1: "RANGE", 2: "RANGE", 3: "RANGE", 4: "DOWNTREND"}
    windows = {3: "20-23"}
    actions = build_my_lots_actions(positions, regimes_by_id=regimes, sell_windows_by_id=windows)
    by_id = {a["item_id"]: a for a in actions}
    self.assertEqual(by_id[1]["action"], "OK")
    self.assertEqual(by_id[2]["action"], "REPRICE")
    self.assertEqual(by_id[2]["suggested_price"], 1199)
    self.assertEqual(by_id[3]["action"], "HOLD")
    self.assertIn("20-23", by_id[3]["reason"])
    self.assertEqual(by_id[4]["action"], "CUT_LOSS")


if __name__ == "__main__":
  unittest.main()
