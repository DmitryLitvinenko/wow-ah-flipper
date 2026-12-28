#!/usr/bin/env python3
"""CLI entry point for the WoW Forever AH Flipper (Direct Blizzard API)."""

from __future__ import annotations

import argparse
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

from ah_flipper import __version__
from ah_flipper.backtest import run_walk_forward_backtest
from ah_flipper.blizzard_api import BlizzardForeverClient
from ah_flipper.config import load_blizzard_settings
from ah_flipper.formatter import format_gold, format_table, render_html_report
from ah_flipper.localization import ItemLocalizer
from ah_flipper.orderbook import (
  aggregate_orderbook,
  analyze_orderbook,
  attach_localization,
  attach_sell_peak_localization,
  build_auctionator_import_string,
  find_sell_peaks,
  infer_house_fee,
)
from ah_flipper.storage import MarketStorage

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "data" / "market.db"
REPORT_PATH = BASE_DIR / "reports" / "latest_report.html"
WATCH_LOG_PATH = BASE_DIR / "data" / "watch.log"


def _resolve_target(args: argparse.Namespace) -> tuple[BlizzardForeverClient, str, int, int]:
  settings = load_blizzard_settings(BASE_DIR)
  region = (getattr(args, "region", None) or settings.region).lower()
  ruleset_id = int(getattr(args, "ruleset", None) or settings.ruleset_id)
  house_id = int(getattr(args, "house", None) or settings.house_id)
  client = BlizzardForeverClient(
    client_id=settings.client_id,
    client_secret=settings.client_secret,
    region=region,
  )
  return client, region, ruleset_id, house_id


def cmd_houses(args: argparse.Namespace) -> int:
  client, region, ruleset_id, _ = _resolve_target(args)
  houses = client.get_auction_houses(ruleset_id)
  rows = []
  for h in houses:
    raw_name = h.get("name", "")
    if isinstance(raw_name, dict):
      name_str = str(raw_name.get("ru_RU") or raw_name.get("en_US") or raw_name)
    else:
      name_str = str(raw_name)
    rows.append([str(h.get("id", "")), name_str, str((h.get("key") or {}).get("href", ""))])
  print(f"Blizzard Forever AH | region={region.upper()} | ruleset={ruleset_id}")
  print(format_table(["HouseID", "Name", "Href"], rows))
  return 0


def _collect_once(args: argparse.Namespace) -> int:
  """Download new snapshots if modified; returns number of newly saved snapshots."""
  client, region, ruleset_id, house_id = _resolve_target(args)
  storage = MarketStorage(DB_PATH)

  sources = ["commodities"] if args.commodities_only else ["commodities", "auctions"]
  saved = 0
  for source in sources:
    last_mod = None if args.force else storage.get_last_modified(region, ruleset_id, house_id, source)
    if source == "commodities":
      res = client.get_commodities(ruleset_id, house_id, if_modified_since=last_mod)
    else:
      res = client.get_auctions(ruleset_id, house_id, if_modified_since=last_mod)

    if res.not_modified:
      print(f"[{source}] 304 Not Modified (last_modified={res.last_modified})")
      continue

    summaries = aggregate_orderbook(res.auctions, is_commodity=(source == "commodities"))
    snap_id = storage.save_orderbook(
      region=region,
      ruleset_id=ruleset_id,
      house_id=house_id,
      source_type=source,
      last_modified=res.last_modified,
      raw_lots_count=len(res.auctions),
      summaries=summaries,
    )
    saved += 1
    print(
      f"[{source}] Snapshot #{snap_id} saved: {len(res.auctions)} raw lots -> "
      f"{len(summaries)} unique items (last_modified={res.last_modified})"
    )
  return saved


def cmd_collect(args: argparse.Namespace) -> int:
  _collect_once(args)
  return 0


