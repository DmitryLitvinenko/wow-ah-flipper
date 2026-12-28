"""TDD tests for v4.1 Telegram bot integration (formatting, commands, config, chat_id detection)."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from ah_flipper.telegram_bot import (
  extract_chat_id_from_updates,
  format_buy_message,
  format_hourly_digest,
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
    self.assertIn("110g 00s", status_msg)
    self.assertNotIn("200g", status_msg)

    help_msg = handle_bot_command("/start", lambda: sample_actions)
    self.assertIn("/buy", help_msg)
    self.assertIn("/superbuy", help_msg)
    self.assertIn("/lots", help_msg)
    self.assertIn("/status", help_msg)

  def test_superbuy_filters_strictly_and_excludes_held_items(self) -> None:
    actions = {
      "summary": {"cash_copper": 500_000},
      "my_lots": [{"item_id": 10, "name": "Already Held", "qty_ah": 200}],
      "buy": [
        {
          "item_id": 10,
          "name": "Already Held",
          "regime": "RANGE",
          "buy_max": 100,
          "sell_target": 200,
          "suggested_qty": 500,
          "suggested_budget": 50_000,
          "est_profit_copper": 45_000,
          "roi_pct": 90.0,
          "est_daily_vol": 2000.0,
          "sell_window": "6-24h",
        },
        {
          "item_id": 20,
          "name": "Tiny Profit Toy",
          "regime": "UPTREND",
          "buy_max": 100,
          "sell_target": 180,
          "suggested_qty": 50,
          "suggested_budget": 5_000,
          "est_profit_copper": 3_500,  # < 2g -> filtered out
          "roi_pct": 70.0,
          "est_daily_vol": 150.0,  # < 400/d -> filtered out
          "sell_window": "6-24h",
        },
        {
          "item_id": 30,
          "name": "Super Crate",
          "regime": "RANGE",
          "buy_max": 2000,
          "sell_target": 3300,
          "suggested_qty": 40,
          "suggested_budget": 80_000,
          "est_profit_copper": 45_400,  # +4.5g
          "roi_pct": 56.7,
          "est_daily_vol": 900.0,
          "sell_window": "6-24h",
        },
      ],
    }
    msg = handle_bot_command("/superbuy", lambda: actions)
    self.assertIn("Super Crate", msg)
    self.assertNotIn("Already Held", msg)
    self.assertNotIn("Tiny Profit Toy", msg)

  def test_item_price_lookup_via_command_or_plain_text(self) -> None:
    def fake_lookup(query: str):
      if "масло" in query.lower():
        return {
          "item_id": 3824,
          "name": "Масло Тьмы",
          "vendor_price": 150,
          "is_1c_deposit": False,
          "regime": {"regime": "DOWNTREND", "slope_pct_per_day": -14.2},
          "stats": {
            "current_min": 2500,
            "min_p05": 2480,
            "median_hist": 4500,
            "max_p95": 7000,
            "est_daily_vol": 4500,
          },
          "heatmap": {
            "best_buy_window": {"window": "08-11", "median_min": 2500},
            "best_sell_window": {"window": "20-23", "median_min": 4200},
          },
        }
      return None

    msg1 = handle_bot_command("/p Масло Тьмы", lambda: {}, lookup_item_fn=fake_lookup)
    self.assertIn("Масло Тьмы", msg1)
    self.assertIn("DOWNTREND", msg1)
    self.assertIn("20-23", msg1)

    msg2 = handle_bot_command("масло", lambda: {}, lookup_item_fn=fake_lookup)
    self.assertIn("Масло Тьмы", msg2)

  def test_hourly_digest_combines_status_lots_and_buys_and_toggle(self) -> None:
    sample = {
      "summary": {
        "cash_copper": 570_000,
        "ah_value_copper": 590_000,
        "total_net_worth_copper": 1_200_000,
        "goal_progress_pct": 60.0,
      },
      "addon_stale_hours": 0.2,
      "my_lots": [
        {
          "item_id": 279964,
          "name": "Теплица",
          "qty_ah": 50,
          "action": "REPRICE",
          "my_price": 3389,
          "market_price": 3384,
          "suggested_price": 3383,
          "regime": "DOWNTREND",
        }
      ],
      "buy": [
        {
          "item_id": 248706,
          "name": "Ящик слитков",
          "regime": "RANGE",
          "buy_max": 2000,
          "sell_target": 3300,
          "suggested_qty": 40,
          "suggested_budget": 80_000,
          "est_profit_copper": 45_400,
          "roi_pct": 56.7,
          "est_daily_vol": 900.0,
          "sell_window": "6-24h",
        }
      ],
    }
    digest = format_hourly_digest(sample)
    self.assertIn("57g 00s", digest)
    self.assertIn("Теплица", digest)
    self.assertIn("Ящик слитков", digest)

    state = {"enabled": True}
    off_msg = handle_bot_command(
      "/digest off",
      lambda: sample,
      set_digest_fn=lambda v: state.__setitem__("enabled", v),
    )
    self.assertFalse(state["enabled"])
    self.assertIn("выкл", off_msg.lower())


if __name__ == "__main__":
  unittest.main()
