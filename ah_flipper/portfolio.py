"""Zero-dependency WoW SavedVariables Lua parser, addon installer, and portfolio engine."""

from __future__ import annotations

import json
import math
import re
import shutil
import time
from pathlib import Path
from typing import Any

from ah_flipper.storage import MarketStorage

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ADDON_SOURCE_DIR = PROJECT_ROOT / "wow_addon" / "AHFlipperSync"
DEFAULT_WOW_DIR = "/Applications/World of Warcraft/_forever_"
DEFAULT_GOAL_COPPER = 2_000_000  # 200g
MAX_TRADE_HISTORY_ROWS = 2000


class _LuaParser:
  """Minimal, safe recursive-descent parser for WoW SavedVariables Lua tables."""

  def __init__(self, text: str) -> None:
    self.text = text
    self.n = len(text)
    self.pos = 0

  def _skip_ws_and_comments(self) -> None:
    while self.pos < self.n:
      ch = self.text[self.pos]
      if ch in " \t\r\n":
        self.pos += 1
      elif ch == "-" and self.pos + 1 < self.n and self.text[self.pos + 1] == "-":
        nl = self.text.find("\n", self.pos + 2)
        self.pos = self.n if nl == -1 else nl + 1
      else:
        break

  def _peek(self) -> str:
    self._skip_ws_and_comments()
    return self.text[self.pos] if self.pos < self.n else ""

  def _parse_ident(self) -> str:
    self._skip_ws_and_comments()
    start = self.pos
    while self.pos < self.n and (self.text[self.pos].isalnum() or self.text[self.pos] == "_"):
      self.pos += 1
    return self.text[start:self.pos]

  def _parse_string(self) -> str:
    quote = self.text[self.pos]
    self.pos += 1
    out: list[str] = []
    while self.pos < self.n:
      ch = self.text[self.pos]
      self.pos += 1
      if ch == "\\":
        if self.pos < self.n:
          esc = self.text[self.pos]
          self.pos += 1
          mapping = {"n": "\n", "r": "\r", "t": "\t", "\\": "\\", '"': '"', "'": "'"}
          out.append(mapping.get(esc, esc))
      elif ch == quote:
        break
      else:
        out.append(ch)
    return "".join(out)

  def _parse_number(self) -> int | float:
    start = self.pos
    if self.text[self.pos] == "-":
      self.pos += 1
    is_float = False
    while self.pos < self.n and (self.text[self.pos].isdigit() or self.text[self.pos] in ".eE+-"):
      ch = self.text[self.pos]
      if ch in ".eE":
        is_float = True
      if ch in "+-" and self.pos > start and self.text[self.pos - 1] not in "eE":
        break
      self.pos += 1
    raw = self.text[start:self.pos]
    return float(raw) if is_float else int(raw)

  def _parse_value(self) -> Any:
    ch = self._peek()
    if ch == "{":
      return self._parse_table()
    if ch in ('"', "'"):
      return self._parse_string()
    if ch == "-" or ch.isdigit():
      return self._parse_number()
    ident = self._parse_ident()
    if ident == "true":
      return True
    if ident == "false":
      return False
    if ident == "nil":
      return None
    return ident

  def _parse_table(self) -> dict[Any, Any] | list[Any]:
    assert self._peek() == "{"
    self.pos += 1  # consume '{'
    entries: list[tuple[Any, Any, bool]] = []  # (key, val, has_explicit_key)
    auto_idx = 1

    while True:
      ch = self._peek()
      if not ch or ch == "}":
        if ch == "}":
          self.pos += 1
        break

      if ch == "[":
        self.pos += 1  # consume '['
        key = self._parse_value()
        if self._peek() == "]":
          self.pos += 1
        if self._peek() == "=":
          self.pos += 1
        val = self._parse_value()
        entries.append((key, val, True))
      else:
        # Could be `ident = value` or positional `value`
        saved = self.pos
        if ch.isalpha() or ch == "_":
          ident = self._parse_ident()
          if self._peek() == "=":
            self.pos += 1
            val = self._parse_value()
            entries.append((ident, val, True))
          else:
            self.pos = saved
            val = self._parse_value()
            entries.append((auto_idx, val, False))
            auto_idx += 1
        else:
          val = self._parse_value()
          entries.append((auto_idx, val, False))
          auto_idx += 1

      nxt = self._peek()
      if nxt in (",", ";"):
        self.pos += 1

    if not entries:
      return {}
    # If all entries are positional (1..N) with no explicit keys, return a Python list
    if all(not explicit for _, _, explicit in entries):
      return [val for _, val, _ in entries]
    return {key: val for key, val, _ in entries}

  def parse_top_level(self) -> dict[str, Any]:
    result: dict[str, Any] = {}
    while self.pos < self.n:
      ch = self._peek()
      if not ch:
        break
      name = self._parse_ident()
      if not name:
        self.pos += 1
        continue
      if self._peek() == "=":
        self.pos += 1
        result[name] = self._parse_value()
    return result


