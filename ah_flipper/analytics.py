"""Deterministic quant analytics (no AI required) for WoW Forever AH Flipper."""

from __future__ import annotations

import statistics
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from statistics import median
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
    reg = classify_regime(series)
    if reg["block_buy"]:
      continue
    buy_ceiling = max(stats["min_p05"], int(round(stats["median_hist"] * 0.78)))
    score = max(0.0, stats["roi_to_med_pct"]) * (min(stats["est_daily_vol"], 5000) ** 0.35)
    results.append(
      {
        "item_id": iid,
        "name": str(row["name"]),
        "vendor_price": row["vendor_price"],
        "is_1c_deposit": True,
        "regime": reg["regime"],
        "slope_pct_per_day": reg["slope_pct_per_day"],
        "buy_ceiling": buy_ceiling,
        "score": round(score, 1),
        **stats,
      }
    )

  results.sort(key=lambda x: (x["range_position_pct"] > 30.0, -x["score"], -x["est_daily_vol"]))
  return results[:limit]


def scan_anomalies(
  storage: MarketStorage,
  region: str,
  ruleset_id: int,
  house_id: int,
  budget_copper: int = 830000,
  lang: str = "ru",
  blacklisted_ids: set[int] | None = None,
  since_iso: str | None = None,
  limit: int = 80,
) -> list[dict[str, Any]]:
  """Detect 4 deterministic market anomalies: BELOW_VENDOR, SUPPLY_DRAIN, AIR_POCKET, PUMP."""
  muted = blacklisted_ids or set()
  meta = storage.get_latest_snapshot_meta(region, ruleset_id, house_id)
  latest_id = int(meta["latest_id"])
  if latest_id <= 0:
    return []

  with storage._connect() as conn:
    candidates = conn.execute(
      """
      SELECT o.item_id,
             COALESCE(l_req.name, m.name_ru, m.name_en, l_any.name) AS name,
             COALESCE(m.sell_price, l_req.vendor_price, l_any.vendor_price) AS vendor_price,
             o.min_unit, o.qty_at_min, o.p10_unit, o.p25_unit, o.median_unit,
             o.reset_cost_to_p10, o.reset_qty_to_p10, o.total_qty, o.listings
      FROM orderbook o
      LEFT JOIN item_meta m ON m.item_id = o.item_id
      LEFT JOIN item_locales l_req ON l_req.item_id = o.item_id AND l_req.lang = ?
      LEFT JOIN (
        SELECT item_id, MIN(name) AS name, MAX(vendor_price) AS vendor_price
        FROM item_locales GROUP BY item_id
      ) l_any ON l_any.item_id = o.item_id
      WHERE o.snapshot_id = ?
        AND o.listings >= 12
        AND o.total_qty >= 30
      """,
      (lang, latest_id),
    ).fetchall()

  # Priority ordering for sorting
  priority_order = {"BELOW_VENDOR": 0, "SUPPLY_DRAIN": 1, "AIR_POCKET": 2, "PUMP": 3}
  max_air_wall = max(50000, int(budget_copper * 0.25))
  results: list[dict[str, Any]] = []

  for row in candidates:
    iid = int(row["item_id"])
    if iid in muted:
      continue
    series = storage.get_item_series(
      iid, region, ruleset_id, house_id, limit=240, since_iso=since_iso
    )
    if len(series) < 8:
      continue

    stats = compute_troll_filtered_stats(series)
    raw_min = int(row["min_unit"])
    qty_at_min = int(row["qty_at_min"])
    cur_p10 = int(row["p10_unit"])
    cur_p25 = int(row["p25_unit"] or cur_p10)
    vendor_price = row["vendor_price"]
    cur_qty = int(row["total_qty"])
    med_hist = stats["median_hist"]
    est_vol = stats["est_daily_vol"]
    wall_cost = stats["wall_cost"]

    anomaly_type = ""
    anomaly_metric = ""
    target_price = med_hist
    roi_pct = stats["roi_to_med_pct"]
    score = 0.0

    # 1. BELOW_VENDOR: zero-risk arbitrage (>= 5% discount and >= 50c below NPC)
    if (
      vendor_price
      and int(vendor_price) > 0
      and 0 < raw_min <= int(vendor_price * 0.95)
      and (int(vendor_price) - raw_min) >= 50
      and qty_at_min >= 5
    ):
      vp = int(vendor_price)
      disc = round((1.0 - raw_min / vp) * 100.0, 1)
      anomaly_type = "BELOW_VENDOR"
      anomaly_metric = f"-{disc:.0f}% NPC"
      target_price = max(vp, med_hist)
      roi_pct = round(((target_price * 0.95) - raw_min) / raw_min * 100.0, 1)
      score = 1000.0 + roi_pct

    # 2. SUPPLY_DRAIN: sharp 1-3h supply drop while price hasn't spiked yet
    if not anomaly_type and len(series) >= 4 and est_vol >= 250:
      prev_qtys = [int(s["total_qty"]) for s in series[-4:-1]]
      peak_prev_qty = max(prev_qtys) if prev_qtys else 0
      if peak_prev_qty >= 100:
        drop_pct = (peak_prev_qty - cur_qty) / peak_prev_qty * 100.0
        if drop_pct >= 45.0 and stats["current_min"] <= max(stats["p75_hist"], med_hist):
          anomaly_type = "SUPPLY_DRAIN"
          anomaly_metric = f"-{drop_pct:.0f}% qty"
          target_price = max(stats["p75_hist"], med_hist)
          cur_m = max(1, stats["current_min"])
          roi_pct = round(((target_price * 0.95) - cur_m) / cur_m * 100.0, 1)
          score = 500.0 + drop_pct

    # 3. AIR_POCKET: huge p10 -> p25 gap with cheap wall clear
    if (
      not anomaly_type
      and cur_p10 > 0
      and cur_p25 >= int(cur_p10 * 1.75)
      and 0 < wall_cost <= max_air_wall
      and est_vol >= 150
    ):
      gap_x = cur_p25 / cur_p10
      anomaly_type = "AIR_POCKET"
      anomaly_metric = f"{gap_x:.1f}x gap"
      target_price = cur_p25
      cur_m = max(1, stats["current_min"])
      roi_pct = round(((target_price * 0.95) - cur_m) / cur_m * 100.0, 1)
      score = 300.0 + gap_x * 20.0

    # 4. PUMP: price surged >= 1.85x median (sell peak alert!)
    if not anomaly_type and med_hist > 0 and stats["current_min"] >= int(med_hist * 1.85) and est_vol >= 150:
      prem = (stats["current_min"] / med_hist - 1.0) * 100.0
      anomaly_type = "PUMP"
      anomaly_metric = f"+{prem:.0f}%"
      target_price = stats["current_min"]
      roi_pct = round(prem, 1)
      score = 100.0 + prem

    if not anomaly_type:
      continue

    results.append(
      {
        "item_id": iid,
        "name": str(row["name"] or f"Item #{iid}"),
        "vendor_price": vendor_price,
        "is_1c_deposit": not vendor_price or int(vendor_price) <= 0,
        "qty_at_min": qty_at_min,
        "target_price": target_price,
        "roi_pct": roi_pct,
        "anomaly_type": anomaly_type,
        "anomaly_metric": anomaly_metric,
        "score": round(score, 1),
        **stats,
        "current_min": raw_min if anomaly_type == "BELOW_VENDOR" else stats["current_min"],
      }
    )

  results.sort(key=lambda x: (priority_order.get(x["anomaly_type"], 9), -x["score"]))
  # Keep balanced top 25 per anomaly type so no single type crowds out others
  balanced: list[dict[str, Any]] = []
  per_type: dict[str, int] = {}
  for r in results:
    t = r["anomaly_type"]
    if per_type.get(t, 0) < 25:
      per_type[t] = per_type.get(t, 0) + 1
      balanced.append(r)
  return balanced[:limit]


