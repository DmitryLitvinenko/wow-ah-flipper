"""Zero-dependency Telegram Bot client and background command poller for AH Flipper."""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any, Callable
from urllib.request import Request, urlopen

BOT_COMMANDS = [
  {"command": "superbuy", "description": "🔥 Жирные сделки (ROI ≥35%, оборот ≥400/д, +2g+)"},
  {"command": "buy", "description": "🛒 Все безопасные сделки сейчас"},
  {"command": "lots", "description": "📦 Мои лоты и что с ними делать"},
  {"command": "status", "description": "📊 Наличка, аукцион и общий капитал"},
  {"command": "p", "description": "🔍 Проверить цену предмета: /p Масло Тьмы"},
  {"command": "digest", "description": "⏰ Вкл/выкл часовую сводку после среза: /digest on|off"},
  {"command": "help", "description": "❓ Что умеет бот"},
]

MAIN_INLINE_KEYBOARD = {
  "inline_keyboard": [
    [
      {"text": "🔥 Super Buy", "callback_data": "/superbuy"},
      {"text": "🛒 Купить", "callback_data": "/buy"},
    ],
    [
      {"text": "📦 Лоты", "callback_data": "/lots"},
      {"text": "📊 Статус", "callback_data": "/status"},
    ],
  ]
}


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
    msg = upd.get("message") or upd.get("edited_message") or (upd.get("callback_query") or {}).get("message") or {}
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


def send_telegram_message(
  token: str,
  chat_id: str,
  text: str,
  with_keyboard: bool = True,
) -> bool:
  """Send an HTML message to Telegram with optional quick-action inline buttons."""
  if not token or not chat_id or not text:
    return False
  payload: dict[str, Any] = {
    "chat_id": chat_id,
    "text": text,
    "parse_mode": "HTML",
    "disable_web_page_preview": True,
  }
  if with_keyboard:
    payload["reply_markup"] = MAIN_INLINE_KEYBOARD
  try:
    res = _tg_request(token, "sendMessage", payload, timeout=10)
    return bool(res.get("ok"))
  except Exception:
    return False


def format_buy_message(actions: dict[str, Any]) -> str:
  buys = actions.get("buy") or []
  cash = int((actions.get("summary") or {}).get("cash_copper") or 0)
  if not buys:
    return f"<b>🛒 Что купить сейчас</b> (нал: {_fmt_gold(cash)})\nСейчас нет безопасных сделок — ждём следующий срез."
  lines = [f"<b>🛒 Что купить сейчас</b> (нал: {_fmt_gold(cash)}, лимит 22%):"]
  for i, b in enumerate(buys[:6], 1):
    icon = "📦" if b.get("item_tier") == "CRATE_ORDER" else ("🌿" if b.get("item_tier") == "TRADE_GOOD" else "🧪")
    lines.append(
      f"{i}. {icon} <b>{b['name']}</b> [{b.get('regime', 'RANGE')}]\n"
      f"   Купить: {_fmt_gold(b['buy_max'])} ×{b['suggested_qty']} ({_fmt_gold(b['suggested_budget'])}) → "
      f"Продать: {_fmt_gold(b['sell_target'])}\n"
      f"   Профит: <b>+{_fmt_gold(b['est_profit_copper'])} (+{b['roi_pct']}%)</b> · {b.get('sell_window', '6-24h')}"
    )
  return "\n".join(lines)


def format_super_buy_message(actions: dict[str, Any]) -> str:
  """Strict sniper filter: high ROI (>=35%), high liquidity (>=400/d), meaningful profit (>=2g), not already held."""
  buys = actions.get("buy") or []
  cash = int((actions.get("summary") or {}).get("cash_copper") or 0)
  min_profit = 10_000 if (0 < cash < 200_000) else 20_000
  held_ids = {int(l.get("item_id") or 0) for l in (actions.get("my_lots") or []) if int(l.get("qty_ah") or 0) > 0}

  elite = [
    b
    for b in buys
    if int(b.get("item_id") or 0) not in held_ids
    and str(b.get("regime") or "").upper() in ("RANGE", "UPTREND", "RECOVERING")
    and float(b.get("roi_pct") or 0.0) >= 35.0
    and float(b.get("est_daily_vol") or 0.0) >= 400.0
    and int(b.get("est_profit_copper") or 0) >= min_profit
  ]
  elite.sort(
    key=lambda b: (
      b.get("item_tier") == "CRATE_ORDER",
      -int(b.get("est_profit_copper") or 0),
      -float(b.get("roi_pct") or 0.0),
    )
  )

  if not elite:
    return (
      f"<b>🔥 Super Buy</b> (нал: {_fmt_gold(cash)})\n"
      f"Сейчас жирных сделок нет (фильтр: ROI ≥35%, оборот ≥400/д, профит ≥{_fmt_gold(min_profit)}, не на ауке).\n"
      "Лучше подождать следующий срез или глянуть /buy."
    )

  lines = [f"<b>🔥 Super Buy — только жирные сделки</b> (нал: {_fmt_gold(cash)}):"]
  for i, b in enumerate(elite[:4], 1):
    lines.append(
      f"{i}. <b>{b['name']}</b> [{b.get('regime', 'RANGE')}]\n"
      f"   Купить: <b>{_fmt_gold(b['buy_max'])}</b> ×{b['suggested_qty']} ({_fmt_gold(b['suggested_budget'])})\n"
      f"   Продать: <b>{_fmt_gold(b['sell_target'])}</b> · Окно: {b.get('sell_window', '6-24h')}\n"
      f"   Профит: <b>+{_fmt_gold(b['est_profit_copper'])} (+{b['roi_pct']}%)</b> · оборот ≈{int(b.get('est_daily_vol') or 0)}/д"
    )
  return "\n".join(lines)


