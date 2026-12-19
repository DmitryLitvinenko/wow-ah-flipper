"""Deterministic quant analytics (no AI required) for WoW Forever AH Flipper."""

from __future__ import annotations

import statistics
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any

from ah_flipper.storage import MarketStorage

WEEKDAY_LABELS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

# Known seasonal/event item presets for 1-click Event Guard muting.
EVENT_PRESETS: dict[str, dict[str, Any]] = {
  "darkmoon_faire": {
    "label": "Darkmoon Faire (Post-Faire Dump)",
    "default_hours": 72,
    "reason": "Post-Darkmoon Faire Monday dump",
    "items": [
      {"item_id": 19933, "name": "Glowing Scorpid Blood"},
      {"item_id": 11404, "name": "Evil Bat Eye"},
      {"item_id": 15994, "name": "Thorium Widget"},
      {"item_id": 12644, "name": "Dense Grinding Stone"},
    ],
  },
  "winter_veil": {
    "label": "Feast of Winter Veil (Holiday Noise)",
    "default_hours": 336,
    "reason": "Winter Veil holiday vendor/event noise",
    "items": [
      {"item_id": 21213, "name": "Preserved Holly"},
      {"item_id": 5042, "name": "Red Ribboned Wrapping Paper"},
      {"item_id": 5048, "name": "Blue Ribboned Wrapping Paper"},
      {"item_id": 17303, "name": "Blue Ribboned Wrapping Paper"},
      {"item_id": 21216, "name": "Purple Ribboned Wrapping Paper"},
    ],
  },
}


def percentile(sorted_vals: list[int], pct: float) -> int:
  """Return linear-interpolated percentile from a non-empty sorted integer list."""
  if not sorted_vals:
    return 0
  if len(sorted_vals) == 1:
    return int(sorted_vals[0])
  idx = (len(sorted_vals) - 1) * max(0.0, min(1.0, pct))
  lo = int(idx)
  hi = min(lo + 1, len(sorted_vals) - 1)
  frac = idx - lo
  return int(round(sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * frac))


def estimate_deposit_copper(vendor_price: int | None, duration_hours: int) -> int:
  """Classic WoW AH deposit formula (1c floor when vendor_price is 0/None)."""
  if not vendor_price or vendor_price <= 0:
    return 1
  if duration_hours <= 2:
    return max(1, int(round(vendor_price * 0.05)))
  if duration_hours <= 8:
    return max(1, int(round(vendor_price * 0.15)))
  return max(1, int(round(vendor_price * 0.45)))


