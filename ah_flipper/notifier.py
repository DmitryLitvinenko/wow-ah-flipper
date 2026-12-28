"""Opt-in macOS notification evaluator & sender with per-key debouncing."""

from __future__ import annotations

import subprocess
import sys
from typing import Any


def evaluate_notifications(
  portfolio: dict[str, Any] | None,
  favorites: list[dict[str, Any]] | None,
  last_sent: dict[str, int],
  now_ts: int,
  debounce_sec: int = 10800,
) -> list[dict[str, str]]:
  """Return debounced notification payloads for undercuts, favorite targets, and stale addon."""
  alerts: list[dict[str, str]] = []

  def _can_send(key: str) -> bool:
    prev = int(last_sent.get(key) or 0)
    return (now_ts - prev) >= debounce_sec

  if isinstance(portfolio, dict):
    last_sync = int(portfolio.get("last_sync_ts") or 0)
    if last_sync > 0 and (now_ts - last_sync) >= 7200:
      key = "stale_addon"
      if _can_send(key):
        hours = round((now_ts - last_sync) / 3600.0, 1)
        alerts.append(
          {
            "key": key,
            "title": "AH Flipper: устарели данные аддона",
            "message": f"Последний синк {hours}ч назад — сделай /reload в игре",
          }
        )

    for pos in portfolio.get("positions") or []:
      if int(pos.get("qty_ah") or 0) > 0 and bool(pos.get("is_undercut")):
        iid = int(pos.get("item_id") or 0)
        key = f"undercut:{iid}"
        if iid > 0 and _can_send(key):
          alerts.append(
            {
              "key": key,
              "title": "AH Flipper: перебили лот",
              "message": f"{pos.get('name') or f'#{iid}'} перебили на аукционе",
            }
          )

  for fav in favorites or []:
    iid = int(fav.get("item_id") or 0)
    cur = int(fav.get("current_min") or 0)
    target_buy = int(fav.get("target_buy") or 0)
    if iid > 0 and cur > 0 and target_buy > 0 and cur <= target_buy:
      key = f"fav_buy:{iid}"
      if _can_send(key):
        alerts.append(
          {
            "key": key,
            "title": "AH Flipper: цель покупки в избранном!",
            "message": f"{fav.get('name') or f'#{iid}'} ниже целевой цены",
          }
        )

  return alerts


def send_macos_notification(title: str, message: str) -> bool:
  """Send a native macOS desktop notification via osascript (no-op on non-macOS)."""
  if sys.platform != "darwin":
    return False
  safe_title = title.replace('"', '\\"')
  safe_msg = message.replace('"', '\\"')
  script = f'display notification "{safe_msg}" with title "{safe_title}"'
  try:
    proc = subprocess.run(
      ["osascript", "-e", script],
      capture_output=True,
      text=True,
      timeout=5,
      check=False,
    )
    return proc.returncode == 0
  except Exception:
    return False