def cmd_analyze(args: argparse.Namespace) -> int:
  settings = load_blizzard_settings(BASE_DIR)
  region = (args.region or settings.region).lower()
  ruleset_id = int(args.ruleset or settings.ruleset_id)
  house_id = int(args.house or settings.house_id)
  budget_copper = int(round(args.budget * 10000))

  storage = MarketStorage(DB_PATH)
  latest_rows, history_by_item, snap_count, latest_ts = storage.load_history(
    region=region,
    ruleset_id=ruleset_id,
    house_id=house_id,
  )
  if not latest_rows:
    print("No Blizzard snapshots found yet. Run: python3 cli.py collect", file=sys.stderr)
    return 1

  fee_rate = args.fee if args.fee is not None else infer_house_fee(house_id)
  flips = analyze_orderbook(
    latest_rows=latest_rows,
    history_by_item=history_by_item,
    budget_copper=budget_copper,
    fee_rate=fee_rate,
    min_roi_pct=args.min_roi,
    commodities_only=not args.include_gear,
    limit=args.top,
  )
  sell_peaks = find_sell_peaks(
    latest_rows=latest_rows,
    history_by_item=history_by_item,
    limit=12,
  )

  print(f"Resolving localized item names ({args.lang}) from SQLite cache / Wowhead...")
  localizer = ItemLocalizer(storage, lang=args.lang)
  all_ids = [op.item_id for op in flips] + [p.item_id for p in sell_peaks]
  locale_map = localizer.resolve_items(all_ids)
  flips = attach_localization(flips, locale_map)
  sell_peaks = attach_sell_peak_localization(sell_peaks, locale_map)

  auc_string = build_auctionator_import_string(
    f"BlizzardFlips_{house_id}_{args.lang}",
    flips[:15],
  )
  report_file = render_html_report(
    REPORT_PATH,
    region=region,
    ruleset_id=ruleset_id,
    house_id=house_id,
    as_of=latest_ts,
    snapshots_count=snap_count,
    budget_copper=budget_copper,
    flips=flips,
    auctionator_string=auc_string,
    sell_peaks=sell_peaks,
  )

  print(
    f"\nBlizzard Quant Analysis | {region.upper()} ruleset={ruleset_id} house={house_id} | "
    f"Snapshots in DB: {snap_count} | Budget: {format_gold(budget_copper)}"
  )
  flip_table = [
    [
      op.display_name[:30],
      f"{op.flip_type} ({op.mad_z:.1f})" if op.crossings > 0 else op.flip_type,
      format_gold(op.buy_unit),
      format_gold(op.target_sell_unit),
      f"{format_gold(op.wall_cost)} ({op.wall_qty})" if op.wall_cost > 0 else "-",
      f"{op.roi_pct:.1f}%",
      f"{op.est_daily_vol:.0f}/d",
      f"{op.recommended_qty} ({format_gold(op.total_cost)})",
      format_gold(op.est_daily_profit),
      op.confidence,
    ]
    for op in flips
  ]
  print(
    format_table(
      ["Item", "Strategy", "Buy", "Target", "Wall Cost", "ROI", "EstVol", "Rec Qty (Cost)", "Est Daily", "Conf"],
      flip_table,
    )
  )
  if sell_peaks:
    print("\n=== SELL PEAKS (BEST TO SELL / FARM RIGHT NOW) ===")
    peak_table = [
      [
        p.display_name[:32],
        format_gold(p.current_min),
        format_gold(p.hist_median),
        f"+{p.premium_pct:.1f}%",
        str(p.total_qty),
        str(p.listings),
      ]
      for p in sell_peaks[:10]
    ]
    print(format_table(["Item", "Now", "Hist Med", "Premium", "Qty", "Lots"], peak_table))
  print(f"\nHTML dashboard written to: {report_file}")
  print(f"SQLite database: {DB_PATH}")
  return 0