def compute_troll_filtered_stats(series: list[dict[str, Any]]) -> dict[str, Any]:
  """Compute outlier-filtered (p05/Med/p95) stats and real sales ceiling."""
  if not series:
    return {
      "snapshots": 0,
      "current_min": 0,
      "current_qty_at_min": 0,
      "current_p10": 0,
      "current_p25": 0,
      "current_median": 0,
      "current_qty": 0,
      "min_p05": 0,
      "p10_hist": 0,
      "p25_hist": 0,
      "median_hist": 0,
      "p75_hist": 0,
      "max_p95": 0,
      "max_real_sale": 0,
      "range_position_pct": 50.0,
      "zone": "FAIR",
      "swing_pct": 0.0,
      "est_daily_vol": 0,
      "roi_to_med_pct": 0.0,
      "roi_to_p75_pct": 0.0,
      "wall_cost": 0,
      "wall_qty": 0,
      "wall_hours": 0.0,
    }

  latest = series[-1]
  raw_min = int(latest["min_unit"])
  cur_p10 = int(latest["p10_unit"])
  cur_p25 = int(latest.get("p25_unit") or cur_p10)
  cur_med = int(latest["median_unit"])
  cur_qty = int(latest["total_qty"])
  cur_q_min = int(latest.get("qty_at_min") or 0)

  # Use min_unit series trimmed at p05/p95 to reject 1c dumps & 999g troll walls.
  mins = sorted(int(r["min_unit"]) for r in series if int(r["min_unit"]) > 0)
  p10s = sorted(int(r["p10_unit"]) for r in series if int(r["p10_unit"]) > 0)
  base_vals = mins or [raw_min]

  min_p05 = percentile(base_vals, 0.05)
  p10_hist = percentile(base_vals, 0.10)
  p25_hist = percentile(base_vals, 0.25)
  med_hist = int(statistics.median(base_vals))
  p75_hist = percentile(base_vals, 0.75)
  max_p95 = percentile(p10s or base_vals, 0.95)

  # Reject tiny bait/troll lots (e.g., 7 units at 2c when p10 is 2s)
  reset_qty_p10 = int(latest.get("reset_qty_to_p10") or 0)
  reset_cost_p10 = int(latest.get("reset_cost_to_p10") or 0)
  is_tiny_bait = (
    cur_q_min <= max(30, int(cur_qty * 0.02))
    and (
      (cur_p10 > 0 and raw_min < cur_p10 * 0.35)
      or (min_p05 > 0 and raw_min < min_p05 * 0.35)
    )
  )
  if is_tiny_bait:
    cur_min = int(round(reset_cost_p10 / reset_qty_p10)) if reset_qty_p10 > 0 else cur_p10
  else:
    cur_min = raw_min

  # Estimate daily turnover and real sales ceiling from negative qty deltas.
  drops: list[tuple[int, int]] = []
  for i in range(1, len(series)):
    dq = int(series[i - 1]["total_qty"]) - int(series[i]["total_qty"])
    if dq > 0:
      sell_px = max(int(series[i - 1]["min_unit"]), int(series[i]["min_unit"]))
      drops.append((dq, sell_px))

  if len(series) >= 2:
    try:
      t0 = datetime.fromisoformat(str(series[0]["fetched_at"]).replace("Z", "+00:00"))
      t1 = datetime.fromisoformat(str(series[-1]["fetched_at"]).replace("Z", "+00:00"))
      days = max(1.0 / 24.0, (t1 - t0).total_seconds() / 86400.0)
    except ValueError:
      days = max(1.0 / 24.0, len(series) / 24.0)
    est_daily_vol = int(round(sum(dq for dq, _ in drops) / days))
  else:
    est_daily_vol = 0

  vol_threshold = max(5, int(est_daily_vol * 0.02))
  meaningful_sales = [px for dq, px in drops if dq >= vol_threshold]
  max_real_sale = percentile(sorted(meaningful_sales), 0.95) if meaningful_sales else max_p95

  swing_pct = ((max_p95 * 0.95 - min_p05) / min_p05 * 100.0) if min_p05 > 0 else 0.0
  roi_to_med = ((med_hist * 0.95 - cur_min) / cur_min * 100.0) if cur_min > 0 else 0.0
  roi_to_p75 = ((p75_hist * 0.95 - cur_min) / cur_min * 100.0) if cur_min > 0 else 0.0

  span = max(1, max_p95 - min_p05)
  range_pos = max(0.0, min(100.0, (cur_min - min_p05) / span * 100.0))
  if range_pos <= 25.0 and cur_min < med_hist and roi_to_med > 0:
    zone = "ACCUMULATE"
  elif range_pos >= 75.0 or (med_hist > 0 and cur_min >= med_hist * 1.4):
    zone = "SELL_ZONE"
  else:
    zone = "FAIR"

  wall_qty = int(latest.get("reset_qty_to_p10") or 0) or cur_q_min
  wall_cost = int(latest.get("reset_cost_to_p10") or 0) or (cur_q_min * cur_min)
  hourly_vol = est_daily_vol / 24.0 if est_daily_vol > 0 else 0.0
  wall_hours = round(wall_qty / hourly_vol, 1) if hourly_vol > 0 else 0.0

  return {
    "snapshots": len(series),
    "current_min": cur_min,
    "current_qty_at_min": cur_q_min,
    "current_p10": cur_p10,
    "current_p25": cur_p25,
    "current_median": cur_med,
    "current_qty": cur_qty,
    "min_p05": min_p05,
    "p10_hist": p10_hist,
    "p25_hist": p25_hist,
    "median_hist": med_hist,
    "p75_hist": p75_hist,
    "max_p95": max_p95,
    "max_real_sale": max_real_sale,
    "range_position_pct": round(range_pos, 1),
    "zone": zone,
    "swing_pct": round(swing_pct, 1),
    "est_daily_vol": est_daily_vol,
    "roi_to_med_pct": round(roi_to_med, 1),
    "roi_to_p75_pct": round(roi_to_p75, 1),
    "wall_cost": wall_cost,
    "wall_qty": wall_qty,
    "wall_hours": wall_hours,
  }


