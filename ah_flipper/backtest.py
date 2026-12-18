"""Walk-forward backtester for validating flip strategies on local SQLite history."""

from __future__ import annotations

from dataclasses import dataclass
from statistics import median
from typing import Any

from .orderbook import QUANT_MIN_SNAPSHOTS, analyze_orderbook, infer_house_fee
from .storage import MarketStorage


@dataclass(frozen=True)
class BacktestHorizonResult:
  horizon_hours: int
  signals: int
  wins: int
  hits_target: int
  avg_roi_pct: float
  median_roi_pct: float
  high_conf_wins: int
  high_conf_total: int

  @property
  def win_rate_pct(self) -> float:
    return (self.wins / self.signals) * 100.0 if self.signals else 0.0

  @property
  def hit_target_pct(self) -> float:
    return (self.hits_target / self.signals) * 100.0 if self.signals else 0.0

  @property
  def high_conf_win_rate_pct(self) -> float:
    return (self.high_conf_wins / self.high_conf_total) * 100.0 if self.high_conf_total else 0.0


def run_walk_forward_backtest(
  storage: MarketStorage,
  region: str,
  ruleset_id: int,
  house_id: int,
  budget_copper: int,
  horizons: list[int],
  fee_rate: float | None = None,
  min_roi_pct: float = 12.0,
  top_per_snapshot: int = 15,
) -> tuple[list[BacktestHorizonResult], int]:
  """Simulate signals strictly chronologically using only past snapshots <= t."""
  eff_fee = fee_rate if fee_rate is not None else infer_house_fee(house_id)

  with storage._connect() as conn:
    snaps = conn.execute(
      """
      SELECT id FROM snapshots
      WHERE region = ? AND ruleset_id = ? AND house_id = ? AND source_type = 'commodities'
      ORDER BY id ASC
      """,
      (region, ruleset_id, house_id),
    ).fetchall()
    snap_ids = [int(s["id"]) for s in snaps]
    if len(snap_ids) <= QUANT_MIN_SNAPSHOTS:
      return [], len(snap_ids)

    by_snap: dict[int, dict[int, dict[str, Any]]] = {}
    for sid in snap_ids:
      rows = conn.execute(
        "SELECT * FROM orderbook WHERE snapshot_id = ? AND is_commodity = 1",
        (sid,),
      ).fetchall()
      by_snap[sid] = {int(r["item_id"]): dict(r) for r in rows}

  results: list[BacktestHorizonResult] = []
  for horizon in horizons:
    if len(snap_ids) <= QUANT_MIN_SNAPSHOTS + horizon:
      continue

    signals = 0
    wins = 0
    hits_target = 0
    high_wins = 0
    high_total = 0
    rois: list[float] = []

    for idx in range(QUANT_MIN_SNAPSHOTS, len(snap_ids) - horizon):
      cur_sid = snap_ids[idx]
      fut_sids = snap_ids[idx + 1 : idx + 1 + horizon]

      hist_by_item: dict[tuple[int, int], list[dict[str, Any]]] = {}
      for h_sid in snap_ids[: idx + 1]:
        for iid, row in by_snap[h_sid].items():
          hist_by_item.setdefault((iid, 1), []).append(row)

      latest_rows = list(by_snap[cur_sid].values())
      ops = analyze_orderbook(
        latest_rows=latest_rows,
        history_by_item=hist_by_item,
        budget_copper=budget_copper,
        fee_rate=eff_fee,
        min_roi_pct=min_roi_pct,
        limit=top_per_snapshot,
      )

      for op in ops:
        fut_rows = [by_snap[f].get(op.item_id) for f in fut_sids]
        fut_rows = [r for r in fut_rows if r]
        if not fut_rows:
          continue

        max_fut_min = max(int(r["min_unit"]) for r in fut_rows)
        # Conservative LIFO exit: assume exit at target if reached, else best LIFO min
        exit_price = min(max_fut_min, op.target_sell_unit) if max_fut_min >= op.target_sell_unit else max_fut_min
        net = int(exit_price * (1.0 - eff_fee)) - op.buy_unit
        roi_real = (net / op.buy_unit) * 100.0

        signals += 1
        rois.append(roi_real)
        if net > 0:
          wins += 1
          if op.confidence == "HIGH":
            high_wins += 1
        if op.confidence == "HIGH":
          high_total += 1
        if max_fut_min >= op.target_sell_unit:
          hits_target += 1

    results.append(
      BacktestHorizonResult(
        horizon_hours=horizon,
        signals=signals,
        wins=wins,
        hits_target=hits_target,
        avg_roi_pct=(sum(rois) / len(rois)) if rois else 0.0,
        median_roi_pct=float(median(rois)) if rois else 0.0,
        high_conf_wins=high_wins,
        high_conf_total=high_total,
      )
    )

  return results, len(snap_ids)
