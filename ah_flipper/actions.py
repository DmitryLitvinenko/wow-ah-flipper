"""Unified Action Center engine: ranked cash-sized buys + concrete per-lot advice."""

from __future__ import annotations

from typing import Any

BLOCKED_REGIMES = {"CRASH", "DOWNTREND"}

CRATE_ORDER_KEYWORDS = (
  "перехваченный ящик",
  "запечатанное задание",
  "бродильный аппарат",
  "теплица",
  "веселый камень",
  "лагерная палатка",
  "зачарованная лютня",
  "знамя фракции",
  "колодец маны",
  "ароматная свеча",
  "intercepted crate",
  "sealed order",
)

TIER_SCORE_MULT = {
  "CONSUMABLE": 1.45,
  "TRADE_GOOD": 1.20,
  "CRATE_ORDER": 0.55,
}


def classify_item_tier(name: str, category: str = "", is_1c_deposit: bool = False) -> str:
  """Classify an item into burnable CONSUMABLE, TRADE_GOOD, or profession/1c CRATE_ORDER."""
  low_name = (name or "").lower()
  low_cat = (category or "").lower()
  if any(kw in low_name for kw in CRATE_ORDER_KEYWORDS):
    return "CRATE_ORDER"
  if "хозяйствен" in low_cat or "trade" in low_cat or "reagent" in low_cat:
    return "TRADE_GOOD"
  if "расход" in low_cat or "consumable" in low_cat:
    return "CONSUMABLE"
  if is_1c_deposit:
    return "CRATE_ORDER"
  return "CONSUMABLE"