def compute_heatmap(
  series: list[dict[str, Any]],
  utc_offset_hours: int = 2,
) -> dict[str, Any]:
  """Build local-time hourly & weekday heatmaps + detect optimal buy/sell windows."""
  by_hour_px: dict[int, list[int]] = defaultdict(list)
  by_hour_vol: dict[int, list[int]] = defaultdict(list)
  grid_px: dict[tuple[int, int], list[int]] = defaultdict(list)

  for i, row in enumerate(series):
    try:
      dt = datetime.fromisoformat(str(row["fetched_at"]).replace("Z", "+00:00")) + timedelta(
        hours=utc_offset_hours
      )
    except ValueError:
      continue
    h = dt.hour
    wd = dt.weekday()
    px = int(row["min_unit"])
    if px > 0:
      by_hour_px[h].append(px)
      grid_px[(wd, h)].append(px)
    if i > 0:
      dq = max(0, int(series[i - 1]["total_qty"]) - int(row["total_qty"]))
      by_hour_vol[h].append(dq)

  hourly: list[dict[str, Any]] = []
  for h in range(24):
    pxs = by_hour_px.get(h, [])
    vols = by_hour_vol.get(h, [])
    hourly.append(
      {
        "hour": h,
        "label": f"{h:02d}:00",
        "median_min": int(statistics.median(pxs)) if pxs else 0,
        "avg_cleared": int(round(sum(vols) / len(vols))) if vols else 0,
        "samples": len(pxs),
      }
    )

  # 7 days x 6 four-hour blocks for compact UI heatmap.
  blocks = [
    ("00-03", range(0, 4)),
    ("04-07", range(4, 8)),
    ("08-11", range(8, 12)),
    ("12-15", range(12, 16)),
    ("16-19", range(16, 20)),
    ("20-23", range(20, 24)),
  ]
  matrix: list[dict[str, Any]] = []
  for wd in range(7):
    row_cells = []
    for b_label, hrs in blocks:
      vals = [p for h in hrs for p in grid_px.get((wd, h), [])]
      row_cells.append(
        {
          "block": b_label,
          "median_min": int(statistics.median(vals)) if vals else 0,
          "samples": len(vals),
        }
      )
    matrix.append({"weekday": WEEKDAY_LABELS[wd], "cells": row_cells})

  # Auto-detect best 4-hour buy and sell windows.
  window_scores: list[tuple[int, str, int, int]] = []
  for b_label, hrs in blocks:
    vals = [p for h in hrs for p in by_hour_px.get(h, [])]
    vols = [v for h in hrs for v in by_hour_vol.get(h, [])]
    if vals:
      med = int(statistics.median(vals))
      avg_v = int(round(sum(vols) / len(vols))) if vols else 0
      window_scores.append((med, b_label, len(vals), avg_v))

  best_buy = None
  best_sell = None
  if window_scores:
    lo = min(window_scores, key=lambda x: x[0])
    hi = max(window_scores, key=lambda x: x[0])
    best_buy = {"window": lo[1], "median_min": lo[0], "avg_cleared": lo[3]}
    best_sell = {"window": hi[1], "median_min": hi[0], "avg_cleared": hi[3]}

  return {
    "utc_offset_hours": utc_offset_hours,
    "hourly": hourly,
    "matrix": matrix,
    "best_buy_window": best_buy,
    "best_sell_window": best_sell,
  }


