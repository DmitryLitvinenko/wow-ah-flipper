"""TDD tests for Phase 4 (v4.1): Signal Journal persistence, evaluation, and win-rate."""

from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ah_flipper.storage import MarketStorage


class TestSignalJournalV41(unittest.TestCase):
  def setUp(self) -> None:
    self.tmp = tempfile.TemporaryDirectory()
    self.storage = MarketStorage(Path(self.tmp.name) / "market.db")

  def tearDown(self) -> None:
    self.tmp.cleanup()

  def test_log_and_evaluate_signal_journal_with_win_rate(self) -> None:
    t0 = datetime(2026, 12, 25, 10, 0, tzinfo=timezone.utc)
    t1 = t0 + timedelta(hours=30)

    self.storage.log_signals(
      snapshot_id=10,
      created_at=t0.isoformat(),
      signals=[
        {
          "item_id": 1001,
          "strategy": "scanner",
          "buy_max": 1000,
          "sell_target": 1400,
          "regime": "RANGE",
          "confidence": "HIGH",
        },
        {
          "item_id": 1002,
          "strategy": "scanner",
          "buy_max": 2000,
          "sell_target": 2800,
          "regime": "RANGE",
          "confidence": "MEDIUM",
        },
      ],
      max_rows=5000,
    )

    # Evaluate against future max prices: 1001 hit 1450 (WIN), 1002 only hit 1900 (LOSS)
    evaluated = self.storage.evaluate_signal_outcomes(
      now_utc=t1,
      future_max_price_fn=lambda item_id, since_iso: 1450 if item_id == 1001 else 1900,
    )
    self.assertEqual(evaluated, 2)

    rates = self.storage.get_strategy_win_rates(days=7, now_utc=t1)
    self.assertIn("scanner", rates)
    self.assertEqual(rates["scanner"]["total"], 2)
    self.assertEqual(rates["scanner"]["wins"], 1)
    self.assertEqual(rates["scanner"]["win_rate_pct"], 50.0)

  def test_fifo_cap_enforced_on_signal_journal(self) -> None:
    t0 = datetime(2026, 12, 25, 10, 0, tzinfo=timezone.utc)
    signals = [
      {
        "item_id": 100 + i,
        "strategy": "swings",
        "buy_max": 500,
        "sell_target": 800,
        "regime": "RANGE",
        "confidence": "MEDIUM",
      }
      for i in range(10)
    ]
    self.storage.log_signals(snapshot_id=1, created_at=t0.isoformat(), signals=signals, max_rows=5)
    rows = self.storage.list_signal_journal(limit=20)
    self.assertEqual(len(rows), 5)


if __name__ == "__main__":
  unittest.main()