def parse_lua_saved_variables(text: str) -> dict[str, Any]:
  """Parse a WoW SavedVariables .lua file into a Python dictionary."""
  return _LuaParser(text).parse_top_level()


def discover_saved_variables(wow_dir: str) -> Path | None:
  """Find the most recently modified AHFlipperSync.lua inside a WoW directory."""
  base = Path(wow_dir).expanduser()
  if not base.exists():
    return None
  wtf_account = base / "WTF" / "Account"
  if not wtf_account.exists():
    return None
  candidates = list(wtf_account.glob("*/SavedVariables/AHFlipperSync.lua"))
  if not candidates:
    return None
  candidates.sort(key=lambda p: p.stat().st_mtime, reverse=True)
  return candidates[0]


def _detect_wow_interface_version(addons_dir: Path) -> str | None:
  """Read ## Interface: from an existing addon .toc (e.g. ForeverFishing / Auctionator)."""
  preferred = ["ForeverFishing", "Auctionator", "Questie", "Leatrix_Plus"]
  toc_files: list[Path] = []
  for name in preferred:
    p = addons_dir / name / f"{name}.toc"
    if p.exists():
      toc_files.append(p)
  if not toc_files and addons_dir.exists():
    toc_files = list(addons_dir.glob("*/*.toc"))[:10]

  for toc in toc_files:
    try:
      text = toc.read_text(encoding="utf-8", errors="ignore")
      m = re.search(r"^##\s*Interface\s*:\s*([0-9,\s]+)", text, re.MULTILINE)
      if m:
        val = m.group(1).strip()
        if val:
          return val
    except OSError:
      continue
  return None


def install_wow_addon(wow_dir: str) -> dict[str, Any]:
  """Install AHFlipperSync into <wow_dir>/Interface/AddOns/AHFlipperSync."""
  base = Path(wow_dir).expanduser()
  if not base.exists():
    return {"ok": False, "error": f"WoW folder not found: {base}"}

  addons_dir = base / "Interface" / "AddOns"
  if not addons_dir.exists():
    return {"ok": False, "error": f"AddOns folder not found: {addons_dir}"}

  if not ADDON_SOURCE_DIR.exists():
    return {"ok": False, "error": f"Addon source missing: {ADDON_SOURCE_DIR}"}

  target_dir = addons_dir / "AHFlipperSync"
  target_dir.mkdir(parents=True, exist_ok=True)

  detected_iface = _detect_wow_interface_version(addons_dir)
  for src_file in ADDON_SOURCE_DIR.iterdir():
    if not src_file.is_file():
      continue
    dst_file = target_dir / src_file.name
    if src_file.name.endswith(".toc") and detected_iface:
      content = src_file.read_text(encoding="utf-8")
      content = re.sub(
        r"^##\s*Interface\s*:.*$",
        f"## Interface: {detected_iface}",
        content,
        count=1,
        flags=re.MULTILINE,
      )
      dst_file.write_text(content, encoding="utf-8")
    else:
      shutil.copy2(src_file, dst_file)

  return {
    "ok": True,
    "installed_path": str(target_dir),
    "interface_version": detected_iface or "default",
  }


def _as_list(val: Any) -> list[Any]:
  if isinstance(val, list):
    return val
  if isinstance(val, dict):
    return list(val.values())
  return []


def _as_int_qty_map(val: Any) -> dict[int, int]:
  if not isinstance(val, dict):
    return {}
  out: dict[int, int] = {}
  for k, v in val.items():
    try:
      iid = int(k)
      qty = int(v)
      if iid > 0 and qty > 0:
        out[iid] = out.get(iid, 0) + qty
    except (TypeError, ValueError):
      continue
  return out


