"""TDD tests for Phase 5 (v4.2): honest demand filtering and macOS notification debouncing."""

from __future__ import annotations

import unittest

from ah_flipper.analytics import compute_demand_flow
from ah_flipper.notifier import evaluate_notifications


class TestHonestDemandAndNotifyV42(unittest.TestCase):
  def test_demand_flow_ignores_qty_drop_when_price_crashes_over_10pct_same_hour(self) -> None:
    series = [
      {"fetched_at": "2026-12-28T10:00:00+00:00", "min_unit": 1000, "total_qty": 500},
      # Price dropped -20% in same hour -> cancel/reprice, NOT a real buyout
      {"fetched_at": "2026-12-28T11:00:00+00:00", "min_unit": 800, "total_qty": 300},
      # Normal buyout: price steady (+2%), qty dropped by 50
      {"fetched_at": "2026-12-28T12:00:00+00:00", "min_unit": 816, "total_qty": 250},
    ]
    res = compute_demand_flow(series)
    self.assertTrue(res["summary"]["estimated"])
    self.assertEqual(res["points"][0]["bought_qty"], 0)
    self.assertEqual(res["points"][1]["bought_qty"], 50)
    self.assertEqual(res["summary"]["total_bought"], 50)

  def test_evaluate_notifications_triggers_and_debounces_3h(self) -> None:
    now = 1_700_010_000
    portfolio = {
      "last_sync_ts": now - 8000,  # > 2h stale
      "positions": [
        {"item_id": 10, "name": "Test Potion", "qty_ah": 20, "is_undercut": True, "market_min_unit": 900},
      ],
    }
    favorites = [
      {"item_id": 20, "name": "Fav Herb", "current_min": 400, "target_buy": 500},
    ]
    last_sent: dict[str, int] = {}

    alerts1 = evaluate_notifications(portfolio, favorites, last_sent, now_ts=now, debounce_sec=10800)
    keys1 = {a["key"] for a in alerts1}
    self.assertIn("undercut:10", keys1)
    self.assertIn("fav_buy:20", keys1)
    self.assertIn("stale_addon", keys1)

    # Mark sent and check debounce 1 hour later -> 0 alerts
    for a in alerts1:
      last_sent[a["key"]] = now
    alerts2 = evaluate_notifications(portfolio, favorites, last_sent, now_ts=now + 3600, debounce_sec=10800)
    self.assertEqual(alerts2, [])

    # 4 hours later -> triggers again
    alerts3 = evaluate_notifications(portfolio, favorites, last_sent, now_ts=now + 14400, debounce_sec=10800)
    self.assertEqual(len(alerts3), 3)


if __name__ == "__main__":
  unittest.main()