def format_lots_message(actions: dict[str, Any]) -> str:
  lots = actions.get("my_lots") or []
  if not lots:
    return "<b>📦 Мои лоты</b>\nНет активных лотов на аукционе."
  badge_map = {
    "CUT_LOSS": "🔴 РЕЗАТЬ",
    "REPRICE": "🟡 ПЕРЕСТАВИТЬ",
    "HOLD": "🔵 ДЕРЖАТЬ",
    "OK": "🟢 ТОП",
  }
  lines = [f"<b>📦 Мои лоты на аукционе ({len(lots)})</b>:"]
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
    "<b>📊 AH Flipper — Статус</b>\n"
    f"Наличка: <b>{_fmt_gold(s.get('cash_copper'))}</b>\n"
    f"На ауке: <b>{_fmt_gold(s.get('ah_value_copper'))}</b>\n"
    f"Капитал: <b>{_fmt_gold(s.get('total_net_worth_copper'))}</b>\n"
    f"Синк аддона: {stale_str}"
  )


def format_item_lookup_message(item: dict[str, Any]) -> str:
  stats = item.get("stats") or {}
  reg = item.get("regime") or {}
  hm = item.get("heatmap") or {}
  vp = int(item.get("vendor_price") or 0)
  dep_str = "1c (залог 1 медь!)" if item.get("is_1c_deposit") else f"8ч: {_fmt_gold(int(vp * 0.15))} · 24ч: {_fmt_gold(int(vp * 0.45))}"
  bb = hm.get("best_buy_window") or {}
  bs = hm.get("best_sell_window") or {}
  slope = reg.get("slope_pct_per_day", 0)
  slope_s = f"{'+' if slope > 0 else ''}{slope}%/д"
  lines = [
    f"<b>🔍 {item.get('name')}</b> (#{item.get('item_id')})",
    f"Тренд: <b>{reg.get('regime', 'RANGE')}</b> ({slope_s})",
    f"Сейчас: <b>{_fmt_gold(stats.get('current_min'))}</b> | Медиана: <b>{_fmt_gold(stats.get('median_hist'))}</b>",
    f"Коридор: {_fmt_gold(stats.get('min_p05'))} – {_fmt_gold(stats.get('max_p95'))} · Оборот ≈{int(stats.get('est_daily_vol') or 0)}/д",
    f"Залог: {dep_str}",
  ]
  if bb.get("window") or bs.get("window"):
    lines.append(
      f"Окна: брать <b>{bb.get('window', '—')}</b> ({_fmt_gold(bb.get('median_min'))}) · "
      f"продавать <b>{bs.get('window', '—')}</b> ({_fmt_gold(bs.get('median_min'))})"
    )
  return "\n".join(lines)


def format_hourly_digest(actions: dict[str, Any]) -> str:
  """Compact all-in-one snapshot digest: Status + My Lots + Super Buy + Top Buy."""
  parts = [
    "<b>⏰ Свежий срез аукциона</b>",
    format_status_message(actions),
    "",
    format_lots_message(actions),
    "",
    format_super_buy_message(actions),
  ]
  # Also append top-3 regular /buy if there are any buys
  buys = actions.get("buy") or []
  if buys:
    top_lines = ["", "<b>🛒 Топ-3 /buy:</b>"]
    for i, b in enumerate(buys[:3], 1):
      top_lines.append(
        f"{i}. <b>{b['name']}</b> [{b.get('regime', 'RANGE')}]: "
        f"{_fmt_gold(b['buy_max'])} → {_fmt_gold(b['sell_target'])} "
        f"(<b>+{b['roi_pct']}%</b>, ×{b['suggested_qty']})"
      )
    parts.append("\n".join(top_lines))
  msg = "\n".join(parts)
  return msg[:4000]


def send_hourly_digest_if_enabled(
  repo_dir: Path,
  storage: Any,
  get_actions_fn: Callable[[], dict[str, Any]],
) -> bool:
  """Send hourly snapshot digest to Telegram if token+chat_id are configured and digest is enabled."""
  if storage.get_setting("telegram_hourly_digest", "1") != "1":
    return False
  cfg = load_telegram_config(repo_dir)
  if not cfg["token"] or not cfg["chat_id"]:
    return False
  actions = get_actions_fn()
  text = format_hourly_digest(actions)
  return send_telegram_message(cfg["token"], cfg["chat_id"], text, with_keyboard=True)