def cmd_backtest(args: argparse.Namespace) -> int:
  settings = load_blizzard_settings(BASE_DIR)
  region = (args.region or settings.region).lower()
  ruleset_id = int(args.ruleset or settings.ruleset_id)
  house_id = int(args.house or settings.house_id)
  budget_copper = int(round(args.budget * 10000))
  horizons = [int(h.strip()) for h in args.horizons.split(",") if h.strip()]

  storage = MarketStorage(DB_PATH)
  results, total_snaps = run_walk_forward_backtest(
    storage=storage,
    region=region,
    ruleset_id=ruleset_id,
    house_id=house_id,
    budget_copper=budget_copper,
    horizons=horizons,
    fee_rate=args.fee,
    min_roi_pct=args.min_roi,
    top_per_snapshot=args.top,
  )
  if not results:
    print(
      f"Not enough snapshots for walk-forward backtest (found {total_snaps}, need >12 + horizon).",
      file=sys.stderr,
    )
    return 1

  print(
    f"Walk-Forward Backtest | {region.upper()} ruleset={ruleset_id} house={house_id} | "
    f"Snapshots: {total_snaps} | Budget: {format_gold(budget_copper)}"
  )
  rows = [
    [
      f"+{r.horizon_hours}h",
      str(r.signals),
      f"{r.win_rate_pct:.1f}% ({r.wins}/{r.signals})",
      f"{r.hit_target_pct:.1f}%",
      f"{r.avg_roi_pct:+.1f}%",
      f"{r.median_roi_pct:+.1f}%",
      f"{r.high_conf_win_rate_pct:.1f}% ({r.high_conf_wins}/{r.high_conf_total})" if r.high_conf_total else "-",
    ]
    for r in results
  ]
  print(
    format_table(
      ["Horizon", "Signals", "Win Rate (LIFO)", "Hit Target", "Avg ROI", "Med ROI", "HIGH Conf Win"],
      rows,
    )
  )
  return 0


def cmd_run(args: argparse.Namespace) -> int:
  rc = cmd_collect(args)
  if rc != 0:
    return rc
  return cmd_analyze(args)


def seconds_until_next_minute(now: datetime, target_minute: int) -> float:
  """Return seconds from `now` until the next occurrence of `:target_minute:00`."""
  candidate = now.replace(minute=target_minute % 60, second=0, microsecond=0)
  if candidate <= now:
    candidate += timedelta(hours=1)
  return max(1.0, (candidate - now).total_seconds())


def _log_watch(message: str, log_path: Path = WATCH_LOG_PATH, to_stderr: bool = False) -> None:
  """Write a timestamped line to console (flushed) and append to watch.log."""
  stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
  line = f"[{stamp}] {message}"
  stream = sys.stderr if to_stderr else sys.stdout
  print(line, file=stream, flush=True)
  log_path.parent.mkdir(parents=True, exist_ok=True)
  with log_path.open("a", encoding="utf-8") as fh:
    fh.write(line + "\n")