WEEKDAY_SHORT_RU = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]
WEEKDAY_SHORT_EN = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def scan_patterns(
  storage: MarketStorage,
  region: str,
  ruleset_id: int,
  house_id: int,
  lang: str = "ru",
  blacklisted_ids: set[int] | None = None,
  min_daily_vol: int = 150,
  since_iso: str | None = None,
  utc_offset_hours: int = 2,
  limit: int = 90,
) -> list[dict[str, Any]]:
  """Detect repeatable market timing patterns: INTRADAY, RESET_CYCLE, WEEKDAY_PEAK."""
  from ah_flipper.orderbook import infer_house_fee

  blacklisted = blacklisted_ids or set()
  fee_rate = infer_house_fee(house_id)
  snaps, by_key, _, _ = storage.load_history(
    region, ruleset_id, house_id, since_iso=since_iso
  )
  if not snaps:
    return []

  snap_meta_latest = storage.get_latest_snapshot_meta(region, ruleset_id, house_id)
  latest_sid = int(snap_meta_latest["latest_id"])
  with storage._connect() as conn:
    snap_ts = {
      int(r["id"]): str(r["fetched_at"])
      for r in conn.execute(
        "SELECT id, fetched_at FROM snapshots WHERE region=? AND ruleset_id=? AND house_id=?",
        (region, ruleset_id, house_id),
      ).fetchall()
    }

  cand_ids = [
    iid
    for (iid, is_c), rows in by_key.items()
    if is_c == 1
    and iid not in blacklisted
    and len(rows) >= 36
    and int(rows[-1]["snapshot_id"]) == latest_sid
  ]
  if not cand_ids:
    return []

  locales = storage.get_item_locales(cand_ids, lang=lang)
  meta_map = storage.get_item_meta(cand_ids)
  wd_labels = WEEKDAY_SHORT_RU if lang == "ru" else WEEKDAY_SHORT_EN

  results: list[dict[str, Any]] = []
  now_local = datetime.now(timezone.utc) + timedelta(hours=utc_offset_hours)

  for iid in cand_ids:
    raw_rows = by_key[(iid, 1)]
    series = [
      {**r, "fetched_at": snap_ts.get(int(r["snapshot_id"]), "")}
      for r in raw_rows
      if snap_ts.get(int(r["snapshot_id"]))
    ]
    if len(series) < 36:
      continue

    stats = compute_troll_filtered_stats(series)
    if stats["est_daily_vol"] < min_daily_vol or stats["current_min"] < 50:
      continue
    reg = classify_regime(series, tz_offset_hours=utc_offset_hours)
    if reg["block_buy"]:
      continue

    loc = locales.get(iid) or {}
    meta = meta_map.get(iid) or {}
    meta_name = (meta.get("name_ru") if lang == "ru" else meta.get("name_en")) or ""
    name = str(meta_name or loc.get("name") or f"Item #{iid}")
    vp = meta.get("sell_price")
    if vp is None:
      vp = loc.get("vendor_price")
    is_1c = vp is not None and int(vp) <= 0
    category = str(
      (meta.get("item_class_ru") if lang == "ru" else meta.get("item_class_en")) or ""
    )
    cur_min = stats["current_min"]

    parsed_pts: list[tuple[datetime, int, int]] = []
    for r in series:
      try:
        dt_l = datetime.fromisoformat(r["fetched_at"].replace("Z", "+00:00")) + timedelta(
          hours=utc_offset_hours
        )
        parsed_pts.append((dt_l, int(r["min_unit"]), int(r["p10_unit"])))
      except Exception:
        continue
    if len(parsed_pts) < 36:
      continue

    base_item = {
      "item_id": iid,
      "name": name,
      "icon_url": str(meta.get("icon_url") or ""),
      "quality": str(meta.get("quality") or "COMMON"),
      "category": category,
      "vendor_price": vp,
      "is_1c_deposit": is_1c,
      "current_min": cur_min,
      "est_daily_vol": stats["est_daily_vol"],
      "min_p05": stats["min_p05"],
      "median_hist": stats["median_hist"],
      "max_p95": stats["max_p95"],
    }

    # --- 1. INTRADAY PATTERN (Morning/Night 00-11 vs Evening 16-23 within same day) ---
    by_day: dict[str, dict[str, list[int]]] = {}
    for dt_l, m_u, _ in parsed_pts:
      dk = dt_l.strftime("%Y-%m-%d")
      bucket = by_day.setdefault(dk, {"am": [], "pm": []})
      if 0 <= dt_l.hour <= 11:
        bucket["am"].append(m_u)
      elif 16 <= dt_l.hour <= 23:
        bucket["pm"].append(m_u)

    day_rois: list[float] = []
    am_meds: list[int] = []
    pm_meds: list[int] = []
    wins = 0
    for dk, b in by_day.items():
      if b["am"] and b["pm"]:
        am_p = int(median(b["am"]))
        pm_p = int(median(b["pm"]))
        if am_p > 0:
          roi = ((pm_p * (1.0 - fee_rate) - am_p) / am_p) * 100.0
          day_rois.append(roi)
          am_meds.append(am_p)
          pm_meds.append(pm_p)
          if roi >= 12.0:
            wins += 1

    if len(day_rois) >= 4:
      win_rate = round((wins / len(day_rois)) * 100.0, 1)
      med_roi = round(float(median(day_rois)), 1)
      if win_rate >= 60.0 and med_roi >= 15.0:
        am_typ = int(median(am_meds))
        pm_typ = int(median(pm_meds))
        buy_now = (0 <= now_local.hour <= 13) and (cur_min <= int(am_typ * 1.15))
        results.append(
          {
            **base_item,
            "pattern_type": "INTRADAY",
            "buy_window": "00:00–11:00",
            "sell_window": "16:00–23:00",
            "typical_buy": am_typ,
            "typical_sell": pm_typ,
            "win_rate_pct": win_rate,
            "wins": wins,
            "samples": len(day_rois),
            "avg_roi_pct": med_roi,
            "cycle_days": 1.0,
            "days_since_last": 0.0,
            "buy_now": buy_now,
            "score": round(win_rate * 1.5 + min(150.0, med_roi) + (40.0 if buy_now else 0.0), 1),
          }
        )

    # --- 2. RESET_CYCLE PATTERN (Repeated sharp >=1.85x resets separated by >=18h) ---
    peaks: list[tuple[datetime, int, int]] = []  # (dt, peak_price, prior_floor)
    for idx in range(12, len(parsed_pts)):
      dt_l, m_u, p10_u = parsed_pts[idx]
      prior_window = [p[1] for p in parsed_pts[max(0, idx - 12) : idx]]
      prior_floor = int(median(prior_window))
      if prior_floor <= 0:
        continue
      if m_u >= int(prior_floor * 1.85) and p10_u >= int(prior_floor * 1.50):
        if not peaks or (dt_l - peaks[-1][0]).total_seconds() >= 18 * 3600:
          peaks.append((dt_l, m_u, prior_floor))
        elif m_u > peaks[-1][1] and (dt_l - peaks[-1][0]).total_seconds() < 6 * 3600:
          peaks[-1] = (dt_l, m_u, peaks[-1][2])

    if len(peaks) >= 2:
      gaps = [
        (peaks[i][0] - peaks[i - 1][0]).total_seconds() / 86400.0
        for i in range(1, len(peaks))
      ]
      avg_cycle = round(sum(gaps) / len(gaps), 1)
      last_dt = parsed_pts[-1][0]
      days_since = round(max(0.0, (last_dt - peaks[-1][0]).total_seconds() / 86400.0), 1)
      floor_typ = int(median([p[2] for p in peaks]))
      peak_typ = int(median([p[1] for p in peaks]))
      if floor_typ > 0 and avg_cycle >= 0.8:
        reset_roi = round(((peak_typ * (1.0 - fee_rate) - floor_typ) / floor_typ) * 100.0, 1)
        buy_now = (cur_min <= int(floor_typ * 1.25)) and (days_since >= avg_cycle * 0.55)
        results.append(
          {
            **base_item,
            "pattern_type": "RESET_CYCLE",
            "buy_window": f"≤ {floor_typ}c",
            "sell_window": f"~{avg_cycle}d",
            "typical_buy": floor_typ,
            "typical_sell": peak_typ,
            "win_rate_pct": min(99.0, round(60.0 + len(peaks) * 12.0, 1)),
            "wins": len(peaks),
            "samples": len(peaks),
            "avg_roi_pct": reset_roi,
            "cycle_days": avg_cycle,
            "days_since_last": days_since,
            "buy_now": buy_now,
            "score": round(len(peaks) * 35.0 + min(200.0, reset_roi) + (60.0 if buy_now else 0.0), 1),
          }
        )

    # --- 3. WEEKDAY_PEAK PATTERN (Specific day of week consistently pricier) ---
    by_wd_day: dict[int, dict[str, list[int]]] = {w: {} for w in range(7)}
    for dt_l, m_u, _ in parsed_pts:
      wd = dt_l.weekday()
      dk = dt_l.strftime("%Y-%m-%d")
      by_wd_day[wd].setdefault(dk, []).append(m_u)

    wd_medians: dict[int, tuple[int, int]] = {}  # wd -> (median_price, distinct_days)
    for wd, day_map in by_wd_day.items():
      if day_map:
        day_meds = [int(median(vals)) for vals in day_map.values()]
        wd_medians[wd] = (int(median(day_meds)), len(day_meds))

    if len(wd_medians) >= 5:
      best_wd = max(wd_medians, key=lambda w: wd_medians[w][0])
      worst_wd = min(wd_medians, key=lambda w: wd_medians[w][0])
      best_p, best_n = wd_medians[best_wd]
      other_ps = [v[0] for w, v in wd_medians.items() if w != best_wd]
      other_med = int(median(other_ps)) if other_ps else 0
      if other_med > 0:
        wd_roi = round(((best_p * (1.0 - fee_rate) - other_med) / other_med) * 100.0, 1)
        if wd_roi >= 28.0:
          buy_now = (now_local.weekday() != best_wd) and (cur_min <= int(other_med * 1.10))
          results.append(
            {
              **base_item,
              "pattern_type": "WEEKDAY_PEAK",
              "buy_window": wd_labels[worst_wd],
              "sell_window": wd_labels[best_wd],
              "typical_buy": wd_medians[worst_wd][0],
              "typical_sell": best_p,
              "win_rate_pct": round(min(90.0, 50.0 + best_n * 15.0), 1),
              "wins": best_n,
              "samples": best_n,
              "avg_roi_pct": wd_roi,
              "cycle_days": 7.0,
              "days_since_last": 0.0,
              "buy_now": buy_now,
              "score": round(wd_roi + best_n * 20.0 + (35.0 if buy_now else 0.0), 1),
            }
          )

  results.sort(key=lambda r: (not r["buy_now"], -r["score"]))
  balanced: list[dict[str, Any]] = []
  per_type: dict[str, int] = {}
  for r in results:
    t = r["pattern_type"]
    if per_type.get(t, 0) < 30:
      per_type[t] = per_type.get(t, 0) + 1
      balanced.append(r)
  return balanced[:limit]


