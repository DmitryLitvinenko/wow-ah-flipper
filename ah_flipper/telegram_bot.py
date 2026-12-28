"""Zero-dependency Telegram Bot client and background command poller for AH Flipper."""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any, Callable
from urllib.request import Request, urlopen


def _fmt_gold(copper: int | None) -> str:
  if copper is None:
    return "—"
  sign = "-" if copper < 0 else ""
  val = abs(int(round(copper)))
  g, rem = divmod(val, 10000)
  s, c = divmod(rem, 100)
  if g:
    return f"{sign}{g}g {s:02d}s"
  if s:
    return f"{sign}{s}s {c:02d}c"
  return f"{sign}{c}c"


def load_telegram_config(repo_dir: Path) -> dict[str, str]:
  """Read TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID from .env."""
  token = ""
  chat_id = ""
  env_path = repo_dir / ".env"
  if env_path.exists():
    for raw in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
      line = raw.strip()
      if not line or line.startswith("#") or "=" not in line:
        continue
      k, v = line.split("=", 1)
      k = k.strip()
      v = v.strip().strip('"').strip("'")
      if k == "TELEGRAM_BOT_TOKEN":
        token = v
      elif k == "TELEGRAM_CHAT_ID":
        chat_id = v
  return {"token": token, "chat_id": chat_id}


def save_telegram_chat_id(repo_dir: Path, chat_id: str) -> None:
  """Persist TELEGRAM_CHAT_ID into .env without touching other keys."""
  if not chat_id:
    return
  env_path = repo_dir / ".env"
  lines = env_path.read_text(encoding="utf-8").splitlines() if env_path.exists() else []
  lines = [l for l in lines if not l.startswith("TELEGRAM_CHAT_ID=")]
  lines.append(f"TELEGRAM_CHAT_ID={chat_id}")
  env_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def extract_chat_id_from_updates(updates: dict[str, Any]) -> str:
  """Extract the latest user chat_id from Telegram getUpdates JSON."""
  for upd in reversed(updates.get("result") or []):
    msg = upd.get("message") or upd.get("edited_message") or {}
    chat = msg.get("chat") or {}
    cid = chat.get("id")
    if cid is not None:
      return str(cid)
  return ""


def _tg_request(token: str, method: str, payload: dict[str, Any] | None = None, timeout: int = 15) -> dict[str, Any]:
  url = f"https://api.telegram.org/bot{token}/{method}"
  data = json.dumps(payload).encode("utf-8") if payload is not None else None
  headers = {"Content-Type": "application/json"} if data is not None else {}
  req = Request(url, data=data, headers=headers, method="POST" if data is not None else "GET")
  with urlopen(req, timeout=timeout) as resp:
    return json.loads(resp.read().decode("utf-8"))


def send_telegram_message(token: str, chat_id: str, text: str) -> bool:
  """Send a plain/HTML message to Telegram."""
  if not token or not chat_id or not text:
    return False
  try:
    res = _tg_request(
      token,
      "sendMessage",
      {"chat_id": chat_id, "text": text, "parse_mode": "HTML", "disable_web_page_preview": True},
      timeout=10,
    )
    return bool(res.get("ok"))
  except Exception:
    return False


def format_buy_message(actions: dict[str, Any]) -> str:
  buys = actions.get("buy") or []
  cash = int((actions.get("summary") or {}).get("cash_copper") or 0)
  if not buys:
    return f"<b>Что купить сейчас</b> (нал: {_fmt_gold(cash)})\nСейчас нет безопасных сделок — ждём следующий срез."
  lines = [f"<b>Что купить сейчас</b> (нал: {_fmt_gold(cash)}, лимит 22%):"]
  for i, b in enumerate(buys[:6], 1):
    lines.append(
      f"{i}. <b>{b['name']}</b> [{b.get('regime', 'RANGE')}]\n"
      f"   Купить: {_fmt_gold(b['buy_max'])} ×{b['suggested_qty']} ({_fmt_gold(b['suggested_budget'])}) → "
      f"Продать: {_fmt_gold(b['sell_target'])}\n"
      f"   Профит: <b>+{_fmt_gold(b['est_profit_copper'])} (+{b['roi_pct']}%)</b> · {b.get('sell_window', '6-24h')}"
    )
  return "\n".join(lines)