def _sleep_until(target_dt: datetime, poll_sec: float = 5.0) -> bool:
  """Sleep in short wall-clock chunks so macOS sleep cannot freeze the schedule.

  Returns True if woken up after target_dt (e.g. laptop sleep), False on normal tick.
  """
  is_tty = sys.stdout.isatty()
  while True:
    now = datetime.now()
    remaining = (target_dt - now).total_seconds()
    if remaining <= 0:
      if is_tty:
        print("\r" + " " * 78 + "\r", end="", flush=True)
      return remaining < -60.0

    mins = int(remaining // 60)
    secs = int(remaining % 60)
    if is_tty:
      status = (
        f"\r[{now.strftime('%H:%M:%S')}] Alive | "
        f"Next check: {target_dt.strftime('%H:%M:%S')} ({mins:02d}m {secs:02d}s left) | Ctrl+C to stop"
      )
      print(status, end="", flush=True)
    time.sleep(min(poll_sec, remaining))


def cmd_watch(args: argparse.Namespace) -> int:
  log_path = Path(args.log_file) if args.log_file else WATCH_LOG_PATH
  _log_watch(
    f"Watch started (stops on Ctrl+C or terminal close) | "
    f"target=XX:{args.minute:02d} | analyze={args.analyze} | log={log_path}",
    log_path=log_path,
  )
  first_run = True
  try:
    while True:
      _log_watch("Running hourly Blizzard API check...", log_path=log_path)
      try:
        saved = _collect_once(args)
        # If scheduled check at XX:38 hit 304 (Blizzard slight delay), retry up to 3x every 30s
        if not first_run and saved == 0 and args.interval is None:
          for retry in range(1, 4):
            _log_watch(
              f"Snapshot not published yet (304); retrying in 30s ({retry}/3)...",
              log_path=log_path,
            )
            time.sleep(30.0)
            saved = _collect_once(args)
            if saved > 0:
              break

        if saved > 0:
          _log_watch(f"Saved {saved} new snapshot(s) to {DB_PATH.name}.", log_path=log_path)
          try:
            from ah_flipper.telegram_bot import send_hourly_digest_if_enabled
            from desktop.backend.server import FlipperService

            svc = FlipperService()
            sent = send_hourly_digest_if_enabled(BASE_DIR, svc.storage, lambda: svc.get_actions(lang="ru"))
            if sent:
              _log_watch("[Telegram] Hourly snapshot digest sent.", log_path=log_path)
          except Exception as tg_exc:
            _log_watch(f"[Telegram] Digest skipped: {tg_exc}", log_path=log_path)
        else:
          _log_watch("No new snapshot (304 Not Modified).", log_path=log_path)

        if args.analyze and (saved > 0 or first_run):
          cmd_analyze(args)
          _log_watch(f"Updated HTML report: {REPORT_PATH.name}.", log_path=log_path)
      except Exception as exc:
        _log_watch(f"Error (will retry next cycle): {exc}", log_path=log_path, to_stderr=True)

      first_run = False
      now = datetime.now()
      if args.interval is not None:
        wait_sec = max(60.0, float(args.interval) * 60.0)
      else:
        settings = load_blizzard_settings(BASE_DIR)
        region = (args.region or settings.region).lower()
        ruleset_id = int(args.ruleset or settings.ruleset_id)
        house_id = int(args.house or settings.house_id)
        auto_min = MarketStorage(DB_PATH).get_recommended_watch_minute(
          region, ruleset_id, house_id, buffer_minutes=2, fallback=args.minute
        )
        if auto_min != args.minute:
          _log_watch(
            f"Auto-tuned watch schedule: XX:{args.minute:02d} -> XX:{auto_min:02d} (Blizzard Last-Modified + 2m)",
            log_path=log_path,
          )
          args.minute = auto_min
        wait_sec = seconds_until_next_minute(now, args.minute)
      next_dt = now + timedelta(seconds=wait_sec)
      _log_watch(
        f"Next check scheduled at {next_dt.strftime('%H:%M:%S')} "
        f"(in {int(wait_sec // 60)}m {int(wait_sec % 60)}s).",
        log_path=log_path,
      )
      woke_late = _sleep_until(next_dt)
      if woke_late:
        _log_watch("System resumed past target time; collecting immediately.", log_path=log_path)
  except KeyboardInterrupt:
    _log_watch("Watch stopped by user (Ctrl+C).", log_path=log_path)
    return 0


def cmd_trade_add(args: argparse.Namespace) -> int:
  storage = MarketStorage(DB_PATH)
  unit_copper = int(round(args.price * 10000))
  trade_id = storage.add_trade(
    house_id=args.house,
    item_name=args.item,
    side=args.side,
    quantity=args.qty,
    unit_price_copper=unit_copper,
    fee_rate=args.fee,
    note=args.note,
  )
  print(
    f"Recorded trade #{trade_id}: {args.side.upper()} {args.qty}x {args.item} @ {format_gold(unit_copper)}"
  )
  return 0


def cmd_trade_pnl(_args: argparse.Namespace) -> int:
  storage = MarketStorage(DB_PATH)
  summary = storage.get_pnl_summary()
  print(
    f"Trades: {summary['trades_count']} | "
    f"Spent: {format_gold(summary['total_spent'])} | "
    f"Net Revenue: {format_gold(summary['total_revenue'])} | "
    f"Net P&L: {format_gold(summary['net_profit'])}"
  )
  rows = [
    [
      name[:34],
      str(data["bought_qty"]),
      str(data["sold_qty"]),
      format_gold(data["spent"]),
      format_gold(data["revenue"]),
      format_gold(data["revenue"] - data["spent"]),
    ]
    for name, data in summary["by_item"].items()
  ]
  print(format_table(["Item", "Bought", "Sold", "Spent", "Net Rev", "Net P&L"], rows))
  return 0


def cmd_schedule(_args: argparse.Namespace) -> int:
  python_bin = sys.executable
  cli_path = BASE_DIR / "cli.py"
  log_path = BASE_DIR / "data" / "collector.log"
  plist = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>com.local.wow-ah-flipper.collector</string>
  <key>ProgramArguments</key>
  <array>
    <string>{python_bin}</string>
    <string>{cli_path}</string>
    <string>collect</string>
  </array>
  <key>WorkingDirectory</key>
  <string>{BASE_DIR}</string>
  <key>StartCalendarInterval</key>
  <dict>
    <key>Minute</key>
    <integer>38</integer>
  </dict>
  <key>RunAtLoad</key>
  <true/>
  <key>StandardOutPath</key>
  <string>{log_path}</string>
  <key>StandardErrorPath</key>
  <string>{log_path}</string>
</dict>
</plist>"""
  print(plist)
  return 0


def build_parser() -> argparse.ArgumentParser:
  parser = argparse.ArgumentParser(description="WoW Forever AH Flipper (Blizzard Game Data API)")
  parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
  sub = parser.add_subparsers(dest="command", required=True)

  p_houses = sub.add_parser("houses", help="List ruleset auction houses from Blizzard API")
  p_houses.add_argument("--region", default=None, help="Region override (eu/us)")
  p_houses.add_argument("--ruleset", type=int, default=None, help="Ruleset ID (1=PvP, 2=Normal, 3=RP, 4=HC)")
  p_houses.set_defaults(func=cmd_houses)

  p_collect = sub.add_parser("collect", help="Download latest Blizzard order book into SQLite")
  p_collect.add_argument("--region", default=None, help="Region override (eu/us)")
  p_collect.add_argument("--ruleset", type=int, default=None, help="Ruleset ID override")
  p_collect.add_argument("--house", type=int, default=None, help="House ID override (e.g. 110)")
  p_collect.add_argument("--commodities-only", action="store_true", help="Only fetch stackable commodities")
  p_collect.add_argument("--force", action="store_true", help="Ignore If-Modified-Since cache")
  p_collect.set_defaults(func=cmd_collect)

  p_analyze = sub.add_parser("analyze", help="Analyze locally collected Blizzard order books")
  p_analyze.add_argument("--region", default=None, help="Region override (eu/us)")
  p_analyze.add_argument("--ruleset", type=int, default=None, help="Ruleset ID override")
  p_analyze.add_argument("--house", type=int, default=None, help="House ID override")
  p_analyze.add_argument("--budget", type=float, default=500.0, help="Trading budget in gold (default: 500)")
  p_analyze.add_argument("--min-roi", type=float, default=12.0, help="Minimum net ROI percent (default: 12)")
  p_analyze.add_argument("--fee", type=float, default=None, help="AH fee override (0.05 or 0.15)")
  p_analyze.add_argument("--top", type=int, default=20, help="Number of top flips to display")
  p_analyze.add_argument("--include-gear", action="store_true", help="Include non-commodity gear/recipes")
  p_analyze.add_argument("--lang", choices=["ru", "en"], default="ru", help="Item localization (default: ru)")
  p_analyze.set_defaults(func=cmd_analyze)

  p_bt = sub.add_parser("backtest", help="Run walk-forward backtest on collected SQLite snapshots")
  p_bt.add_argument("--region", default=None, help="Region override (eu/us)")
  p_bt.add_argument("--ruleset", type=int, default=None, help="Ruleset ID override")
  p_bt.add_argument("--house", type=int, default=None, help="House ID override")
  p_bt.add_argument("--budget", type=float, default=50.0, help="Simulated budget in gold (default: 50)")
  p_bt.add_argument("--min-roi", type=float, default=12.0, help="Minimum net ROI percent (default: 12)")
  p_bt.add_argument("--fee", type=float, default=None, help="AH fee override")
  p_bt.add_argument("--horizons", default="1,3,6,12", help="Comma-separated exit horizons in hours (default: 1,3,6,12)")
  p_bt.add_argument("--top", type=int, default=15, help="Max signals per snapshot (default: 15)")
  p_bt.set_defaults(func=cmd_backtest)

  p_run = sub.add_parser("run", help="Collect latest Blizzard snapshot and run analysis")
  p_run.add_argument("--region", default=None, help="Region override (eu/us)")
  p_run.add_argument("--ruleset", type=int, default=None, help="Ruleset ID override")
  p_run.add_argument("--house", type=int, default=None, help="House ID override")
  p_run.add_argument("--commodities-only", action="store_true", help="Only fetch stackable commodities")
  p_run.add_argument("--force", action="store_true", help="Ignore If-Modified-Since cache")
  p_run.add_argument("--budget", type=float, default=500.0, help="Trading budget in gold (default: 500)")
  p_run.add_argument("--min-roi", type=float, default=12.0, help="Minimum net ROI percent (default: 12)")
  p_run.add_argument("--fee", type=float, default=None, help="AH fee override (0.05 or 0.15)")
  p_run.add_argument("--top", type=int, default=20, help="Number of top flips to display")
  p_run.add_argument("--include-gear", action="store_true", help="Include non-commodity gear/recipes")
  p_run.add_argument("--lang", choices=["ru", "en"], default="ru", help="Item localization (default: ru)")
  p_run.set_defaults(func=cmd_run)

  p_watch = sub.add_parser(
    "watch",
    help="Foreground auto-collector loop (stops when terminal closes or on Ctrl+C)",
  )
  p_watch.add_argument("--region", default=None, help="Region override (eu/us)")
  p_watch.add_argument("--ruleset", type=int, default=None, help="Ruleset ID override")
  p_watch.add_argument("--house", type=int, default=None, help="House ID override")
  p_watch.add_argument("--commodities-only", action="store_true", help="Only fetch stackable commodities")
  p_watch.add_argument("--force", action="store_true", help="Ignore If-Modified-Since cache")
  p_watch.add_argument("--minute", type=int, default=38, help="Minute of each hour to poll (default: 38)")
  p_watch.add_argument("--interval", type=int, default=None, help="Fixed interval in minutes instead of XX:minute")
  p_watch.add_argument("--analyze", action="store_true", help="Also regenerate HTML report after each collect")
  p_watch.add_argument("--budget", type=float, default=500.0, help="Budget in gold when --analyze is set")
  p_watch.add_argument("--min-roi", type=float, default=12.0, help="Min ROI when --analyze is set")
  p_watch.add_argument("--fee", type=float, default=None, help="AH fee override")
  p_watch.add_argument("--top", type=int, default=20, help="Top flips count when --analyze is set")
  p_watch.add_argument("--include-gear", action="store_true", help="Include non-commodity gear when --analyze is set")
  p_watch.add_argument("--lang", choices=["ru", "en"], default="ru", help="Localization when --analyze is set")
  p_watch.add_argument("--log-file", default=None, help="Custom log file path (default: data/watch.log)")
  p_watch.set_defaults(func=cmd_watch)

  p_trade = sub.add_parser("trade", help="Log personal trades and inspect P&L")
  trade_sub = p_trade.add_subparsers(dest="trade_cmd", required=True)

  p_add = trade_sub.add_parser("add", help="Record a buy or sell transaction")
  p_add.add_argument("--house", type=int, default=110, help="Blizzard house ID")
  p_add.add_argument("--item", required=True, help="Item name")
  p_add.add_argument("--side", choices=["buy", "sell"], required=True, help="buy or sell")
  p_add.add_argument("--qty", type=int, required=True, help="Quantity")
  p_add.add_argument("--price", type=float, required=True, help="Unit price in gold (e.g. 12.5)")
  p_add.add_argument("--fee", type=float, default=0.05, help="AH fee rate for sells (default: 0.05)")
  p_add.add_argument("--note", default="", help="Optional note")
  p_add.set_defaults(func=cmd_trade_add)

  p_pnl = trade_sub.add_parser("pnl", help="Show personal P&L summary")
  p_pnl.set_defaults(func=cmd_trade_pnl)

  p_sched = sub.add_parser("schedule", help="Print macOS launchd plist for hourly collection")
  p_sched.set_defaults(func=cmd_schedule)

  return parser


def main() -> int:
  parser = build_parser()
  args = parser.parse_args()
  return args.func(args)


if __name__ == "__main__":
  raise SystemExit(main())