def build_buy_actions(
  candidates: list[dict[str, Any]],
  cash_copper: int,
  max_bankroll_share: float = 0.22,
  limit: int = 12,
  held_item_ids: set[int] | None = None,
) -> list[dict[str, Any]]:
  """Deduplicate multi-strategy buy signals, block downtrends, exclude held lots, and prioritize consumables."""
  safe_share = min(0.25, max(0.05, float(max_bankroll_share)))
  per_item_cap = max(10_000, int(cash_copper * safe_share)) if cash_copper > 0 else 50_000
  held = held_item_ids or set()

  best_by_item: dict[int, dict[str, Any]] = {}
  for cand in candidates:
    iid = int(cand.get("item_id") or 0)
    if iid <= 0 or iid in held:
      continue
    regime = str(cand.get("regime") or "RANGE").upper()
    if regime in BLOCKED_REGIMES:
      continue
    buy_unit = int(cand.get("buy_unit") or 0)
    sell_unit = int(cand.get("sell_unit") or 0)
    if buy_unit <= 0 or sell_unit <= buy_unit:
      continue
    tier = classify_item_tier(
      str(cand.get("name") or ""),
      str(cand.get("category") or ""),
      bool(cand.get("is_1c_deposit")),
    )
    weighted_score = float(cand.get("score") or 0.0) * TIER_SCORE_MULT.get(tier, 1.0)
    prev = best_by_item.get(iid)
    if prev is None or weighted_score > float(prev.get("_weighted_score") or 0.0):
      best_by_item[iid] = {
        **cand,
        "regime": regime,
        "item_tier": tier,
        "_weighted_score": weighted_score,
      }

  ranked = sorted(best_by_item.values(), key=lambda r: float(r.get("_weighted_score") or 0.0), reverse=True)
  results: list[dict[str, Any]] = []
  for item in ranked[:limit]:
    buy_unit = int(item["buy_unit"])
    sell_unit = int(item["sell_unit"])
    est_daily_vol = max(1.0, float(item.get("est_daily_vol") or 100.0))
    depth_qty = int(item.get("available_qty") or 0)

    max_by_cash = max(1, per_item_cap // buy_unit)
    max_by_vol = max(1, int(est_daily_vol * 0.5))
    qty = min(max_by_cash, max_by_vol)
    if depth_qty > 0:
      qty = min(qty, max(1, depth_qty))
    # Never exceed 25% of real cash when cash > 0
    if cash_copper > 0 and qty * buy_unit > int(cash_copper * 0.25):
      qty = max(1, int(cash_copper * 0.25) // buy_unit)

    suggested_budget = qty * buy_unit
    net_unit_profit = sell_unit * 0.95 - buy_unit
    est_profit = int(round(qty * net_unit_profit))
    roi_pct = round((net_unit_profit / buy_unit) * 100.0, 1) if buy_unit > 0 else 0.0

    results.append(
      {
        "item_id": int(item["item_id"]),
        "name": str(item.get("name") or f"Item #{item['item_id']}"),
        "icon_url": str(item.get("icon_url") or ""),
        "quality": str(item.get("quality") or "COMMON"),
        "category": str(item.get("category") or ""),
        "vendor_price": item.get("vendor_price"),
        "is_1c_deposit": bool(item.get("is_1c_deposit")),
        "item_tier": str(item.get("item_tier") or "CONSUMABLE"),
        "strategy": str(item.get("strategy") or "scanner"),
        "regime": str(item["regime"]),
        "confidence": str(item.get("confidence") or "MEDIUM"),
        "buy_max": buy_unit,
        "sell_target": sell_unit,
        "sell_window": str(item.get("sell_window") or "19-23"),
        "roi_pct": roi_pct,
        "est_daily_vol": round(est_daily_vol, 1),
        "suggested_qty": qty,
        "suggested_budget": suggested_budget,
        "est_profit_copper": est_profit,
        "comment": str(item.get("comment") or ""),
        "score": round(float(item.get("score") or 0.0), 1),
      }
    )
  return results


def build_my_lots_actions(
  positions: list[dict[str, Any]],
  regimes_by_id: dict[int, str],
  sell_windows_by_id: dict[int, str] | None = None,
  lang: str = "ru",
) -> list[dict[str, Any]]:
  """Generate concrete action guidance (REPRICE / HOLD / CUT_LOSS / OK) for active AH lots."""
  windows = sell_windows_by_id or {}
  actions: list[dict[str, Any]] = []
  priority = {"CUT_LOSS": 0, "REPRICE": 1, "HOLD": 2, "OK": 3}

  for pos in positions:
    qty_ah = int(pos.get("qty_ah") or 0)
    if qty_ah <= 0:
      continue
    iid = int(pos["item_id"])
    my_price = int(pos.get("my_ah_min_unit") or 0)
    mkt_price = int(pos.get("market_min_unit") or 0)
    be_price = int(pos.get("breakeven_unit") or 0)
    is_undercut = bool(pos.get("is_undercut"))
    regime = str(regimes_by_id.get(iid) or "RANGE").upper()
    best_win = windows.get(iid) or "20-23"

    if not is_undercut:
      action = "OK"
      suggested_price = my_price
      reason = "Ты в топе стакана" if lang == "ru" else "You are at the top of the orderbook"
    elif regime in BLOCKED_REGIMES and be_price > 0 and mkt_price < be_price:
      action = "CUT_LOSS"
      suggested_price = max(1, mkt_price - 1) if mkt_price > 1 else mkt_price
      reason = (
        f"Падающий тренд ({regime}) ниже безубытка — лучше разгрузить пачками и вернуть кэш"
        if lang == "ru"
        else f"Falling trend ({regime}) below breakeven — consider unloading in batches"
      )
    elif mkt_price > 1 and (be_price <= 0 or (mkt_price - 1) >= be_price):
      action = "REPRICE"
      suggested_price = mkt_price - 1
      reason = (
        "Перебили, но рынок выше безубытка — подрежь на 1c и забирай кэш"
        if lang == "ru"
        else "Undercut above breakeven — undercut by 1c to take cash"
      )
    else:
      action = "HOLD"
      suggested_price = max(be_price, my_price)
      reason = (
        f"Ниже безубытка, но тренд стабильный ({regime}) — держи до окна {best_win}"
        if lang == "ru"
        else f"Below breakeven in {regime} — hold until peak window {best_win}"
      )

    actions.append(
      {
        "item_id": iid,
        "name": str(pos.get("name") or f"Item #{iid}"),
        "icon_url": str(pos.get("icon_url") or ""),
        "quality": str(pos.get("quality") or "COMMON"),
        "qty_ah": qty_ah,
        "my_price": my_price,
        "market_price": mkt_price,
        "breakeven_unit": be_price,
        "regime": regime,
        "action": action,
        "suggested_price": suggested_price,
        "reason": reason,
      }
    )

  actions.sort(key=lambda a: (priority.get(a["action"], 9), -(a["qty_ah"] * a["market_price"])))
  return actions