def format_lots_message(actions: dict[str, Any]) -> str:
  lots = actions.get("my_lots") or []
  if not lots:
    return "<b>Мои лоты</b>\nНет активных лотов на аукционе."
  badge_map = {
    "CUT_LOSS": "🔴 РЕЗАТЬ",
    "REPRICE": "🟡 ПЕРЕСТАВИТЬ",
    "HOLD": "🔵 ДЕРЖАТЬ",
    "OK": "🟢 ТОП",
  }
  lines = [f"<b>Мои лоты на аукционе ({len(lots)})</b>:"]
  for l in lots[:10]:
    badge = badge_map.get(l.get("action", "OK"), l.get("action", "OK"))
    adv = f" → <b>{_fmt_gold(l['suggested_price'])}</b>" if l.get("action") != "OK" else ""
    lines.append(
      f"• <b>{l['name']}</b> ×{l['qty_ah']} — {badge}{adv}\n"
      f"  Мой: {_fmt_gold(l['my_price'])} | Рынок: {_fmt_gold(l['market_price'])} [{l.get('regime', 'RANGE')}]"
    )
  return "\n".join(lines)


def format_status_message(actions: dict[str, Any]) -> str:
  s = actions.get("summary") or {}
  stale = actions.get("addon_stale_hours")
  stale_str = f"{stale}ч назад" if stale is not None else "нет данных"
  return (
    "<b>AH Flipper — Статус</b>\n"
    f"Наличка: <b>{_fmt_gold(s.get('cash_copper'))}</b>\n"
    f"На ауке: <b>{_fmt_gold(s.get('ah_value_copper'))}</b>\n"
    f"Капитал: <b>{_fmt_gold(s.get('total_net_worth_copper'))}</b> ({s.get('goal_progress_pct', 0)}% от 200g)\n"
    f"Синк аддона: {stale_str}"
  )


def handle_bot_command(text: str, get_actions_fn: Callable[[], dict[str, Any]]) -> str:
  """Route incoming Telegram bot commands (/start, /buy, /lots, /status)."""
  cmd = (text or "").strip().split()[0].lower().split("@")[0] if (text or "").strip() else ""
  if cmd in ("/buy", "купить"):
    return format_buy_message(get_actions_fn())
  if cmd in ("/lots", "лоты"):
    return format_lots_message(get_actions_fn())
  if cmd in ("/status", "статус"):
    return format_status_message(get_actions_fn())
  return (
    "<b>WoW AH Flipper Bot</b>\n"
    "Доступные команды:\n"
    "/buy — что купить сейчас (без падающих ножей)\n"
    "/lots — статус твоих лотов и советы\n"
    "/status — наличка, капитал и прогресс к 200g"
  )


class TelegramBotWorker:
  """Background long-polling thread for interactive Telegram commands."""

  def __init__(
    self,
    repo_dir: Path,
    get_actions_fn: Callable[[], dict[str, Any]],
    log_fn: Callable[[str], None] | None = None,
  ) -> None:
    self.repo_dir = repo_dir
    self.get_actions_fn = get_actions_fn
    self.log_fn = log_fn
    self._stop = threading.Event()
    self._thread: threading.Thread | None = None

  def start(self) -> None:
    cfg = load_telegram_config(self.repo_dir)
    if not cfg["token"]:
      return
    self._thread = threading.Thread(target=self._run, daemon=True)
    self._thread.start()

  def stop(self) -> None:
    self._stop.set()

  def _run(self) -> None:
    offset = 0
    if self.log_fn:
      self.log_fn("[Telegram] Bot listener started (@flamio_ah_bot)")
    while not self._stop.is_set():
      cfg = load_telegram_config(self.repo_dir)
      token = cfg["token"]
      if not token:
        time.sleep(10)
        continue
      try:
        res = _tg_request(
          token,
          "getUpdates",
          {"offset": offset, "timeout": 20, "allowed_updates": ["message"]},
          timeout=25,
        )
        for upd in res.get("result") or []:
          offset = max(offset, int(upd.get("update_id") or 0) + 1)
          msg = upd.get("message") or {}
          chat_id = str((msg.get("chat") or {}).get("id") or "")
          text = str(msg.get("text") or "")
          if not chat_id:
            continue
          if not cfg["chat_id"]:
            save_telegram_chat_id(self.repo_dir, chat_id)
            cfg["chat_id"] = chat_id
            if self.log_fn:
              self.log_fn(f"[Telegram] Linked chat_id={chat_id}")
          # Only reply to the owner's chat_id once linked
          if cfg["chat_id"] and chat_id != cfg["chat_id"]:
            continue
          reply = handle_bot_command(text, self.get_actions_fn)
          send_telegram_message(token, chat_id, reply)
      except Exception:
        time.sleep(5)
