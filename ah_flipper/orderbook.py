"""Order-book aggregation, Quant MAD/EWMA flip engine, and Sell-Peak detector."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from statistics import median
from typing import Any

STANDARD_AH_FEE = 0.05
BLACKWATER_AH_FEE = 0.15
BLACKWATER_HOUSE_IDS = {116, 117, 118, 121, 125}

QUANT_MIN_SNAPSHOTS = 12


def infer_house_fee(house_id: int) -> float:
  """Return 15% fee for neutral Blackwater houses, otherwise standard 5%."""
  return BLACKWATER_AH_FEE if house_id in BLACKWATER_HOUSE_IDS else STANDARD_AH_FEE


@dataclass(frozen=True)
class OrderBookSummary:
  item_id: int
  is_commodity: bool
  min_unit: int
  qty_at_min: int
  p10_unit: int
  p25_unit: int
  median_unit: int
  reset_cost_to_p10: int
  reset_qty_to_p10: int
  reset_cost_to_median: int
  reset_qty_to_median: int
  total_qty: int
  listings: int


@dataclass(frozen=True)
class FlipOpportunity:
  item_id: int
  is_commodity: bool
  flip_type: str
  trend: str
  buy_unit: int
  qty_at_min: int
  median_unit: int
  target_sell_unit: int
  wall_cost: int
  wall_qty: int
  net_profit_unit: int
  roi_pct: float
  est_daily_vol: float
  total_qty: int
  listings: int
  recommended_qty: int
  total_cost: int
  est_daily_profit: int
  confidence: str
  mad_z: float = 0.0
  crossings: int = 0
  wall_hours: float = 0.0
  recent_prices: tuple[int, ...] = ()
  localized_name: str = ""
  vendor_price: int | None = None

  @property
  def display_name(self) -> str:
    return self.localized_name or f"Item #{self.item_id}"


@dataclass(frozen=True)
class SellPeakOpportunity:
  item_id: int
  current_min: int
  hist_median: int
  premium_pct: float
  total_qty: int
  listings: int
  recent_prices: tuple[int, ...] = ()
  localized_name: str = ""

  @property
  def display_name(self) -> str:
    return self.localized_name or f"Item #{self.item_id}"


def compute_ewma(values: list[int], alpha: float = 0.25) -> float:
  """Compute exponentially weighted moving average favoring recent snapshots."""
  if not values:
    return 0.0
  acc = float(values[0])
  for v in values[1:]:
    acc = alpha * float(v) + (1.0 - alpha) * acc
  return acc


def compute_mad_zscore(values: list[int], current: int) -> tuple[float, float, float]:
  """Return (modified_z_score, median_val, mad) robust to extreme outliers."""
  if not values:
    return 0.0, 0.0, 0.0
  med = float(median(values))
  deviations = [abs(float(v) - med) for v in values]
  mad = float(median(deviations))
  if mad <= 0.0:
    return 0.0, med, 0.0
  z = 0.6745 * (float(current) - med) / mad
  return z, med, mad


def count_median_crossings(values: list[int], med: float) -> int:
  """Count how many times a price series crosses its median (oscillation strength)."""
  crossings = 0
  for i in range(1, len(values)):
    prev_v = float(values[i - 1])
    curr_v = float(values[i])
    if (prev_v < med <= curr_v) or (prev_v > med >= curr_v):
      crossings += 1
  return crossings


def _weighted_percentile(sorted_levels: list[tuple[int, int]], total_qty: int, pct: float) -> int:
  """Return quantity-weighted percentile price from sorted (price, qty) levels."""
  threshold = max(1, int(total_qty * pct))
  acc = 0
  for price, qty in sorted_levels:
    acc += qty
    if acc >= threshold:
      return price
  return sorted_levels[-1][0]


def aggregate_orderbook(
  auctions: list[dict[str, Any]],
  is_commodity: bool = True,
) -> list[OrderBookSummary]:
  """Collapse raw Blizzard auction rows into per-item order-book depth metrics."""
  by_item: dict[int, dict[int, int]] = defaultdict(lambda: defaultdict(int))
  listings_by_item: dict[int, int] = defaultdict(int)

  for row in auctions:
    item = row.get("item") or {}
    item_id = int(item.get("id") or 0)
    if item_id <= 0:
      continue

    qty = int(row.get("quantity") or 1)
    if qty <= 0:
      continue

    unit_price = int(row.get("unit_price") or 0)
    if unit_price <= 0:
      buyout = int(row.get("buyout") or 0)
      if buyout <= 0:
        continue
      unit_price = buyout // qty

    by_item[item_id][unit_price] += qty
    listings_by_item[item_id] += 1

  summaries: list[OrderBookSummary] = []
  for item_id, price_map in by_item.items():
    sorted_levels = sorted(price_map.items(), key=lambda kv: kv[0])
    total_qty = sum(qty for _, qty in sorted_levels)
    min_unit, qty_at_min = sorted_levels[0]
    p10_unit = _weighted_percentile(sorted_levels, total_qty, 0.10)
    p25_unit = _weighted_percentile(sorted_levels, total_qty, 0.25)
    med_unit = _weighted_percentile(sorted_levels, total_qty, 0.50)

    reset_cost_p10 = 0
    reset_qty_p10 = 0
    reset_cost_med = 0
    reset_qty_med = 0
    for price, qty in sorted_levels:
      if price < p10_unit:
        reset_cost_p10 += price * qty
        reset_qty_p10 += qty
      if price < med_unit:
        reset_cost_med += price * qty
        reset_qty_med += qty

    summaries.append(
      OrderBookSummary(
        item_id=item_id,
        is_commodity=is_commodity,
        min_unit=min_unit,
        qty_at_min=qty_at_min,
        p10_unit=p10_unit,
        p25_unit=p25_unit,
        median_unit=med_unit,
        reset_cost_to_p10=reset_cost_p10,
        reset_qty_to_p10=reset_qty_p10,
        reset_cost_to_median=reset_cost_med,
        reset_qty_to_median=reset_qty_med,
        total_qty=total_qty,
        listings=listings_by_item[item_id],
      )
    )

  return summaries


def _realistic_live_ceiling(p10_unit: int, p25_unit: int, med_unit: int) -> int:
  """Compute a realistic near-term selling ceiling immune to upper-half troll walls."""
  if p25_unit > 0:
    return min(p25_unit, int(p10_unit * 1.60))
  return min(med_unit, int(p10_unit * 1.35))


def _classify_trend(hist_rows: list[dict[str, Any]]) -> str:
  """Classify recent price/supply momentum to block active falling knives."""
  if len(hist_rows) < 2:
    return "NEW"

  recent = hist_rows[-3:]
  mins = [int(h.get("min_unit") or 0) for h in recent]
  qtys = [int(h.get("total_qty") or 0) for h in recent]

  if len(mins) == 3 and mins[0] > mins[1] > mins[2] and qtys[2] >= qtys[0]:
    return "FALLING_KNIFE"

  if len(mins) >= 2:
    if mins[-1] >= mins[-2] and qtys[-1] < qtys[-2]:
      return "ABSORBING"
    if mins[-1] < mins[-2] * 0.85 and qtys[-1] > qtys[-2] * 1.15:
      return "FALLING_KNIFE"
    if mins[-1] < mins[-2]:
      return "DIPPING"

  return "STABLE"


def _estimate_daily_volume(hist_rows: list[dict[str, Any]], fallback_qty: int) -> float:
  """Estimate daily units drained across all hourly transitions (not just drop hours)."""
  if len(hist_rows) < 2:
    return float(fallback_qty) * 0.5
  total_drops = 0
  transitions = len(hist_rows) - 1
  for i in range(1, len(hist_rows)):
    prev_q = int(hist_rows[i - 1]["total_qty"])
    curr_q = int(hist_rows[i]["total_qty"])
    if prev_q > curr_q:
      total_drops += prev_q - curr_q
  if total_drops <= 0:
    return max(5.0, float(fallback_qty) * 0.15)
  return max(10.0, (total_drops / transitions) * 24.0)


def analyze_orderbook(
  latest_rows: list[dict[str, Any]],
  history_by_item: dict[tuple[int, int], list[dict[str, Any]]],
  budget_copper: int,
  fee_rate: float = STANDARD_AH_FEE,
  min_roi_pct: float = 12.0,
  max_roi_pct: float = 250.0,
  min_unit_profit_copper: int = 200,
  min_listings: int = 10,
  min_total_qty: int = 30,
  commodities_only: bool = True,
  min_crossings: int = 3,
  max_mad_z: float = -1.0,
  max_wall_share: float = 0.25,
  max_bottom_wall_hours: float = 2.5,
  max_p10_wall_hours: float = 6.0,
  limit: int = 25,
) -> list[FlipOpportunity]:
  """Detect mean-reverting dips via MAD Z-score + EWMA + oscillator check.

  Automatically uses the high-win-rate Quant MAD/EWMA/Oscillator model once >= 12
  hourly snapshots exist for an item, with a warmup fallback for younger databases.
  """
  opportunities: list[FlipOpportunity] = []

  for row in latest_rows:
    item_id = int(row["item_id"])
    is_commodity = bool(row.get("is_commodity"))
    if commodities_only and not is_commodity:
      continue

    min_unit = int(row["min_unit"])
    qty_at_min = int(row["qty_at_min"])
    p10_unit = int(row["p10_unit"])
    p25_unit = int(row.get("p25_unit") or 0)
    med_unit = int(row["median_unit"])
    total_qty = int(row["total_qty"])
    listings = int(row["listings"])
    reset_cost_p10 = int(row.get("reset_cost_to_p10") or 0)
    reset_qty_p10 = int(row.get("reset_qty_to_p10") or 0)
    reset_cost_med = int(row["reset_cost_to_median"])
    reset_qty_med = int(row["reset_qty_to_median"])

    if min_unit <= 0 or p10_unit <= 0 or listings < min_listings or total_qty < min_total_qty:
      continue

    if qty_at_min <= 2 and p10_unit > min_unit * 1.15:
      buy_unit = p10_unit
    else:
      buy_unit = min_unit

    hist_rows = history_by_item.get((item_id, 1 if is_commodity else 0)) or []
    hist_count = len(hist_rows)

    trend = _classify_trend(hist_rows)
    if trend == "FALLING_KNIFE":
      continue

    from ah_flipper.analytics import classify_regime
    regime_info = classify_regime(hist_rows)
    if regime_info["block_buy"]:
      continue

    est_daily_vol = _estimate_daily_volume(hist_rows, total_qty)
    recent_prices = tuple(int(h.get("min_unit") or 0) for h in hist_rows[-12:] if int(h.get("min_unit") or 0) > 0)
    if not recent_prices:
      recent_prices = (min_unit,)

    live_ceiling = _realistic_live_ceiling(p10_unit, p25_unit, med_unit)

    # Best wall-cost metric (prefer exact p10 wall when available)
    if reset_qty_p10 > 0 and reset_cost_p10 > 0:
      wall_cost = reset_cost_p10
      wall_qty = reset_qty_p10
      reset_target = p10_unit
    elif med_unit <= int(p10_unit * 1.35) and reset_qty_med > 0 and reset_cost_med > 0:
      wall_cost = reset_cost_med
      wall_qty = reset_qty_med
      reset_target = med_unit
    else:
      wall_cost = reset_cost_med
      wall_qty = reset_qty_med
      reset_target = live_ceiling

    mad_z = 0.0
    crossings = 0

    if hist_count >= QUANT_MIN_SNAPSHOTS:
      # Quant Mode: MAD Modified Z-score + EWMA realistic target + Oscillator check
      if listings < 20 or total_qty < 40:
        continue
      past_mins = [int(h["min_unit"]) for h in hist_rows[:-1] if int(h.get("min_unit") or 0) > 0]
      if len(past_mins) < QUANT_MIN_SNAPSHOTS - 1:
        continue

      mad_z, med_min, _ = compute_mad_zscore(past_mins, buy_unit)
      crossings = count_median_crossings(past_mins, med_min)

      # Anti-pump guard on p10 floor
      past_p10s = [int(h["p10_unit"]) for h in hist_rows[:-1] if int(h.get("p10_unit") or 0) > 0]
      if past_p10s and p10_unit > min(past_p10s) * 2.2:
        continue

      if mad_z > max_mad_z or crossings < min_crossings:
        continue

      # Wall absorption check: reject flooded cheap tiers (> 25% of supply)
      # AND large walls that take too long to clear at current hourly turnover.
      effective_wall_q = reset_qty_p10 if reset_qty_p10 > 0 else qty_at_min
      if effective_wall_q > total_qty * max_wall_share:
        continue
      hourly_vol = max(1.0, est_daily_vol / 24.0)
      if qty_at_min >= 50 and (qty_at_min / hourly_vol) > max_bottom_wall_hours:
        continue
      if effective_wall_q >= 100 and (effective_wall_q / hourly_vol) > max_p10_wall_hours:
        continue

      ewma_target = int(min(compute_ewma(past_mins, alpha=0.25), med_min))
      net_ewma = int(ewma_target * (1.0 - fee_rate)) - buy_unit
      avg_reset_buy = (wall_cost // wall_qty) if wall_qty > 0 else 0
      capped_reset_target = min(reset_target, ewma_target)
      net_reset_unit = int(capped_reset_target * (1.0 - fee_rate)) - avg_reset_buy if avg_reset_buy > 0 else 0

      if (
        wall_qty >= 5
        and 0 < wall_cost <= int(budget_copper * 0.25)
        and net_reset_unit >= min_unit_profit_copper
      ):
        flip_type = "THIN_WALL_RESET"
        target_sell = capped_reset_target
        effective_buy = avg_reset_buy
        net_profit_unit = net_reset_unit
        recommended_qty = wall_qty
        total_cost = wall_cost
        roi_pct = ((wall_qty * int(target_sell * (1.0 - fee_rate)) - wall_cost) / wall_cost) * 100.0
      elif net_ewma >= min_unit_profit_copper:
        flip_type = "QUANT_DIP"
        target_sell = ewma_target
        effective_buy = buy_unit
        net_profit_unit = net_ewma
        max_item_budget = max(buy_unit, int(budget_copper * 0.20))
        recommended_qty = max(1, min(total_qty, max_item_budget // buy_unit, max(1, int(est_daily_vol * 0.5))))
        total_cost = recommended_qty * buy_unit
        roi_pct = (net_profit_unit / effective_buy) * 100.0
      else:
        continue
    else:
      # Warmup fallback (< 12 snapshots collected so far)
      hist_p10s = [int(h["p10_unit"]) for h in hist_rows if int(h.get("p10_unit") or 0) > 0]
      hist_fair = int(median(hist_p10s)) if len(hist_p10s) >= 2 else live_ceiling
      if hist_count >= 3 and hist_p10s and p10_unit > min(hist_p10s) * 2.2:
        continue
      if hist_fair > p10_unit * 2.0:
        hist_fair = live_ceiling
      capped_live_ceiling = min(live_ceiling, hist_fair) if hist_count >= 3 else live_ceiling

      capped_reset_target = min(reset_target, capped_live_ceiling)
      avg_reset_buy = (wall_cost // wall_qty) if wall_qty > 0 else 0
      net_reset_unit = int(capped_reset_target * (1.0 - fee_rate)) - avg_reset_buy if avg_reset_buy > 0 else 0
      net_at_hist = int(hist_fair * (1.0 - fee_rate)) - buy_unit
      net_at_live = int(capped_live_ceiling * (1.0 - fee_rate)) - buy_unit

      if (
        wall_qty >= 5
        and 0 < wall_cost <= int(budget_copper * 0.25)
        and net_reset_unit >= min_unit_profit_copper
      ):
        flip_type = "THIN_WALL_RESET"
        target_sell = capped_reset_target
        effective_buy = avg_reset_buy
        net_profit_unit = net_reset_unit
        recommended_qty = wall_qty
        total_cost = wall_cost
        roi_pct = ((wall_qty * int(target_sell * (1.0 - fee_rate)) - wall_cost) / wall_cost) * 100.0
      elif hist_count >= 3 and net_at_hist >= min_unit_profit_copper and hist_fair > p10_unit:
        flip_type = "MARKET_DIP"
        target_sell = hist_fair
        effective_buy = buy_unit
        net_profit_unit = net_at_hist
        max_item_budget = max(buy_unit, int(budget_copper * 0.20))
        recommended_qty = max(1, min(total_qty, max_item_budget // buy_unit, max(1, int(est_daily_vol * 0.5))))
        total_cost = recommended_qty * buy_unit
        roi_pct = (net_profit_unit / effective_buy) * 100.0
      elif net_at_live >= min_unit_profit_copper:
        flip_type = "INSTANT_GAP"
        target_sell = capped_live_ceiling
        effective_buy = buy_unit
        net_profit_unit = net_at_live
        max_item_budget = max(buy_unit, int(budget_copper * 0.20))
        recommended_qty = max(1, min(qty_at_min if qty_at_min > 2 else total_qty, max_item_budget // buy_unit))
        total_cost = recommended_qty * buy_unit
        roi_pct = (net_profit_unit / effective_buy) * 100.0
      else:
        continue

    if roi_pct < min_roi_pct or roi_pct > max_roi_pct or total_cost > budget_copper:
      continue

    est_daily_profit = int(net_profit_unit * min(recommended_qty, est_daily_vol))
    if hist_count >= QUANT_MIN_SNAPSHOTS and crossings >= 4 and mad_z <= -1.2 and (reset_qty_p10 <= 150):
      confidence = "HIGH"
    elif hist_count >= QUANT_MIN_SNAPSHOTS or (hist_count >= 3 and listings >= 10):
      confidence = "MEDIUM"
    else:
      confidence = "LOW"

    wall_hours = round((wall_qty if wall_qty > 0 else qty_at_min) / max(1.0, est_daily_vol / 24.0), 1)
    opportunities.append(
      FlipOpportunity(
        item_id=item_id,
        is_commodity=is_commodity,
        flip_type=flip_type,
        trend=trend,
        buy_unit=effective_buy,
        qty_at_min=qty_at_min,
        median_unit=med_unit,
        target_sell_unit=target_sell,
        wall_cost=wall_cost,
        wall_qty=wall_qty,
        net_profit_unit=net_profit_unit,
        roi_pct=roi_pct,
        est_daily_vol=est_daily_vol,
        total_qty=total_qty,
        listings=listings,
        recommended_qty=recommended_qty,
        total_cost=total_cost,
        est_daily_profit=est_daily_profit,
        confidence=confidence,
        mad_z=mad_z,
        crossings=crossings,
        wall_hours=wall_hours,
        recent_prices=recent_prices,
      )
    )

  opportunities.sort(key=lambda op: (op.confidence == "HIGH", op.est_daily_profit, op.roi_pct), reverse=True)
  return opportunities[:limit]


def find_sell_peaks(
  latest_rows: list[dict[str, Any]],
  history_by_item: dict[tuple[int, int], list[dict[str, Any]]],
  min_premium_pct: float = 20.0,
  max_premium_pct: float = 250.0,
  min_listings: int = 20,
  min_total_qty: int = 50,
  min_price_copper: int = 500,
  limit: int = 15,
) -> list[SellPeakOpportunity]:
  """Identify liquid commodities currently trading well above their historical median."""
  peaks: list[SellPeakOpportunity] = []
  for row in latest_rows:
    if not row.get("is_commodity"):
      continue
    item_id = int(row["item_id"])
    cur_min = int(row["min_unit"])
    total_qty = int(row["total_qty"])
    listings = int(row["listings"])
    if cur_min < min_price_copper or listings < min_listings or total_qty < min_total_qty:
      continue

    hist_rows = history_by_item.get((item_id, 1)) or []
    if len(hist_rows) < 6:
      continue

    past_p10s = [int(h["p10_unit"]) for h in hist_rows[:-1] if int(h.get("p10_unit") or 0) > 0]
    if not past_p10s:
      continue
    hist_med = int(median(past_p10s))
    if hist_med <= 0:
      continue

    premium_pct = ((cur_min - hist_med) / hist_med) * 100.0
    if not (min_premium_pct <= premium_pct <= max_premium_pct):
      continue

    recent_prices = tuple(int(h.get("min_unit") or 0) for h in hist_rows[-12:] if int(h.get("min_unit") or 0) > 0)
    peaks.append(
      SellPeakOpportunity(
        item_id=item_id,
        current_min=cur_min,
        hist_median=hist_med,
        premium_pct=premium_pct,
        total_qty=total_qty,
        listings=listings,
        recent_prices=recent_prices,
      )
    )

  peaks.sort(key=lambda p: (p.premium_pct, p.listings), reverse=True)
  return peaks[:limit]


def attach_localization(
  flips: list[FlipOpportunity],
  locale_map: dict[int, dict[str, Any]],
) -> list[FlipOpportunity]:
  """Attach localized names and Wowhead vendor prices to flip opportunities."""
  enriched: list[FlipOpportunity] = []
  for op in flips:
    meta = locale_map.get(op.item_id) or {}
    enriched.append(
      FlipOpportunity(
        **{
          **op.__dict__,
          "localized_name": str(meta.get("name") or ""),
          "vendor_price": meta.get("vendor_price"),
        }
      )
    )
  return enriched


def attach_sell_peak_localization(
  peaks: list[SellPeakOpportunity],
  locale_map: dict[int, dict[str, Any]],
) -> list[SellPeakOpportunity]:
  """Attach localized names to sell-peak opportunities."""
  return [
    SellPeakOpportunity(
      **{
        **p.__dict__,
        "localized_name": str((locale_map.get(p.item_id) or {}).get("name") or ""),
      }
    )
    for p in peaks
  ]


def build_auctionator_import_string(
  list_name: str,
  flips: list[FlipOpportunity],
) -> str:
  """Build an Auctionator shopping list import string (caret-delimited)."""
  seen: set[str] = set()
  terms: list[str] = []

  for op in flips:
    search_name = op.display_name
    if search_name in seen:
      continue
    seen.add(search_name)
    terms.append(f'"{search_name}";;;{op.buy_unit}')

  if not terms:
    return ""
  return f"{list_name}^" + "^".join(terms)