def build_portfolio_summary(
  storage: MarketStorage,
  addon_db: dict[str, Any] | None,
  region: str,
  ruleset_id: int,
  house_id: int,
  lang: str = "ru",
  goal_copper: int = DEFAULT_GOAL_COPPER,
) -> dict[str, Any]:
  """Aggregate addon SavedVariables with live AH market prices & manual cost basis."""
  characters = (addon_db or {}).get("characters") or {}
  if not isinstance(characters, dict):
    characters = {}

  cash_copper = 0
  ah_listed_copper = 0
  last_sync_ts = 0
  char_names: list[str] = []

  bags_qty: dict[int, int] = {}
  bank_qty: dict[int, int] = {}
  mail_qty: dict[int, int] = {}
  ah_qty: dict[int, int] = {}
  my_ah_min: dict[int, int] = {}
  purchase_cost: dict[int, int] = {}
  purchase_qty: dict[int, int] = {}
  raw_trades_to_ingest: list[dict[str, Any]] = []

  for char_name, cdata in characters.items():
    if not isinstance(cdata, dict):
      continue
    char_str = str(char_name)
    char_names.append(char_str)
    last_sync_ts = max(last_sync_ts, int(cdata.get("updated_at") or 0))
    cash_copper += int(cdata.get("money") or 0)

    mail_obj = cdata.get("mail")
    if isinstance(mail_obj, dict):
      cash_copper += int(mail_obj.get("money") or 0)
      for iid, q in _as_int_qty_map(mail_obj.get("items")).items():
        mail_qty[iid] = mail_qty.get(iid, 0) + q

    for iid, q in _as_int_qty_map(cdata.get("bags")).items():
      bags_qty[iid] = bags_qty.get(iid, 0) + q
    for iid, q in _as_int_qty_map(cdata.get("bank")).items():
      bank_qty[iid] = bank_qty.get(iid, 0) + q

    for auc in _as_list(cdata.get("auctions")):
      if not isinstance(auc, dict):
        continue
      iid = int(auc.get("item_id") or 0)
      q = int(auc.get("qty") or 0)
      up = int(auc.get("unit_price") or 0)
      if iid <= 0 or q <= 0 or up <= 0:
        continue
      if bool(auc.get("sold")):
        aid = auc.get("auction_id")
        ts_val = int(cdata.get("updated_at") or last_sync_ts or int(time.time()))
        tkey = f"auc:{aid}" if aid else f"auc:{ts_val}:{iid}:{q}:{up}"
        raw_trades_to_ingest.append(
          {
            "character": char_str,
            "side": "sell",
            "trade_key": tkey,
            "ts": ts_val,
            "item_id": iid,
            "item_name": "",
            "qty": q,
            "unit_price": up,
            "cost_unit": 0,
          }
        )
        continue
      ah_qty[iid] = ah_qty.get(iid, 0) + q
      ah_listed_copper += int(round(q * up * 0.95))
      if iid not in my_ah_min or up < my_ah_min[iid]:
        my_ah_min[iid] = up

    for buy in _as_list(cdata.get("purchases")):
      if not isinstance(buy, dict):
        continue
      iid = int(buy.get("item_id") or 0)
      q = int(buy.get("qty") or 0)
      up = int(buy.get("unit_price") or 0)
      ts_val = int(buy.get("ts") or last_sync_ts or int(time.time()))
      if iid <= 0 or q <= 0 or up <= 0:
        continue
      purchase_cost[iid] = purchase_cost.get(iid, 0) + q * up
      purchase_qty[iid] = purchase_qty.get(iid, 0) + q
      tkey = str(buy.get("trade_key") or f"buy:{ts_val}:{iid}:{q}:{up}")
      raw_trades_to_ingest.append(
        {
          "character": char_str,
          "side": "buy",
          "trade_key": tkey,
          "ts": ts_val,
          "item_id": iid,
          "item_name": str(buy.get("item_name") or ""),
          "qty": q,
          "unit_price": up,
          "cost_unit": up,
        }
      )

    for sale in _as_list(cdata.get("sales")):
      if not isinstance(sale, dict):
        continue
      iid = int(sale.get("item_id") or 0)
      q = int(sale.get("qty") or 0)
      up = int(sale.get("unit_price") or 0)
      ts_val = int(sale.get("ts") or last_sync_ts or int(time.time()))
      iname = str(sale.get("item_name") or "")
      if iid <= 0 and iname:
        iid = storage.find_item_id_by_name(iname)
      if (iid <= 0 and not iname) or q <= 0 or up <= 0:
        continue
      tkey = str(sale.get("trade_key") or f"sell:{ts_val}:{iid or iname}:{q}:{up}")
      raw_trades_to_ingest.append(
        {
          "character": char_str,
          "side": "sell",
          "trade_key": tkey,
          "ts": ts_val,
          "item_id": iid,
          "item_name": iname,
          "qty": q,
          "unit_price": up,
          "cost_unit": 0,
        }
      )

  # Fallback inferred-sale detector: if active AH lots shrank between two syncs,
  # items did not return to bags/mail/bank, and cash+mail gold increased accordingly.
  explicit_sell_ids = {
    int(t["item_id"]) for t in raw_trades_to_ingest if t["side"] == "sell" and int(t["item_id"]) > 0
  }
  if last_sync_ts > 0:
    prev_raw = storage.get_setting("portfolio_prev_sync", "")
    prev_state: dict[str, Any] | None = None
    if prev_raw:
      try:
        prev_state = json.loads(prev_raw)
      except Exception:
        prev_state = None
    if prev_state and last_sync_ts > int(prev_state.get("ts") or 0):
      gold_delta = cash_copper - int(prev_state.get("gold") or 0)
      prev_lots = prev_state.get("lots") or {}
      prev_held = prev_state.get("held") or {}
      if gold_delta > 0 and isinstance(prev_lots, dict):
        remaining_gold = gold_delta
        primary_char = str(next(iter(characters.keys()), "Unknown")) if isinstance(characters, dict) else "Unknown"
        for iid_str, lot in prev_lots.items():
          iid = int(iid_str)
          if iid in explicit_sell_ids:
            continue
          prev_q = int(lot.get("qty") or 0)
          prev_u = int(lot.get("unit") or 0)
          curr_q = ah_qty.get(iid, 0)
          dropped_q = prev_q - curr_q
          if dropped_q <= 0 or prev_u <= 0:
            continue
          curr_non_ah = bags_qty.get(iid, 0) + bank_qty.get(iid, 0) + mail_qty.get(iid, 0)
          returned_q = max(0, curr_non_ah - int(prev_held.get(iid_str) or 0))
          net_sold_q = dropped_q - returned_q
          if net_sold_q <= 0:
            continue
          expected_net = int(round(net_sold_q * prev_u * 0.95))
          if expected_net > 0 and remaining_gold >= int(expected_net * 0.75):
            remaining_gold -= expected_net
            raw_trades_to_ingest.append(
              {
                "character": primary_char,
                "side": "sell",
                "trade_key": f"inferred:{last_sync_ts}:{iid}:{net_sold_q}:{prev_u}",
                "ts": last_sync_ts,
                "item_id": iid,
                "item_name": "",
                "qty": net_sold_q,
                "unit_price": prev_u,
                "cost_unit": 0,
              }
            )
    curr_state = {
      "ts": last_sync_ts,
      "gold": cash_copper,
      "lots": {
        str(iid): {"qty": int(q), "unit": int(my_ah_min.get(iid, 0))}
        for iid, q in ah_qty.items()
        if q > 0 and my_ah_min.get(iid, 0) > 0
      },
      "held": {
        str(iid): int(bags_qty.get(iid, 0) + bank_qty.get(iid, 0) + mail_qty.get(iid, 0))
        for iid in (set(ah_qty) | set(bags_qty) | set(bank_qty) | set(mail_qty))
      },
    }
    storage.set_setting("portfolio_prev_sync", json.dumps(curr_state, separators=(",", ":")))

  manual_costs = storage.get_all_cost_basis()

  # Attach known cost_unit to sales before ingesting into SQLite ledger
  for tr in raw_trades_to_ingest:
    if tr["side"] == "sell":
      iid = int(tr["item_id"])
      if iid in manual_costs and int(manual_costs[iid]["avg_buy_unit"]) > 0:
        tr["cost_unit"] = int(manual_costs[iid]["avg_buy_unit"])
      elif purchase_qty.get(iid, 0) > 0:
        tr["cost_unit"] = int(round(purchase_cost[iid] / purchase_qty[iid]))

  if raw_trades_to_ingest:
    storage.ingest_portfolio_trades(raw_trades_to_ingest, max_rows=MAX_TRADE_HISTORY_ROWS)

  sell_stats = storage.get_portfolio_sell_stats()
  trade_rows, trade_total_count = storage.list_portfolio_trades(limit=250)

  all_ids = sorted(
    set(bags_qty)
    | set(bank_qty)
    | set(mail_qty)
    | set(ah_qty)
    | {int(r["item_id"]) for r in trade_rows if int(r["item_id"]) > 0}
  )
  meta_map = storage.get_item_meta(all_ids)
  locales = storage.get_item_locales(all_ids, lang=lang)
  market_map = storage.get_latest_orderbook_map(region, ruleset_id, house_id, all_ids)

  positions: list[dict[str, Any]] = []
  inventory_market_copper = 0
  ah_market_copper = 0
  undercut_count = 0

  for iid in all_ids:
    qb = bags_qty.get(iid, 0)
    qbk = bank_qty.get(iid, 0)
    qm = mail_qty.get(iid, 0)
    qa = ah_qty.get(iid, 0)
    total_qty = qb + qbk + qm + qa
    if total_qty <= 0:
      continue

    meta = meta_map.get(iid, {})
    loc = locales.get(iid) or {}
    loc_name = loc.get("name")
    vendor_price = loc.get("vendor_price")
    meta_name = (meta.get("name_ru") if lang == "ru" else meta.get("name_en")) or ""
    name = meta_name or loc_name or f"Item #{iid}"
    sell_price = meta.get("sell_price")
    if sell_price is None:
      sell_price = vendor_price
    is_1c = sell_price == 0

    mkt = market_map.get(iid, {})
    mkt_min = int(mkt.get("min_unit") or 0)
    mkt_med = int(mkt.get("median_unit") or 0)

    # Valuation (net of 5% AH cut)
    unit_val = mkt_min or my_ah_min.get(iid, 0)
    inv_val = int(round((qb + qbk + qm) * unit_val * 0.95))
    ah_val = int(round(qa * unit_val * 0.95))
    inventory_market_copper += inv_val
    ah_market_copper += ah_val

    # Cost basis: manual override takes precedence over addon purchases
    avg_buy_unit = 0
    cost_source = "none"
    if iid in manual_costs and int(manual_costs[iid]["avg_buy_unit"]) > 0:
      avg_buy_unit = int(manual_costs[iid]["avg_buy_unit"])
      cost_source = "manual"
    elif purchase_qty.get(iid, 0) > 0:
      avg_buy_unit = int(round(purchase_cost[iid] / purchase_qty[iid]))
      cost_source = "addon"

    breakeven_unit = int(math.ceil(avg_buy_unit / 0.95)) if avg_buy_unit > 0 else 0

    my_min = my_ah_min.get(iid, 0)
    is_undercut = bool(qa > 0 and mkt_min > 0 and my_min > mkt_min)
    if is_undercut:
      undercut_count += 1
    undercut_diff = (my_min - mkt_min) if is_undercut else 0

    unrealized_profit = 0
    unrealized_roi = 0.0
    if avg_buy_unit > 0 and mkt_min > 0:
      net_sell_unit = mkt_min * 0.95
      unrealized_profit = int(round(total_qty * (net_sell_unit - avg_buy_unit)))
      unrealized_roi = round(((net_sell_unit - avg_buy_unit) / avg_buy_unit) * 100.0, 1)

    category = (
      (meta.get("item_class_ru") if lang == "ru" else meta.get("item_class_en")) or ""
    )

    s_stat = sell_stats.get(iid, {})
    positions.append(
      {
        "item_id": iid,
        "name": name,
        "icon_url": meta.get("icon_url") or "",
        "quality": meta.get("quality") or "COMMON",
        "category": category,
        "vendor_price": sell_price,
        "is_1c_deposit": is_1c,
        "qty_bags": qb,
        "qty_bank": qbk,
        "qty_mail": qm,
        "qty_ah": qa,
        "total_qty": total_qty,
        "avg_buy_unit": avg_buy_unit,
        "cost_source": cost_source,
        "breakeven_unit": breakeven_unit,
        "last_sell_unit": int(s_stat.get("last_sell_unit") or 0),
        "avg_sell_unit": int(s_stat.get("avg_sell_unit") or 0),
        "sell_count": int(s_stat.get("sell_count") or 0),
        "my_ah_min_unit": my_min,
        "market_min_unit": mkt_min,
        "market_med_unit": mkt_med,
        "is_undercut": is_undercut,
        "undercut_diff_copper": undercut_diff,
        "market_value_copper": inv_val + ah_val,
        "unrealized_profit_copper": unrealized_profit,
        "unrealized_roi_pct": unrealized_roi,
      }
    )

  # Sort: undercut items first, then by market value descending
  positions.sort(key=lambda r: (not r["is_undercut"], -r["market_value_copper"], -r["total_qty"]))

  # Build enriched Trade History + 24h / 7d realized stats
  now_ts = int(time.time())
  cut_24h = now_ts - 86400
  cut_7d = now_ts - 7 * 86400
  stats_24h = {"bought_copper": 0, "sold_copper": 0, "realized_profit_copper": 0, "count": 0}
  stats_7d = {"bought_copper": 0, "sold_copper": 0, "realized_profit_copper": 0, "count": 0}
  history_items: list[dict[str, Any]] = []

  for tr in trade_rows:
    iid = int(tr["item_id"])
    side = str(tr["side"])
    q = int(tr["qty"])
    up = int(tr["unit_price"])
    ts_val = int(tr["ts"])
    total_copper = q * up

    # Resolve cost basis for realized P&L on sells
    cost_u = int(tr["cost_unit"] or 0)
    if side == "sell" and cost_u <= 0:
      if iid in manual_costs and int(manual_costs[iid]["avg_buy_unit"]) > 0:
        cost_u = int(manual_costs[iid]["avg_buy_unit"])
      elif purchase_qty.get(iid, 0) > 0:
        cost_u = int(round(purchase_cost[iid] / purchase_qty[iid]))

    realized_profit: int | None = None
    realized_roi: float | None = None
    # Ignore corrupt 1c invoice records when cost basis is real (>= 50c)
    is_corrupt_1c_sale = side == "sell" and up <= 2 and cost_u >= 50
    if side == "sell" and cost_u > 0 and not is_corrupt_1c_sale:
      net_unit = up * 0.95
      realized_profit = int(round(q * (net_unit - cost_u)))
      realized_roi = round(((net_unit - cost_u) / cost_u) * 100.0, 1)

    for bucket, cutoff in ((stats_24h, cut_24h), (stats_7d, cut_7d)):
      if ts_val >= cutoff:
        bucket["count"] += 1
        if side == "buy":
          bucket["bought_copper"] += total_copper
        else:
          bucket["sold_copper"] += int(round(total_copper * 0.95))
          if realized_profit is not None:
            bucket["realized_profit_copper"] += realized_profit

    meta = meta_map.get(iid, {})
    loc = locales.get(iid) or {}
    meta_name = (meta.get("name_ru") if lang == "ru" else meta.get("name_en")) or ""
    tname = meta_name or loc.get("name") or tr.get("item_name") or (f"Item #{iid}" if iid > 0 else "Unknown")

    history_items.append(
      {
        "id": int(tr["id"]),
        "character": str(tr["character"]),
        "side": side,
        "ts": ts_val,
        "item_id": iid,
        "name": tname,
        "icon_url": meta.get("icon_url") or "",
        "quality": meta.get("quality") or "COMMON",
        "qty": q,
        "unit_price": up,
        "total_copper": total_copper,
        "cost_unit": cost_u,
        "realized_profit_copper": realized_profit,
        "realized_roi_pct": realized_roi,
      }
    )

  total_net_worth = cash_copper + inventory_market_copper + ah_market_copper
  progress_pct = round(min(100.0, (total_net_worth / goal_copper) * 100.0), 1) if goal_copper > 0 else 0.0

  return {
    "characters": char_names,
    "last_sync_ts": last_sync_ts,
    "summary": {
      "cash_copper": cash_copper,
      "ah_value_copper": ah_market_copper,
      "ah_listed_copper": ah_listed_copper,
      "inventory_value_copper": inventory_market_copper,
      "total_net_worth_copper": total_net_worth,
      "goal_copper": goal_copper,
      "goal_progress_pct": progress_pct,
      "undercut_count": undercut_count,
      "positions_count": len(positions),
    },
    "positions": positions,
    "history": {
      "total_count": trade_total_count,
      "max_limit": MAX_TRADE_HISTORY_ROWS,
      "stats_24h": stats_24h,
      "stats_7d": stats_7d,
      "items": history_items,
    },
  }