def compute_demand_flow(series: list[dict[str, Any]]) -> dict[str, Any]:
  """Compute hourly net buyout vs listing flow and detect bulk/whale buyout events."""
  empty_summary = {
    "estimated": True,
    "avg_hourly_buy": 0,
    "median_hourly_buy": 0,
    "max_hourly_buy": 0,
    "bulk_threshold": 0,
    "bulk_events_count": 0,
    "whale_resets_count": 0,
    "total_bought": 0,
    "total_listed": 0,
    "pressure": "balanced",
  }
  if len(series) < 2:
    return {"summary": empty_summary, "points": []}

  raw_points: list[dict[str, Any]] = []
  buy_values: list[int] = []
  total_bought = 0
  total_listed = 0

  for idx in range(1, len(series)):
    prev = series[idx - 1]
    curr = series[idx]
    prev_qty = int(prev.get("total_qty") or 0)
    curr_qty = int(curr.get("total_qty") or 0)
    prev_price = int(prev.get("min_unit") or 0)
    curr_price = int(curr.get("min_unit") or 0)

    price_change_pct = (
      round(((curr_price - prev_price) / prev_price) * 100.0, 1)
      if prev_price > 0
      else 0.0
    )

    net_delta = curr_qty - prev_qty
    # Ignore qty drops accompanied by >10% price crash in the same hour (likely cancel/reprice, not buyout)
    if net_delta < 0 and price_change_pct < -10.0:
      bought_qty = 0
    else:
      bought_qty = max(0, -net_delta)
    listed_qty = max(0, net_delta)
    total_bought += bought_qty
    total_listed += listed_qty
    if bought_qty > 0:
      buy_values.append(bought_qty)

    raw_points.append(
      {
        "fetched_at": curr.get("fetched_at"),
        "bought_qty": bought_qty,
        "listed_qty": listed_qty,
        "net_delta": net_delta,
        "min_unit": curr_price,
        "price_change_pct": price_change_pct,
        "is_bulk": False,
        "is_whale_reset": False,
      }
    )

  med_buy = int(median(buy_values)) if buy_values else 0
  avg_buy = int(round(sum(buy_values) / len(buy_values))) if buy_values else 0
  max_buy = max(buy_values) if buy_values else 0
  # A bulk buyout is at least 3x typical hourly buyout and at least 20 units
  bulk_threshold = max(20, int(round(med_buy * 3.0)))

  bulk_count = 0
  whale_reset_count = 0
  for pt in raw_points:
    if pt["bought_qty"] >= bulk_threshold and pt["bought_qty"] > 0:
      pt["is_bulk"] = True
      bulk_count += 1
      if pt["price_change_pct"] >= 15.0:
        pt["is_whale_reset"] = True
        whale_reset_count += 1

  if total_bought > total_listed * 1.25 and total_bought >= 20:
    pressure = "buying"
  elif total_listed > total_bought * 1.25 and total_listed >= 20:
    pressure = "flooding"
  else:
    pressure = "balanced"

  return {
    "summary": {
      "estimated": True,
      "avg_hourly_buy": avg_buy,
      "median_hourly_buy": med_buy,
      "max_hourly_buy": max_buy,
      "bulk_threshold": bulk_threshold,
      "bulk_events_count": bulk_count,
      "whale_resets_count": whale_reset_count,
      "total_bought": total_bought,
      "total_listed": total_listed,
      "pressure": pressure,
    },
    "points": raw_points,
  }