def handle_bot_command(
  text: str,
  get_actions_fn: Callable[[], dict[str, Any]],
  lookup_item_fn: Callable[[str], dict[str, Any] | None] | None = None,
  set_digest_fn: Callable[[bool], None] | None = None,
) -> str:
  """Route incoming Telegram commands and plain-text item price queries."""
  raw = (text or "").strip()
  if not raw:
    return _help_text()

  parts = raw.split(maxsplit=1)
  cmd = parts[0].lower().split("@")[0]
  arg = parts[1].strip() if len(parts) > 1 else ""

  if cmd == "/digest":
    val = arg.lower()
    if val in ("off", "0", "выкл", "stop", "нет"):
      if set_digest_fn:
        set_digest_fn(False)
      return "🔕 Часовая сводка после среза <b>выключена</b>. Вернуть: <code>/digest on</code>"
    if val in ("on", "1", "вкл", "start", "да"):
      if set_digest_fn:
        set_digest_fn(True)
      return "🔔 Часовая сводка после среза <b>включена</b> (будет приходить каждый час после нового среза)."
    return "Управление часовой сводкой:\n• <code>/digest on</code> — включить\n• <code>/digest off</code> — выключить"

  if cmd in ("/superbuy", "супер", "жир"):
    return format_super_buy_message(get_actions_fn())
  if cmd in ("/buy", "купить"):
    return format_buy_message(get_actions_fn())
  if cmd in ("/lots", "лоты"):
    return format_lots_message(get_actions_fn())
  if cmd in ("/status", "статус"):
    return format_status_message(get_actions_fn())
  if cmd in ("/start", "/help", "помощь"):
    return _help_text()
  if cmd in ("/p", "/price", "/find"):
    if not arg:
      return "Напиши название предмета после /p, например:\n<code>/p Масло Тьмы</code>"
    if lookup_item_fn:
      found = lookup_item_fn(arg)
      if found:
        return format_item_lookup_message(found)
    return f"Предмет «{arg}» не найден в базе."

  # Plain text without slash -> quick item price lookup!
  if not raw.startswith("/") and lookup_item_fn:
    found = lookup_item_fn(raw)
    if found:
      return format_item_lookup_message(found)
    return f"Предмет «{raw}» не найден. Используй кнопки ниже или /help."

  return _help_text()


def _help_text() -> str:
  return (
    "<b>🤖 WoW AH Flipper Bot</b>\n"
    "Все команды работают по запросу (без спама):\n\n"
    "• /superbuy — <b>🔥 жирные сделки</b> (ROI ≥35%, оборот ≥400/д, профит ≥2g, не дублирует твои лоты)\n"
    "• /buy — 🛒 все безопасные сделки сейчас\n"
    "• /lots — 📦 твои лоты и точные советы\n"
    "• /status — 📊 наличка, аукцион и общий капитал\n"
    "• /p Название <i>(или просто напиши название предмета в чат)</i> — 🔍 цена, тренд, залог и окна продажи\n"
    "• /digest on | off — ⏰ вкл/выкл авто-сводку каждый час после нового среза"
  )


class TelegramBotWorker:
  """Background long-polling thread for interactive Telegram commands & inline buttons."""

  def __init__(
    self,
    repo_dir: Path,
    get_actions_fn: Callable[[], dict[str, Any]],
    lookup_item_fn: Callable[[str], dict[str, Any] | None] | None = None,
    set_digest_fn: Callable[[bool], None] | None = None,
    log_fn: Callable[[str], None] | None = None,
  ) -> None:
    self.repo_dir = repo_dir
    self.get_actions_fn = get_actions_fn
    self.lookup_item_fn = lookup_item_fn
    self.set_digest_fn = set_digest_fn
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

  def _register_menu(self, token: str) -> None:
    try:
      _tg_request(token, "setMyCommands", {"commands": BOT_COMMANDS}, timeout=10)
    except Exception:
      pass

  def _run(self) -> None:
    offset = 0
    cfg0 = load_telegram_config(self.repo_dir)
    if cfg0["token"]:
      self._register_menu(cfg0["token"])
    if self.log_fn:
      self.log_fn("[Telegram] Bot listener started")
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
          {"offset": offset, "timeout": 20, "allowed_updates": ["message", "callback_query"]},
          timeout=25,
        )
        for upd in res.get("result") or []:
          offset = max(offset, int(upd.get("update_id") or 0) + 1)
          cb = upd.get("callback_query")
          if cb:
            chat_id = str(((cb.get("message") or {}).get("chat") or {}).get("id") or "")
            text = str(cb.get("data") or "")
            try:
              _tg_request(token, "answerCallbackQuery", {"callback_query_id": cb["id"]}, timeout=5)
            except Exception:
              pass
          else:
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
          if cfg["chat_id"] and chat_id != cfg["chat_id"]:
            continue
          reply = handle_bot_command(
            text,
            self.get_actions_fn,
            lookup_item_fn=self.lookup_item_fn,
            set_digest_fn=self.set_digest_fn,
          )
          send_telegram_message(token, chat_id, reply, with_keyboard=True)
      except Exception:
        time.sleep(5)