def compute_auto_ladder(
  qty: int,
  buy_price: int,
  stats: dict[str, Any],
  vendor_price: int | None = None,
  fee_rate: float = 0.05,
) -> dict[str, Any]:
  """Deterministic 3-tier ladder pricing & deposit duration recommendation."""
  qty = max(1, int(qty))
  buy_price = max(1, int(buy_price))
  is_free_deposit = not vendor_price or vendor_price <= 0

  # Base tiers anchored to troll-filtered history and live market.
  breakeven = int(round(buy_price / (1.0 - fee_rate))) + 1
  t1_px = max(breakeven, int(stats.get("median_hist") or buy_price), int(stats.get("current_min") or 0))
  t2_px = max(int(round(t1_px * 1.12)), int(stats.get("p75_hist") or t1_px))
  t3_px = max(int(round(t2_px * 1.12)), min(int(stats.get("max_real_sale") or t2_px), int(stats.get("max_p95") or t2_px)))

  q1 = max(1, int(round(qty * 0.40)))
  q2 = max(0, int(round(qty * 0.35)))
  q3 = max(0, qty - q1 - q2)

  dep_8h = estimate_deposit_copper(vendor_price, 8)
  dep_24h = estimate_deposit_copper(vendor_price, 24)
  # Recommend 24h when deposit is 1c or < 3% of expected unit profit.
  expected_unit_profit = max(1, int(t1_px * (1.0 - fee_rate)) - buy_price)
  rec_duration = 24 if (is_free_deposit or dep_24h <= expected_unit_profit * 0.15) else 8

  tiers = []
  total_net_rev = 0
  for label, t_qty, t_px in [
    ("Tier 1 (Fast Cash)", q1, t1_px),
    ("Tier 2 (Median/P75)", q2, t2_px),
    ("Tier 3 (Peak Catch)", q3, t3_px),
  ]:
    if t_qty <= 0:
      continue
    net_unit = int(round(t_px * (1.0 - fee_rate)))
    net_rev = net_unit * t_qty
    cost = buy_price * t_qty
    profit = net_rev - cost
    roi = (profit / cost * 100.0) if cost > 0 else 0.0
    total_net_rev += net_rev
    tiers.append(
      {
        "label": label,
        "qty": t_qty,
        "unit_price": t_px,
        "net_revenue": net_rev,
        "net_profit": profit,
        "roi_pct": round(roi, 1),
      }
    )

  total_cost = buy_price * qty
  total_profit = total_net_rev - total_cost
  total_roi = (total_profit / total_cost * 100.0) if total_cost > 0 else 0.0

  return {
    "qty": qty,
    "buy_price": buy_price,
    "total_cost": total_cost,
    "total_net_revenue": total_net_rev,
    "total_net_profit": total_profit,
    "total_roi_pct": round(total_roi, 1),
    "is_1c_deposit": is_free_deposit,
    "deposit_8h_total": dep_8h * qty,
    "deposit_24h_total": dep_24h * qty,
    "recommended_duration_hours": rec_duration,
    "tiers": tiers,
  }


def scan_1c_deposit_swings(
  storage: MarketStorage,
  region: str,
  ruleset_id: int,
  house_id: int,
  lang: str = "ru",
  blacklisted_ids: set[int] | None = None,
  min_daily_vol: int = 100,
  min_roi: float = -100.0,
  since_iso: str | None = None,
  limit: int = 150,
) -> list[dict[str, Any]]:
  """Scan zero/1c-deposit items with troll-filtered p05/Med/p95 bands."""
  muted = blacklisted_ids or set()
  meta = storage.get_latest_snapshot_meta(region, ruleset_id, house_id)
  latest_id = int(meta["latest_id"])
  if latest_id <= 0:
    return []

  with storage._connect() as conn:
    # Match items known to have 0/NULL vendor_price in any cached locale,
    # preferring the requested lang name with fallback to ru/en.
    candidates = conn.execute(
      """
      SELECT o.item_id,
             COALESCE(l_req.name, l_any.name) AS name,
             COALESCE(l_req.vendor_price, l_any.vendor_price) AS vendor_price,
             o.min_unit, o.qty_at_min, o.p10_unit, o.p25_unit, o.median_unit, o.total_qty
      FROM orderbook o
      JOIN (
        SELECT item_id, MIN(name) AS name, MIN(COALESCE(vendor_price, 0)) AS vendor_price
        FROM item_locales
        GROUP BY item_id
        HAVING MIN(COALESCE(vendor_price, 0)) = 0
      ) l_any ON l_any.item_id = o.item_id
      LEFT JOIN item_locales l_req ON l_req.item_id = o.item_id AND l_req.lang = ?
      WHERE o.snapshot_id = ?
        AND o.total_qty >= 40
        AND (o.min_unit >= 30 OR o.p10_unit >= 30)
      """,
      (lang, latest_id),
    ).fetchall()

  results: list[dict[str, Any]] = []
  for row in candidates:
    iid = int(row["item_id"])
    if iid in muted:
      continue
    series = storage.get_item_series(
      iid, region, ruleset_id, house_id, limit=336, since_iso=since_iso
    )
    if len(series) < 12:
      continue
    stats = compute_troll_filtered_stats(series)
    if stats["est_daily_vol"] < min_daily_vol:
      continue
    if stats["roi_to_med_pct"] < min_roi:
      continue
    buy_ceiling = max(stats["min_p05"], int(round(stats["median_hist"] * 0.78)))
    score = max(0.0, stats["roi_to_med_pct"]) * (min(stats["est_daily_vol"], 5000) ** 0.35)
    results.append(
      {
        "item_id": iid,
        "name": str(row["name"]),
        "vendor_price": row["vendor_price"],
        "is_1c_deposit": True,
        "buy_ceiling": buy_ceiling,
        "score": round(score, 1),
        **stats,
      }
    )

  results.sort(key=lambda x: (x["range_position_pct"] > 30.0, -x["score"], -x["est_daily_vol"]))
  return results[:limit]