def classify_regime(
  series: list[dict[str, Any]],
  tz_offset_hours: int = 2,
) -> dict[str, Any]:
  """Classify 7-14d multi-timeframe price regime from daily medians of min_unit."""
  tz = timezone(timedelta(hours=tz_offset_hours))
  by_day: dict[str, list[int]] = {}
  for pt in series:
    ts = pt.get("fetched_at")
    price = int(pt.get("min_unit") or 0)
    if not ts or price <= 0:
      continue
    try:
      dt = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
      if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
      day_key = dt.astimezone(tz).strftime("%Y-%m-%d")
      by_day.setdefault(day_key, []).append(price)
    except Exception:
      continue

  sorted_days = sorted(by_day.keys())[-14:]
  daily_medians = [
    {"day": d, "median": int(median(by_day[d]))}
    for d in sorted_days
    if by_day[d]
  ]
  vals = [d["median"] for d in daily_medians]
  n = len(vals)
  if n < 4:
    return {
      "regime": "RANGE",
      "slope_pct_per_day": 0.0,
      "block_buy": False,
      "confidence": "LOW",
      "daily_medians": daily_medians,
    }

  # OLS linear slope in %/day normalized by mean daily median
  mean_x = (n - 1) / 2.0
  mean_y = sum(vals) / n
  denom = sum((i - mean_x) ** 2 for i in range(n))
  slope = (sum((i - mean_x) * (vals[i] - mean_y) for i in range(n)) / denom) if denom > 0 else 0.0
  slope_pct = round((slope / mean_y) * 100.0, 2) if mean_y > 0 else 0.0

  # Detect recovering after a prior decline (last 2 daily medians strictly rising from a trough)
  prior_peak = max(vals[:-2]) if n >= 5 else vals[0]
  if n >= 5 and vals[-1] > vals[-2] > vals[-3] and prior_peak >= vals[-3] * 1.15:
    regime = "RECOVERING"
    block_buy = False
  else:
    last3_med = median(vals[-3:])
    prior_slice = vals[:-3][-7:]
    prior_med = median(prior_slice) if prior_slice else last3_med
    consec_drops = 0
    for i in range(n - 1, 0, -1):
      if vals[i] < vals[i - 1]:
        consec_drops += 1
      else:
        break

    if prior_med > 0 and last3_med < prior_med * 0.60:
      regime = "CRASH"
      block_buy = True
    elif consec_drops >= 3 or slope_pct <= -4.5:
      regime = "DOWNTREND"
      block_buy = True
    elif slope_pct >= 4.0:
      regime = "UPTREND"
      block_buy = False
    else:
      regime = "RANGE"
      block_buy = False

  confidence = "HIGH" if n >= 7 else "MEDIUM"
  return {
    "regime": regime,
    "slope_pct_per_day": slope_pct,
    "block_buy": block_buy,
    "confidence": confidence,
    "daily_medians": daily_medians,
  }
