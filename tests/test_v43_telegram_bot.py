"""TDD tests for v4.1 Telegram bot integration (formatting, commands, config, chat_id detection)."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from ah_flipper.telegram_bot import (
  extract_chat_id_from_updates,
  format_buy_message,
  format_lots_message,
  format_status_message,
  handle_bot_command,
  load_telegram_config,
)


class TestTelegramBotV41(unittest.TestCase):
  def test_load_telegram_config_from_env(self) -> None:
    with tempfile.TemporaryDirectory() as tmp:
      env_file = Path(tmp) / ".env"
      env_file.write_text(
        "BLIZZARD_CLIENT_ID=abc\nTELEGRAM_BOT_TOKEN=123:XYZ\nTELEGRAM_CHAT_ID=987654\n",
        encoding="utf-8",
      )
      cfg = load_telegram_config(Path(tmp))
      self.assertEqual(cfg["token"], "123:XYZ")
      self.assertEqual(cfg["chat_id"], "987654")

  def test_extract_chat_id_from_updates(self) -> None:
    updates = {
      "ok": True,
      "result": [
        {"update_id": 1, "message": {"chat": {"id": 55512345}, "text": "/start"}},
      ],
    }
    self.assertEqual(extract_chat_id_from_updates(updates), "55512345")
    self.assertEqual(extract_chat_id_from_updates({"ok": True, "result": []}), "")

  def test_format_and_handle_commands(self) -> None:
    sample_actions = {
      "summary": {
        "cash_copper": 400_000,
        "ah_value_copper": 600_000,
        "total_net_worth_copper": 1_100_000,
        "goal_progress_pct": 55.0,
      },
      "addon_stale_hours": 0.3,
      "buy": [
        {
          "name": "Колодец маны",
          "regime": "RANGE",
          "buy_max": 62,
          "sell_target": 85,
          "suggested_qty": 500,
          "suggested_budget": 31_000,
          "est_profit_copper": 9_375,
          "roi_pct": 30.2,
          "sell_window": "6-24h",
        }
      ],
      "my_lots": [
        {
          "name": "Теплица",
          "qty_ah": 50,
          "action": "REPRICE",
          "my_price": 3389,
          "market_price": 3384,
          "suggested_price": 3383,
          "regime": "DOWNTREND",
        }
      ],
    }

    buy_msg = handle_bot_command("/buy", lambda: sample_actions)
    self.assertIn("Колодец маны", buy_msg)
    self.assertIn("+30.2%", buy_msg)

    lots_msg = handle_bot_command("/lots", lambda: sample_actions)
    self.assertIn("Теплица", lots_msg)
    self.assertIn("33s 83c", lots_msg)

    status_msg = handle_bot_command("/status", lambda: sample_actions)
    self.assertIn("40g 00s", status_msg)
    self.assertIn("55.0%", status_msg)

    help_msg = handle_bot_command("/start", lambda: sample_actions)
    self.assertIn("/buy", help_msg)
    self.assertIn("/lots", help_msg)
    self.assertIn("/status", help_msg)


if __name__ == "__main__":
  unittest.main()
