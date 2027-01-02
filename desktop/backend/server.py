#!/usr/bin/env python3
"""Zero-dependency local HTTP/SSE API server for WoW Forever AH Flipper Desktop v2.0."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import fcntl
import json
import mimetypes
import os
import subprocess
import sys
import threading
import time
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
  sys.path.insert(0, str(ROOT_DIR))

from ah_flipper import __version__
from ah_flipper.actions import build_buy_actions, build_my_lots_actions
from ah_flipper.analytics import (
  EVENT_PRESETS,
  classify_regime,
  compute_auto_ladder,
  compute_demand_flow,
  compute_heatmap,
  compute_troll_filtered_stats,
  scan_1c_deposit_swings,
  scan_anomalies,
  scan_patterns,
)
from ah_flipper.notifier import evaluate_notifications, send_macos_notification
from ah_flipper.telegram_bot import (
  TelegramBotWorker,
  _tg_request,
  extract_chat_id_from_updates,
  load_telegram_config,
  save_telegram_chat_id,
  send_telegram_message,
)
from ah_flipper.blizzard_api import BlizzardForeverClient
from ah_flipper.config import load_blizzard_settings
from ah_flipper.localization import ItemLocalizer
from ah_flipper.orderbook import (
  analyze_orderbook,
  attach_localization,
  attach_sell_peak_localization,
  build_auctionator_import_string,
  find_sell_peaks,
  infer_house_fee,
)
from ah_flipper.portfolio import (
  DEFAULT_GOAL_COPPER,
  DEFAULT_WOW_DIR,
  build_portfolio_summary,
  discover_saved_variables,
  install_wow_addon,
  parse_lua_saved_variables,
)
from ah_flipper.storage import MarketStorage
from ah_flipper.updater import apply_update, check_for_updates

DB_PATH = ROOT_DIR / "data" / "market.db"
WATCH_LOG_PATH = ROOT_DIR / "data" / "watch.log"
LOCK_PATH = ROOT_DIR / "data" / "collect.lock"
STATIC_DIR = ROOT_DIR / "desktop" / "ui" / "dist"
MAX_DB_SIZE_MB = 2048.0
DEFAULT_WATCH_MINUTE = 4


def compute_next_snapshot_eta(
  now_utc: datetime | None = None,
  minute: int = DEFAULT_WATCH_MINUTE,
) -> tuple[datetime, int]:
  """Compute the next hourly watch snapshot timestamp (at :minute) and seconds remaining."""
  now = (now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc)
  candidate = now.replace(minute=int(minute), second=0, microsecond=0)
  if candidate <= now:
    candidate += timedelta(hours=1)
  remaining = max(1, int(round((candidate - now).total_seconds())))
  return candidate, remaining


def read_appended_log_lines(log_path: Path, offset: int) -> tuple[list[str], int]:
  """Read newly appended complete lines from a log file, handling missing files and truncation."""
  if not log_path.exists():
    return [], 0
  try:
    size = log_path.stat().st_size
    start = 0 if offset > size else offset
    if size <= start:
      return [], start
    with log_path.open("rb") as fh:
      fh.seek(start)
      chunk = fh.read()
    last_nl = chunk.rfind(b"\n")
    if last_nl == -1:
      return [], start
    complete = chunk[: last_nl + 1]
    new_offset = start + len(complete)
    text = complete.decode("utf-8", errors="replace")
    lines = [ln.rstrip("\r") for ln in text.splitlines() if ln.strip()]
    return lines, new_offset
  except OSError:
    return [], offset


class FlipperService:
  """Thread-safe service layer with snapshot-keyed caching over MarketStorage."""

  def __init__(self) -> None:
    self.settings = load_blizzard_settings(ROOT_DIR)
    self.storage = MarketStorage(DB_PATH)
    self._cache_lock = threading.Lock()
    self._history_cache: dict[tuple[int, str], Any] = {}
    self._swings_cache: dict[tuple[Any, ...], list[dict[str, Any]]] = {}
    self._anomalies_cache: dict[tuple[Any, ...], dict[str, Any]] = {}
    self._patterns_cache: dict[tuple[Any, ...], dict[str, Any]] = {}
    self._blizz_client: BlizzardForeverClient | None = None
    self._meta_inflight: set[int] = set()
    self._meta_lock = threading.Lock()
    self._catalog_syncing = False
    self._update_cache: tuple[float, dict[str, Any]] | None = None
    self._update_lock = threading.Lock()
    self._actions_cache: dict[tuple[Any, ...], dict[str, Any]] = {}
    self._notify_last_sent: dict[str, int] = {}

  def _get_blizz_client(self) -> BlizzardForeverClient | None:
    if self._blizz_client is not None:
      return self._blizz_client
    cid = getattr(self.settings, "client_id", "")
    csec = getattr(self.settings, "client_secret", "")
    if not cid or not csec:
      return None
    self._blizz_client = BlizzardForeverClient(
      client_id=cid,
      client_secret=csec,
      region=self.settings.region.lower(),
      timeout_sec=10.0,
    )
    return self._blizz_client

  def _fetch_and_store_meta(self, item_ids: list[int]) -> dict[int, dict[str, Any]]:
    client = self._get_blizz_client()
    if client is None or not item_ids:
      return {}
    fetched: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=6) as pool:
      for res in pool.map(client.get_item_metadata, item_ids):
        if res:
          fetched.append(res)
    if fetched:
      self.storage.save_item_meta(fetched)
      # Invalidate swings cache so newly resolved icons/categories appear cleanly
      with self._cache_lock:
        self._swings_cache.clear()
    return {int(e["item_id"]): e for e in fetched}

  def _ensure_item_meta(
    self,
    item_ids: list[int],
    sync_limit: int = 12,
  ) -> dict[int, dict[str, Any]]:
    """Return cached Blizzard item_meta; fetch small batches sync and larger ones in background."""
    unique_ids = list(dict.fromkeys(int(i) for i in item_ids if i))
    if not unique_ids:
      return {}
    meta_map = self.storage.get_item_meta(unique_ids)
    missing = [iid for iid in unique_ids if iid not in meta_map]
    if not missing:
      return meta_map

    sync_batch = missing[:sync_limit]
    async_batch = missing[sync_limit:sync_limit + 60]

    if sync_batch:
      try:
        meta_map.update(self._fetch_and_store_meta(sync_batch))
      except Exception:
        pass

    if async_batch:
      to_run: list[int] = []
      with self._meta_lock:
        for iid in async_batch:
          if iid not in self._meta_inflight:
            self._meta_inflight.add(iid)
            to_run.append(iid)
      if to_run:
        def _bg() -> None:
          try:
            self._fetch_and_store_meta(to_run)
          finally:
            with self._meta_lock:
              for iid in to_run:
                self._meta_inflight.discard(iid)
        threading.Thread(target=_bg, daemon=True).start()

    return meta_map

  @staticmethod
  def _apply_meta(row: dict[str, Any], meta_map: dict[int, dict[str, Any]], lang: str) -> dict[str, Any]:
    meta = meta_map.get(int(row["item_id"]))
    if not meta:
      row.setdefault("icon_url", "")
      row.setdefault("quality", "COMMON")
      row.setdefault("category", "")
      return row
    official_name = meta.get("name_ru") if lang == "ru" else meta.get("name_en")
    if official_name:
      row["name"] = str(official_name)
      if "localized_name" in row:
        row["localized_name"] = str(official_name)
    row["icon_url"] = str(meta.get("icon_url") or "")
    row["quality"] = str(meta.get("quality") or "COMMON")
    row["category"] = str(
      (meta.get("item_class_ru") if lang == "ru" else meta.get("item_class_en")) or ""
    )
    if meta.get("sell_price") is not None:
      row["vendor_price"] = meta["sell_price"]
      row["is_1c_deposit"] = int(meta["sell_price"]) <= 0
    return row

  def _resolve_locales_safe(self, item_ids: list[int], lang: str) -> dict[int, dict[str, Any]]:
    """Fetch locales from SQLite and opportunistically resolve missing names via Wowhead."""
    if not item_ids:
      return {}
    cached = self.storage.get_item_locales(item_ids, lang)
    missing = [iid for iid in item_ids if iid not in cached]
    if missing:
      try:
        localizer = ItemLocalizer(self.storage, lang=lang)
        resolved = localizer.resolve_items(missing[:40])
        cached.update(resolved)
      except Exception:
        pass
    # Fallback to alternate language if still missing (e.g., offline)
    still_missing = [iid for iid in item_ids if iid not in cached]
    if still_missing:
      alt_lang = "en" if lang == "ru" else "ru"
      alt_cached = self.storage.get_item_locales(still_missing, alt_lang)
      for iid, val in alt_cached.items():
        cached.setdefault(iid, val)
    return cached

  def _get_target(self) -> tuple[str, int, int]:
    return (
      self.settings.region.lower(),
      int(self.settings.ruleset_id),
      int(self.settings.house_id),
    )

  def _load_history_cached(
    self,
    since_iso: str | None = None,
  ) -> tuple[list[dict[str, Any]], dict[tuple[int, int], list[dict[str, Any]]], int, str, int]:
    region, ruleset_id, house_id = self._get_target()
    meta = self.storage.get_latest_snapshot_meta(region, ruleset_id, house_id)
    snap_id = int(meta["latest_id"])
    key = (snap_id, since_iso or "")
    with self._cache_lock:
      if key in self._history_cache:
        return (*self._history_cache[key], snap_id)
      loaded = self.storage.load_history(region, ruleset_id, house_id, since_iso=since_iso)
      if len(self._history_cache) > 6:
        self._history_cache.clear()
      self._history_cache[key] = loaded
    return (*loaded, snap_id)

  def get_status(self) -> dict[str, Any]:
    region, ruleset_id, house_id = self._get_target()
    meta = self.storage.get_latest_snapshot_meta(region, ruleset_id, house_id)
    db_size_mb = round(DB_PATH.stat().st_size / (1024 * 1024), 2) if DB_PATH.exists() else 0.0
    db_usage_pct = round(min(100.0, (db_size_mb / MAX_DB_SIZE_MB) * 100.0), 1)

    log_lines: list[str] = []
    if WATCH_LOG_PATH.exists():
      try:
        raw = WATCH_LOG_PATH.read_text(encoding="utf-8", errors="replace").splitlines()
        log_lines = raw[-40:]
      except OSError:
        log_lines = []

    watch_running = False
    try:
      res = subprocess.run(
        ["pgrep", "-f", "cli.py watch"],
        capture_output=True,
        text=True,
        timeout=2,
      )
      watch_running = res.returncode == 0
    except Exception:
      watch_running = False

    watch_minute = self.storage.get_recommended_watch_minute(
      region, ruleset_id, house_id, buffer_minutes=2, fallback=DEFAULT_WATCH_MINUTE
    )
    next_dt, next_sec = compute_next_snapshot_eta(minute=watch_minute)

    return {
      "version": __version__,
      "region": region.upper(),
      "ruleset_id": ruleset_id,
      "house_id": house_id,
      "db_size_mb": db_size_mb,
      "db_limit_mb": MAX_DB_SIZE_MB,
      "db_usage_pct": db_usage_pct,
      "watch_minute": watch_minute,
      "next_snapshot_at": next_dt.isoformat(),
      "next_snapshot_in_sec": next_sec,
      "db_warning": db_size_mb >= MAX_DB_SIZE_MB * 0.85,
      "watch_running": watch_running,
      "watch_log_tail": log_lines,
      **meta,
    }

  def _append_watch_log(self, message: str) -> None:
    """Append a timestamped 24h line to data/watch.log so UI Console & Logs shows all activity."""
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    WATCH_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    try:
      with open(WATCH_LOG_PATH, "a", encoding="utf-8") as fh:
        fh.write(f"[{ts}] {message}\n")
    except OSError:
      pass

  def get_scanner(
    self,
    budget_gold: float = 83.0,
    min_roi: float = 12.0,
    lang: str = "ru",
    since_iso: str | None = None,
    top: int = 30,
  ) -> dict[str, Any]:
    region, ruleset_id, house_id = self._get_target()
    latest_rows, history, hourly_count, latest_ts, snap_id = self._load_history_cached(since_iso=since_iso)
    fee_rate = infer_house_fee(house_id)
    muted_ids = self.storage.get_active_blacklisted_ids()

    opps = analyze_orderbook(
      latest_rows=latest_rows,
      history_by_item=history,
      budget_copper=int(round(budget_gold * 10000)),
      fee_rate=fee_rate,
      min_roi_pct=min_roi,
      commodities_only=True,
      limit=top + len(muted_ids),
    )
    opps = [o for o in opps if o.item_id not in muted_ids][:top]

    peaks = find_sell_peaks(
      latest_rows=latest_rows,
      history_by_item=history,
      limit=20 + len(muted_ids),
    )
    peaks = [p for p in peaks if p.item_id not in muted_ids][:15]

    all_ids = list({o.item_id for o in opps} | {p.item_id for p in peaks})
    locales = self._resolve_locales_safe(all_ids, lang)
    meta_map = self._ensure_item_meta([o.item_id for o in opps], sync_limit=0)
    opps = attach_localization(opps, locales)
    peaks = attach_sell_peak_localization(peaks, locales)

    # Enrich scanner rows with unified troll-filtered stats (p05/Med/p95 + band position + Blizzard media)
    unified_opps: list[dict[str, Any]] = []
    for o in opps:
      raw = asdict(o)
      series = self.storage.get_item_series(
        o.item_id, region, ruleset_id, house_id, limit=336, since_iso=since_iso
      )
      stats = compute_troll_filtered_stats(series)
      row = {
        **raw,
        "name": o.localized_name or f"Item #{o.item_id}",
        "is_1c_deposit": not o.vendor_price or int(o.vendor_price) <= 0,
        "current_min": o.buy_unit,
        "target_price": o.target_sell_unit,
        "min_p05": stats["min_p05"],
        "median_hist": stats["median_hist"],
        "max_p95": stats["max_p95"],
        "range_position_pct": stats["range_position_pct"],
        "zone": stats["zone"],
      }
      unified_opps.append(self._apply_meta(row, meta_map, lang))

    auctionator_str = build_auctionator_import_string("AHFlipperV2", opps)
    return {
      "snapshot_id": snap_id,
      "snapshots_count": hourly_count,
      "latest_ts": latest_ts,
      "budget_gold": budget_gold,
      "fee_rate": fee_rate,
      "muted_count": len(muted_ids),
      "auctionator_string": auctionator_str,
      "opportunities": unified_opps,
      "sell_peaks": [asdict(p) for p in peaks],
    }

  def get_1c_swings(
    self,
    min_daily_vol: int = 100,
    min_roi: float = -100.0,
    lang: str = "ru",
    since_iso: str | None = None,
  ) -> dict[str, Any]:
    region, ruleset_id, house_id = self._get_target()
    meta = self.storage.get_latest_snapshot_meta(region, ruleset_id, house_id)
    snap_id = int(meta["latest_id"])
    muted_ids = self.storage.get_active_blacklisted_ids()
    cache_key = (snap_id, min_daily_vol, round(min_roi, 1), lang, since_iso or "", tuple(sorted(muted_ids)))
    with self._cache_lock:
      cached = self._swings_cache.get(cache_key)
    if cached is None:
      cached = scan_1c_deposit_swings(
        storage=self.storage,
        region=region,
        ruleset_id=ruleset_id,
        house_id=house_id,
        lang=lang,
        blacklisted_ids=muted_ids,
        min_daily_vol=min_daily_vol,
        min_roi=min_roi,
        since_iso=since_iso,
        limit=150,
      )
      for x in cached:
        x["target_price"] = x["median_hist"]
        x["roi_pct"] = x["roi_to_med_pct"]
        x["qty_at_min"] = x["current_qty_at_min"]
      meta_map = self._ensure_item_meta([int(x["item_id"]) for x in cached], sync_limit=0)
      for x in cached:
        self._apply_meta(x, meta_map, lang)
      if lang == "en" and cached:
        # Opportunistically resolve English names for top 30 swings if missing
        top_ids = [int(x["item_id"]) for x in cached[:30] if not x.get("icon_url")]
        if top_ids:
          locs = self._resolve_locales_safe(top_ids, "en")
          for x in cached:
            loc = locs.get(int(x["item_id"]))
            if loc and loc.get("name"):
              x["name"] = str(loc["name"])
      with self._cache_lock:
        if len(self._swings_cache) > 12:
          self._swings_cache.clear()
        self._swings_cache[cache_key] = cached
    return {
      "snapshot_id": snap_id,
      "count": len(cached),
      "items": cached,
    }

  def get_anomalies(
    self,
    budget_gold: float = 83.0,
    lang: str = "ru",
    since_iso: str | None = None,
  ) -> dict[str, Any]:
    region, ruleset_id, house_id = self._get_target()
    meta = self.storage.get_latest_snapshot_meta(region, ruleset_id, house_id)
    snap_id = int(meta["latest_id"])
    muted_ids = self.storage.get_active_blacklisted_ids()
    cache = getattr(self, "_anomalies_cache", None)
    if cache is None:
      cache = {}
      self._anomalies_cache = cache
    cache_key = (snap_id, round(budget_gold, 1), lang, since_iso or "", tuple(sorted(muted_ids)))
    with self._cache_lock:
      cached = cache.get(cache_key)
    if cached is not None:
      return cached

    rows = scan_anomalies(
      storage=self.storage,
      region=region,
      ruleset_id=ruleset_id,
      house_id=house_id,
      budget_copper=int(round(budget_gold * 10000)),
      lang=lang,
      blacklisted_ids=muted_ids,
      since_iso=since_iso,
      limit=80,
    )
    meta_map = self._ensure_item_meta([int(r["item_id"]) for r in rows], sync_limit=0)
    for r in rows:
      self._apply_meta(r, meta_map, lang)
    counts = {"BELOW_VENDOR": 0, "SUPPLY_DRAIN": 0, "AIR_POCKET": 0, "PUMP": 0}
    for r in rows:
      atype = r.get("anomaly_type", "")
      if atype in counts:
        counts[atype] += 1
    result = {
      "snapshot_id": snap_id,
      "count": len(rows),
      "counts": counts,
      "items": rows,
    }
    with self._cache_lock:
      if len(cache) > 8:
        cache.clear()
      cache[cache_key] = result
    return result

  def get_patterns(
    self,
    lang: str = "ru",
    min_daily_vol: int = 150,
    since_iso: str | None = None,
  ) -> dict[str, Any]:
    region, ruleset_id, house_id = self._get_target()
    meta = self.storage.get_latest_snapshot_meta(region, ruleset_id, house_id)
    snap_id = int(meta["latest_id"])
    muted_ids = self.storage.get_active_blacklisted_ids()
    cache = getattr(self, "_patterns_cache", None)
    if cache is None:
      cache = {}
      self._patterns_cache = cache
    cache_key = (snap_id, int(min_daily_vol), lang, since_iso or "", tuple(sorted(muted_ids)))
    with self._cache_lock:
      cached = cache.get(cache_key)
    if cached is not None:
      return cached

    rows = scan_patterns(
      storage=self.storage,
      region=region,
      ruleset_id=ruleset_id,
      house_id=house_id,
      lang=lang,
      blacklisted_ids=muted_ids,
      min_daily_vol=min_daily_vol,
      since_iso=since_iso,
      limit=90,
    )
    meta_map = self._ensure_item_meta([int(r["item_id"]) for r in rows], sync_limit=0)
    for r in rows:
      self._apply_meta(r, meta_map, lang)
    counts = {"INTRADAY": 0, "RESET_CYCLE": 0, "WEEKDAY_PEAK": 0, "BUY_NOW": 0}
    for r in rows:
      pt = r.get("pattern_type", "")
      if pt in counts:
        counts[pt] += 1
      if r.get("buy_now"):
        counts["BUY_NOW"] += 1
    result = {
      "snapshot_id": snap_id,
      "count": len(rows),
      "counts": counts,
      "items": rows,
    }
    with self._cache_lock:
      if len(cache) > 8:
        cache.clear()
      cache[cache_key] = result
    return result

  def search_items_enriched(
    self,
    query: str,
    lang: str = "ru",
    limit: int = 15,
  ) -> list[dict[str, Any]]:
    q = (query or "").strip()
    items = self.storage.search_items(q, lang=lang, limit=limit)
    if not items and lang == "en":
      items = self.storage.search_items(q, lang="ru", limit=limit)

    # Live Blizzard Item Search API fallback when local cache has no matches yet
    if len(q) >= 2 and not q.isdigit() and len(items) == 0:
      client = self._get_blizz_client()
      if client is not None and hasattr(client, "search_items_by_name"):
        try:
          remote = client.search_items_by_name(q, lang=lang, limit=12)
          if remote:
            self.storage.save_item_meta(remote)
            items = self.storage.search_items(q, lang=lang, limit=limit)
            if not items and lang == "en":
              items = self.storage.search_items(q, lang="ru", limit=limit)
        except Exception:
          pass

    meta_map = self._ensure_item_meta([int(x["item_id"]) for x in items], sync_limit=10)
    for x in items:
      self._apply_meta(x, meta_map, lang)
    return items

  def get_catalog_status(self) -> dict[str, Any]:
    region, ruleset_id, house_id = self._get_target()
    cov = self.storage.get_catalog_coverage(region, ruleset_id, house_id)
    return {
      **cov,
      "syncing": bool(getattr(self, "_catalog_syncing", False)),
    }

  def start_catalog_sync(self, batch_limit: int = 1500) -> dict[str, Any]:
    if getattr(self, "_catalog_syncing", False):
      return {"ok": True, "already_running": True, **self.get_catalog_status()}
    client = self._get_blizz_client()
    if client is None:
      return {"ok": False, "error": "Blizzard API credentials not configured"}

    region, ruleset_id, house_id = self._get_target()
    missing_ids = self.storage.get_uncached_orderbook_item_ids(
      region, ruleset_id, house_id, limit=batch_limit
    )
    if not missing_ids:
      return {"ok": True, "queued": 0, **self.get_catalog_status()}

    self._catalog_syncing = True

    def _run() -> None:
      try:
        chunk_size = 24
        for idx in range(0, len(missing_ids), chunk_size):
          chunk = missing_ids[idx : idx + chunk_size]
          fetched: list[dict[str, Any]] = []
          with ThreadPoolExecutor(max_workers=8) as pool:
            for meta in pool.map(client.get_item_metadata, chunk):
              if meta:
                fetched.append(meta)
          if fetched:
            self.storage.save_item_meta(fetched)
      finally:
        self._catalog_syncing = False

    threading.Thread(target=_run, daemon=True).start()
    return {"ok": True, "queued": len(missing_ids), **self.get_catalog_status()}

  def get_watchlist_enriched(self, lang: str = "ru", since_iso: str | None = None) -> dict[str, Any]:
    region, ruleset_id, house_id = self._get_target()
    entries = self.storage.list_watchlist()
    item_ids = [int(e["item_id"]) for e in entries]
    locales = self._resolve_locales_safe(item_ids, lang)
    meta_map = self._ensure_item_meta(item_ids, sync_limit=0)
    muted_ids = self.storage.get_active_blacklisted_ids()

    enriched: list[dict[str, Any]] = []
    for e in entries:
      iid = int(e["item_id"])
      loc = locales.get(iid, {})
      series = self.storage.get_item_series(
        iid, region, ruleset_id, house_id, limit=336, since_iso=since_iso
      )
      stats = compute_troll_filtered_stats(series)
      target_buy = e["target_buy"]
      target_sell = e["target_sell"]
      cur_min = stats["current_min"]

      buy_hit = bool(target_buy and cur_min > 0 and cur_min <= int(target_buy))
      sell_hit = bool(target_sell and cur_min > 0 and cur_min >= int(target_sell))
      v_price = loc.get("vendor_price")

      row = {
        "item_id": iid,
        "name": str(loc.get("name") or f"Item #{iid}"),
        "vendor_price": v_price,
        "is_1c_deposit": not v_price or int(v_price) <= 0,
        "is_muted": iid in muted_ids,
        "tag": e["tag"],
        "target_buy": target_buy,
        "target_sell": target_sell,
        "target_price": int(target_sell) if target_sell else stats["median_hist"],
        "roi_pct": stats["roi_to_med_pct"],
        "qty_at_min": stats["current_qty_at_min"],
        "notes": e["notes"],
        "buy_hit": buy_hit,
        "sell_hit": sell_hit,
        **stats,
      }
      enriched.append(self._apply_meta(row, meta_map, lang))
    return {"count": len(enriched), "items": enriched}

  def get_item_inspector(
    self,
    item_id: int,
    lang: str = "ru",
    limit: int = 240,
    qty: int = 100,
    buy_price: int | None = None,
    since_iso: str | None = None,
  ) -> dict[str, Any]:
    region, ruleset_id, house_id = self._get_target()
    series = self.storage.get_item_series(
      item_id, region, ruleset_id, house_id, limit=limit, since_iso=since_iso
    )
    stats = compute_troll_filtered_stats(series)
    heatmap = compute_heatmap(series, utc_offset_hours=2)
    locales = self._resolve_locales_safe([item_id], lang)
    meta_map = self._ensure_item_meta([item_id], sync_limit=1)
    loc = locales.get(item_id, {})
    meta = meta_map.get(item_id) or {}
    v_price = meta.get("sell_price") if meta.get("sell_price") is not None else loc.get("vendor_price")

    effective_buy = buy_price if (buy_price and buy_price > 0) else max(1, stats["current_min"] or stats["min_p05"])
    ladder = compute_auto_ladder(
      qty=qty,
      buy_price=effective_buy,
      stats=stats,
      vendor_price=v_price,
      fee_rate=infer_house_fee(house_id),
    )

    watched = {int(w["item_id"]): w for w in self.storage.list_watchlist()}
    muted = self.storage.get_active_blacklisted_ids()

    my_position: dict[str, Any] | None = None
    try:
      pf = self.get_portfolio(lang=lang)
      pos = next((p for p in pf.get("positions", []) if int(p["item_id"]) == int(item_id)), None)
      item_trades = self.storage.list_item_trades(item_id, limit=100)
      bought_qty = sum(int(tr["qty"]) for tr in item_trades if tr.get("side") == "buy")
      if pos or item_trades:
        pos = pos or {}
        avg_buy = int(pos.get("avg_buy_unit") or 0)
        if avg_buy <= 0 and bought_qty > 0:
          tot_c = sum(int(tr["qty"]) * int(tr["unit_price"]) for tr in item_trades if tr.get("side") == "buy")
          avg_buy = int(round(tot_c / bought_qty))
        my_position = {
          "qty_ah": int(pos.get("qty_ah") or 0),
          "qty_bags": int(pos.get("qty_bags") or 0),
          "qty_bank": int(pos.get("qty_bank") or 0),
          "qty_mail": int(pos.get("qty_mail") or 0),
          "total_qty": int(pos.get("total_qty") or 0),
          "bought_qty": bought_qty if bought_qty > 0 else int(pos.get("total_qty") or 0),
          "avg_buy_unit": avg_buy,
          "breakeven_unit": int(pos.get("breakeven_unit") or (int(-(-avg_buy // 0.95)) if avg_buy > 0 else 0)),
          "my_ah_min_unit": int(pos.get("my_ah_min_unit") or 0),
          "is_undercut": bool(pos.get("is_undercut")),
          "undercut_diff_copper": int(pos.get("undercut_diff_copper") or 0),
          "trades": item_trades,
        }
    except Exception:
      my_position = None

    official_name = (meta.get("name_ru") if lang == "ru" else meta.get("name_en")) or loc.get("name")
    return {
      "item_id": item_id,
      "name": str(official_name or f"Item #{item_id}"),
      "icon_url": str(meta.get("icon_url") or ""),
      "quality": str(meta.get("quality") or "COMMON"),
      "category": str((meta.get("item_class_ru") if lang == "ru" else meta.get("item_class_en")) or ""),
      "vendor_price": v_price,
      "is_1c_deposit": not v_price or int(v_price) <= 0,
      "in_watchlist": item_id in watched,
      "watchlist_entry": watched.get(item_id),
      "is_muted": item_id in muted,
      "my_position": my_position,
      "stats": stats,
      "regime": classify_regime(series),
      "heatmap": heatmap,
      "ladder": ladder,
      "demand_flow": compute_demand_flow(series),
      "series": series,
    }

  def get_blacklist_enriched(self, lang: str = "ru") -> dict[str, Any]:
    rows = self.storage.list_blacklist(active_only=True)
    ids = [int(r["item_id"]) for r in rows]
    locales = self._resolve_locales_safe(ids, lang)
    items = [
      {
        **r,
        "name": str(locales.get(int(r["item_id"]), {}).get("name") or f"Item #{r['item_id']}"),
      }
      for r in rows
    ]
    return {"count": len(items), "items": items, "presets": EVENT_PRESETS}

  def get_portfolio(self, lang: str = "ru") -> dict[str, Any]:
    region, ruleset_id, house_id = self._get_target()
    wow_dir = self.storage.get_setting("wow_dir", DEFAULT_WOW_DIR)
    goal_raw = self.storage.get_setting("goal_copper", str(DEFAULT_GOAL_COPPER))
    try:
      goal_copper = max(10_000, int(goal_raw))
    except ValueError:
      goal_copper = DEFAULT_GOAL_COPPER

    addon_dir = Path(wow_dir).expanduser() / "Interface" / "AddOns" / "AHFlipperSync"
    addon_installed = addon_dir.exists()
    sv_path = discover_saved_variables(wow_dir)
    addon_db: dict[str, Any] | None = None
    parse_error = ""

    if sv_path and sv_path.exists():
      try:
        raw = sv_path.read_text(encoding="utf-8", errors="ignore")
        parsed = parse_lua_saved_variables(raw)
        addon_db = parsed.get("AHFlipperSyncDB") if isinstance(parsed, dict) else None
      except Exception as exc:
        parse_error = str(exc)

    summary_data = build_portfolio_summary(
      storage=self.storage,
      addon_db=addon_db,
      region=region,
      ruleset_id=ruleset_id,
      house_id=house_id,
      lang=lang,
      goal_copper=goal_copper,
    )

    pos_ids = [int(p["item_id"]) for p in summary_data["positions"]]
    if pos_ids:
      meta_map = self._ensure_item_meta(pos_ids, sync_limit=0)
      for p in summary_data["positions"]:
        self._apply_meta(p, meta_map, lang)

    return {
      "wow_dir": wow_dir,
      "addon_installed": addon_installed,
      "has_saved_vars": bool(sv_path and sv_path.exists()),
      "saved_vars_path": str(sv_path) if sv_path else "",
      "parse_error": parse_error,
      **summary_data,
    }

  def set_cost_basis(self, item_id: int, avg_buy_unit: int, note: str = "") -> dict[str, Any]:
    self.storage.set_cost_basis(item_id, avg_buy_unit, note)
    return {"ok": True, "item_id": int(item_id), "avg_buy_unit": int(avg_buy_unit)}

  def update_portfolio_settings(
    self,
    wow_dir: str | None = None,
    goal_copper: int | None = None,
  ) -> dict[str, Any]:
    if wow_dir is not None and str(wow_dir).strip():
      self.storage.set_setting("wow_dir", str(wow_dir).strip())
    if goal_copper is not None:
      self.storage.set_setting("goal_copper", str(max(10_000, int(goal_copper))))
    return {
      "ok": True,
      "wow_dir": self.storage.get_setting("wow_dir", DEFAULT_WOW_DIR),
      "goal_copper": int(self.storage.get_setting("goal_copper", str(DEFAULT_GOAL_COPPER))),
    }

  def install_addon(self, wow_dir: str | None = None) -> dict[str, Any]:
    target = (wow_dir or "").strip() or self.storage.get_setting("wow_dir", DEFAULT_WOW_DIR)
    if wow_dir and wow_dir.strip():
      self.storage.set_setting("wow_dir", wow_dir.strip())
    return install_wow_addon(target)

  def get_logs(self, tail: int = 150) -> dict[str, Any]:
    lines: list[str] = []
    if WATCH_LOG_PATH.exists():
      try:
        raw = WATCH_LOG_PATH.read_text(encoding="utf-8", errors="replace").splitlines()
        lines = [ln for ln in raw if ln.strip()][-max(1, int(tail)) :]
      except OSError:
        lines = []
    return {
      "lines": lines,
      "log_path": str(WATCH_LOG_PATH),
    }

  def clear_logs(self) -> dict[str, Any]:
    try:
      WATCH_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
      WATCH_LOG_PATH.write_text("", encoding="utf-8")
      return {"ok": True}
    except OSError as exc:
      return {"ok": False, "error": str(exc)}

  def check_app_update(self, force: bool = False) -> dict[str, Any]:
    with self._update_lock:
      now = time.monotonic()
      if not force and self._update_cache is not None:
        cached_at, cached_res = self._update_cache
        if now - cached_at < 60.0:
          return cached_res
      res = check_for_updates(ROOT_DIR, fetch=True)
      self._update_cache = (now, res)
      return res

  def apply_app_update(self) -> dict[str, Any]:
    with self._update_lock:
      res = apply_update(ROOT_DIR, log_fn=self._append_watch_log)
      self._update_cache = None
      return res

  def set_notifications_enabled(self, enabled: bool) -> dict[str, Any]:
    self.storage.set_setting("notifications_enabled", "1" if enabled else "0")
    return {"ok": True, "notifications_enabled": bool(enabled)}

  def test_telegram(self) -> dict[str, Any]:
    cfg = load_telegram_config(ROOT_DIR)
    token = cfg["token"]
    chat_id = cfg["chat_id"]
    if not token:
      return {"ok": False, "error": "TELEGRAM_BOT_TOKEN not set in .env"}
    if not chat_id:
      try:
        updates = _tg_request(token, "getUpdates", {"timeout": 1}, timeout=8)
        chat_id = extract_chat_id_from_updates(updates)
        if chat_id:
          save_telegram_chat_id(ROOT_DIR, chat_id)
      except Exception as exc:
        return {"ok": False, "error": f"Telegram API error: {exc}"}
    if not chat_id:
      return {
        "ok": False,
        "error": "Нажми /start в своём Telegram-боте и попробуй снова",
      }
    ok = send_telegram_message(
      token,
      chat_id,
      "<b>AH Flipper v5.0 подключён!</b>\nНапиши /superbuy, /buy, /lots или /status.",
    )
    return {"ok": ok, "chat_id": chat_id, "error": "" if ok else "Failed to send message"}

  def get_actions(self, lang: str = "ru", since_iso: str | None = None) -> dict[str, Any]:
    """Unified 'What to do now' decision payload: cash-sized buys, lot actions, mail, win-rates."""
    region, ruleset_id, house_id = self._get_target()
    latest = self.storage.get_latest_snapshot_meta(region, ruleset_id, house_id)
    snap_id = int((latest or {}).get("id") or 0)
    fetched_at = str((latest or {}).get("fetched_at") or datetime.now(timezone.utc).isoformat())

    portfolio = self.get_portfolio(lang=lang)
    last_sync_ts = int(portfolio.get("last_sync_ts") or 0)
    cache_key = (snap_id, last_sync_ts, lang, since_iso or "")
    with self._cache_lock:
      if cache_key in self._actions_cache:
        return self._actions_cache[cache_key]

    summary = portfolio.get("summary") or {}
    cash_copper = int(summary.get("cash_copper") or 0)
    cash_gold = max(10.0, cash_copper / 10_000.0) if cash_copper > 0 else 50.0

    # Merge signals from Scanner, 1c Swings, and Patterns
    raw_candidates: list[dict[str, Any]] = []
    try:
      sc = self.get_scanner(budget_gold=cash_gold, min_roi=12.0, lang=lang, since_iso=since_iso, top=35)
      for op in sc.get("opportunities") or []:
        raw_candidates.append(
          {
            "item_id": int(op["item_id"]),
            "name": op.get("name"),
            "icon_url": op.get("icon_url"),
            "quality": op.get("quality"),
            "category": op.get("category"),
            "vendor_price": op.get("vendor_price"),
            "is_1c_deposit": op.get("is_1c_deposit"),
            "strategy": "scanner",
            "buy_unit": int(op.get("buy_unit") or 0),
            "sell_unit": int(op.get("target_sell_unit") or 0),
            "est_daily_vol": float(op.get("est_daily_vol") or 100.0),
            "regime": "RANGE",
            "confidence": op.get("confidence") or "MEDIUM",
            "sell_window": "19-23",
            "comment": op.get("reason") or "",
            "score": float(op.get("roi_pct") or 0.0) * 1.2 + (20.0 if op.get("confidence") == "HIGH" else 0.0),
          }
        )
    except Exception:
      pass

    try:
      sw = self.get_1c_swings(min_daily_vol=150, min_roi=20.0, lang=lang, since_iso=since_iso)
      for it in (sw.get("items") or [])[:15]:
        raw_candidates.append(
          {
            "item_id": int(it["item_id"]),
            "name": it.get("name"),
            "icon_url": it.get("icon_url"),
            "quality": it.get("quality"),
            "category": it.get("category"),
            "vendor_price": it.get("vendor_price"),
            "is_1c_deposit": True,
            "strategy": "swings",
            "buy_unit": int(it.get("current_min") or 0),
            "sell_unit": int(it.get("median_hist") or 0),
            "est_daily_vol": float(it.get("est_daily_vol") or 100.0),
            "regime": it.get("regime") or "RANGE",
            "confidence": "HIGH" if float(it.get("roi_to_med_pct") or 0) >= 35 else "MEDIUM",
            "sell_window": "6-24h",
            "comment": "Залог 1c · возврат к медиане" if lang == "ru" else "1c deposit · mean reversion",
            "score": float(it.get("score") or 0.0) * 0.25,
          }
        )
    except Exception:
      pass

    try:
      pt = self.get_patterns(lang=lang, min_vol=150, since_iso=since_iso)
      for p_item in (pt.get("items") or [])[:15]:
        if not p_item.get("buy_now"):
          continue
        raw_candidates.append(
          {
            "item_id": int(p_item["item_id"]),
            "name": p_item.get("name"),
            "icon_url": p_item.get("icon_url"),
            "quality": p_item.get("quality"),
            "category": p_item.get("category"),
            "vendor_price": p_item.get("vendor_price"),
            "is_1c_deposit": p_item.get("is_1c_deposit"),
            "strategy": "patterns",
            "buy_unit": int(p_item.get("current_min") or 0),
            "sell_unit": int(p_item.get("typical_sell") or 0),
            "est_daily_vol": float(p_item.get("est_daily_vol") or 100.0),
            "regime": "RANGE",
            "confidence": "HIGH" if float(p_item.get("win_rate_pct") or 0) >= 70 else "MEDIUM",
            "sell_window": str(p_item.get("sell_window") or "20-23"),
            "comment": f"{p_item.get('pattern_type')} · WR {p_item.get('win_rate_pct')}%",
            "score": float(p_item.get("score") or 0.0) * 0.6,
          }
        )
    except Exception:
      pass

    # Verify exact 7-14d regime for top candidates
    checked_candidates: list[dict[str, Any]] = []
    seen_reg: dict[int, str] = {}
    for c in raw_candidates:
      iid = int(c["item_id"])
      if iid not in seen_reg:
        ser = self.storage.get_item_series(iid, region, ruleset_id, house_id, limit=336, since_iso=since_iso)
        seen_reg[iid] = classify_regime(ser)["regime"] if ser else "RANGE"
      c["regime"] = seen_reg[iid]
      checked_candidates.append(c)

    positions = portfolio.get("positions") or []
    held_ah_ids = {int(p["item_id"]) for p in positions if int(p.get("qty_ah") or 0) > 0}
    buy_actions = build_buy_actions(
      checked_candidates,
      cash_copper=cash_copper,
      max_bankroll_share=0.22,
      limit=12,
      held_item_ids=held_ah_ids,
    )

    # Log top buy actions into Signal Journal and evaluate mature signals
    if snap_id > 0 and buy_actions:
      try:
        self.storage.log_signals(snap_id, fetched_at, buy_actions[:8], max_rows=5000)
        self.storage.evaluate_signal_outcomes(region=region, ruleset_id=ruleset_id, house_id=house_id)
      except Exception:
        pass
    win_rates = self.storage.get_strategy_win_rates(days=7)

    # Build per-lot actions for active AH positions
    lot_regimes: dict[int, str] = {}
    lot_windows: dict[int, str] = {}
    for pos in positions:
      if int(pos.get("qty_ah") or 0) <= 0:
        continue
      iid = int(pos["item_id"])
      ser = self.storage.get_item_series(iid, region, ruleset_id, house_id, limit=336, since_iso=since_iso)
      lot_regimes[iid] = classify_regime(ser)["regime"] if ser else "RANGE"
      hm = compute_heatmap(ser, utc_offset_hours=2) if ser else {}
      bw = (hm.get("best_sell_window") or {}).get("window")
      if bw:
        lot_windows[iid] = str(bw)

    my_lots = build_my_lots_actions(positions, regimes_by_id=lot_regimes, sell_windows_by_id=lot_windows, lang=lang)
    mail_items = [
      {
        "item_id": int(p["item_id"]),
        "name": p.get("name"),
        "icon_url": p.get("icon_url"),
        "qty_mail": int(p.get("qty_mail") or 0),
        "market_min_unit": int(p.get("market_min_unit") or 0),
        "market_value_copper": int(p.get("qty_mail") or 0) * int(p.get("market_min_unit") or 0),
      }
      for p in positions
      if int(p.get("qty_mail") or 0) > 0
    ]

    now_ts = int(time.time())
    addon_stale_hours = round((now_ts - last_sync_ts) / 3600.0, 1) if last_sync_ts > 0 else None
    notif_enabled = self.storage.get_setting("notifications_enabled", "0") == "1"

    if notif_enabled:
      try:
        favs = (self.get_watchlist_enriched(lang=lang, since_iso=since_iso).get("items") or [])
        alerts = evaluate_notifications(portfolio, favs, self._notify_last_sent, now_ts=now_ts)
        tg_cfg = load_telegram_config(ROOT_DIR)
        for al in alerts[:3]:
          sent_mac = send_macos_notification(al["title"], al["message"])
          sent_tg = False
          if tg_cfg["token"] and tg_cfg["chat_id"]:
            sent_tg = send_telegram_message(
              tg_cfg["token"],
              tg_cfg["chat_id"],
              f"<b>{al['title']}</b>\n{al['message']}",
            )
          if sent_mac or sent_tg:
            self._notify_last_sent[al["key"]] = now_ts
      except Exception:
        pass

    tg_cfg_now = load_telegram_config(ROOT_DIR)
    result = {
      "snapshot_id": snap_id,
      "fetched_at": fetched_at,
      "summary": summary,
      "last_sync_ts": last_sync_ts,
      "addon_stale_hours": addon_stale_hours,
      "notifications_enabled": notif_enabled,
      "telegram_configured": bool(tg_cfg_now["token"]),
      "telegram_linked": bool(tg_cfg_now["token"] and tg_cfg_now["chat_id"]),
      "win_rates": win_rates,
      "buy": buy_actions,
      "my_lots": my_lots,
      "mail": mail_items,
    }
    with self._cache_lock:
      self._actions_cache.clear()
      self._actions_cache[cache_key] = result
    return result

  def launch_watch_console(self, minute: int = 4, background: bool = False) -> dict[str, Any]:
    """Launch cli.py watch either as a detached background daemon (live in-app logs) or in macOS Terminal."""
    if self.get_status().get("watch_running"):
      return {"ok": True, "already_running": True, "message": "cli.py watch is already running"}
    if background:
      WATCH_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
      self._append_watch_log(f"[Desktop] Watch console STARTED (background, minute :{int(minute):02d})")
      cmd_list = [sys.executable, "-u", "cli.py", "watch", "--analyze", "--minute", str(int(minute))]
      try:
        with WATCH_LOG_PATH.open("a", encoding="utf-8") as log_fh:
          proc = subprocess.Popen(
            cmd_list,
            cwd=str(ROOT_DIR),
            stdin=subprocess.DEVNULL,
            stdout=log_fh,
            stderr=subprocess.STDOUT,
            start_new_session=True,
          )
        return {
          "ok": True,
          "pid": int(proc.pid),
          "background": True,
          "message": "Started detached cli.py watch (live logs streaming in-app)",
        }
      except Exception as exc:
        return {"ok": False, "error": str(exc)}
    cmd = f"cd '{ROOT_DIR}' && python3 -u cli.py watch --analyze --minute {int(minute)}"
    runner = ROOT_DIR / "data" / "run_watch.command"
    runner.parent.mkdir(parents=True, exist_ok=True)
    runner.write_text(f"#!/usr/bin/env bash\n{cmd}\n", encoding="utf-8")
    runner.chmod(0o755)
    try:
      subprocess.run(["open", "-a", "Terminal", str(runner)], check=True, capture_output=True, text=True, timeout=5)
      self._append_watch_log(f"[Desktop] Watch console STARTED (minute :{int(minute):02d})")
      return {"ok": True, "command": cmd, "message": "Launched Terminal.app with cli.py watch"}
    except Exception as exc:
      return {"ok": False, "command": cmd, "error": str(exc)}

  def stop_watch_console(self) -> dict[str, Any]:
    """Stop any running foreground cli.py watch process cleanly via SIGTERM."""
    try:
      subprocess.run(["pkill", "-TERM", "-f", "cli.py watch"], capture_output=True, text=True, timeout=5)
      self._append_watch_log("[Desktop] Watch console STOPPED")
      return {"ok": True, "message": "Stopped cli.py watch"}
    except Exception as exc:
      return {"ok": False, "error": str(exc)}

  def trigger_collect_now(self, source: str = "Manual") -> dict[str, Any]:
    """Run one-shot cli.py collect with file lock to avoid clashing with watch."""
    LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(LOCK_PATH, "w", encoding="utf-8") as lock_file:
      try:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
      except BlockingIOError:
        return {"ok": False, "error": "Another collect process is already running."}
      try:
        if source == "Manual":
          self._append_watch_log("[Desktop Collect Now] Running one-shot collect...")
        proc = subprocess.run(
          [sys.executable, str(ROOT_DIR / "cli.py"), "collect"],
          cwd=str(ROOT_DIR),
          capture_output=True,
          text=True,
          timeout=60,
        )
        if source == "Manual":
          summary = (proc.stdout.strip().splitlines()[-1] if proc.stdout.strip() else "done")
          self._append_watch_log(f"[Desktop Collect Now] {summary}")
        return {
          "ok": proc.returncode == 0,
          "stdout": proc.stdout[-1000:],
          "stderr": proc.stderr[-1000:],
        }
      except Exception as exc:
        return {"ok": False, "error": str(exc)}
      finally:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)


SERVICE = FlipperService()
SERVER_INSTANCE: ThreadingHTTPServer | None = None
SERVER_HOST = "127.0.0.1"
SERVER_PORT = 8741
RESTART_REQUESTED = False


def schedule_app_shutdown(delay_sec: float = 0.2) -> None:
  """Shut down only the desktop API server (never touches cli.py watch)."""
  global RESTART_REQUESTED
  RESTART_REQUESTED = False

  def _stop() -> None:
    time.sleep(delay_sec)
    if SERVER_INSTANCE is not None:
      try:
        SERVER_INSTANCE.shutdown()
      except Exception:
        pass
    else:
      os._exit(0)

  threading.Thread(target=_stop, daemon=True).start()


def schedule_app_restart(delay_sec: float = 0.2) -> None:
  """Trigger clean in-place os.execv restart from main thread (same PID, never touches cli.py watch)."""
  global RESTART_REQUESTED
  RESTART_REQUESTED = True

  def _stop_for_exec() -> None:
    time.sleep(delay_sec)
    if SERVER_INSTANCE is not None:
      try:
        SERVER_INSTANCE.shutdown()
      except Exception:
        pass

  threading.Thread(target=_stop_for_exec, daemon=True).start()


class FlipperHTTPHandler(BaseHTTPRequestHandler):
  """REST + SSE + Static File HTTP handler."""

  protocol_version = "HTTP/1.1"

  def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
    return

  def _send_cors_headers(self) -> None:
    self.send_header("Access-Control-Allow-Origin", "*")
    self.send_header("Access-Control-Allow-Methods", "GET, POST, DELETE, OPTIONS")
    self.send_header("Access-Control-Allow-Headers", "Content-Type")

  def _send_json(self, payload: Any, status: int = 200) -> None:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    self.send_response(status)
    self._send_cors_headers()
    self.send_header("Cache-Control", "no-store")
    self.send_header("Content-Type", "application/json; charset=utf-8")
    self.send_header("Content-Length", str(len(body)))
    self.end_headers()
    self.wfile.write(body)

  def _read_json(self) -> dict[str, Any]:
    length = int(self.headers.get("Content-Length", "0") or "0")
    if length <= 0:
      return {}
    raw = self.rfile.read(length)
    return json.loads(raw.decode("utf-8"))

  def do_OPTIONS(self) -> None:
    self.send_response(HTTPStatus.NO_CONTENT)
    self._send_cors_headers()
    self.send_header("Content-Length", "0")
    self.end_headers()

  def do_GET(self) -> None:
    parsed = urlparse(self.path)
    path = parsed.path
    qs = parse_qs(parsed.query)

    def q_str(key: str, default: str) -> str:
      return qs.get(key, [default])[0]

    def q_int(key: str, default: int) -> int:
      try:
        return int(qs.get(key, [str(default)])[0])
      except ValueError:
        return default

    def q_float(key: str, default: float) -> float:
      try:
        return float(qs.get(key, [str(default)])[0])
      except ValueError:
        return default

    try:
      if path == "/api/health":
        self._send_json({"ok": True, "version": __version__})
        return
      if path == "/api/status":
        self._send_json(SERVICE.get_status())
        return
      if path == "/api/scanner":
        since = q_str("since", "") or None
        self._send_json(
          SERVICE.get_scanner(
            budget_gold=q_float("budget", 83.0),
            min_roi=q_float("min_roi", 12.0),
            lang=q_str("lang", "ru"),
            since_iso=since,
            top=q_int("top", 30),
          )
        )
        return
      if path == "/api/swings":
        since = q_str("since", "") or None
        self._send_json(
          SERVICE.get_1c_swings(
            min_daily_vol=q_int("min_vol", 100),
            min_roi=q_float("min_roi", -100.0),
            lang=q_str("lang", "ru"),
            since_iso=since,
          )
        )
        return
      if path == "/api/anomalies":
        since = q_str("since", "") or None
        self._send_json(
          SERVICE.get_anomalies(
            budget_gold=q_float("budget", 83.0),
            lang=q_str("lang", "ru"),
            since_iso=since,
          )
        )
        return
      if path == "/api/patterns":
        since = q_str("since", "") or None
        self._send_json(
          SERVICE.get_patterns(
            lang=q_str("lang", "ru"),
            min_daily_vol=q_int("min_vol", 150),
            since_iso=since,
          )
        )
        return
      if path == "/api/watchlist":
        since = q_str("since", "") or None
        self._send_json(SERVICE.get_watchlist_enriched(lang=q_str("lang", "ru"), since_iso=since))
        return
      if path == "/api/portfolio":
        self._send_json(SERVICE.get_portfolio(lang=q_str("lang", "ru")))
        return
      if path == "/api/blacklist":
        self._send_json(SERVICE.get_blacklist_enriched(lang=q_str("lang", "ru")))
        return
      if path == "/api/search":
        q = q_str("q", "")
        lang = q_str("lang", "ru")
        items = SERVICE.search_items_enriched(q, lang=lang, limit=15)
        self._send_json({"items": items})
        return
      if path == "/api/catalog/status":
        self._send_json(SERVICE.get_catalog_status())
        return
      if path.startswith("/api/item/"):
        item_id = int(path.split("/api/item/")[1].split("/")[0])
        bp_raw = qs.get("buy_price", [""])[0]
        bp = int(bp_raw) if bp_raw.isdigit() else None
        since = q_str("since", "") or None
        self._send_json(
          SERVICE.get_item_inspector(
            item_id=item_id,
            lang=q_str("lang", "ru"),
            limit=q_int("limit", 240),
            qty=q_int("qty", 100),
            buy_price=bp,
            since_iso=since,
          )
        )
        return
      if path == "/api/events":
        self._handle_sse()
        return
      if path == "/api/logs":
        self._send_json(SERVICE.get_logs(tail=q_int("tail", 150)))
        return
      if path == "/api/logs/stream":
        self._handle_logs_sse()
        return
      if path == "/api/app/update/check":
        force = q_str("force", "0") in ("1", "true", "yes")
        self._send_json(SERVICE.check_app_update(force=force))
        return
      if path == "/api/actions":
        since = q_str("since", "") or None
        self._send_json(SERVICE.get_actions(lang=q_str("lang", "ru"), since_iso=since))
        return

      # Serve built static frontend if present
      self._serve_static(path)
    except Exception as exc:
      self._send_json({"error": str(exc)}, status=500)

  def do_POST(self) -> None:
    parsed = urlparse(self.path)
    path = parsed.path
    try:
      data = self._read_json()
      if path == "/api/watchlist":
        SERVICE.storage.upsert_watchlist(
          item_id=int(data["item_id"]),
          tag=str(data.get("tag") or "trading"),
          target_buy=int(data["target_buy"]) if data.get("target_buy") not in (None, "") else None,
          target_sell=int(data["target_sell"]) if data.get("target_sell") not in (None, "") else None,
          notes=str(data.get("notes") or ""),
        )
        self._send_json({"ok": True})
        return
      if path == "/api/blacklist":
        hours = data.get("hours")
        expires_at = None
        if hours is not None and str(hours) != "":
          expires_at = (datetime.now(timezone.utc) + timedelta(hours=float(hours))).isoformat()
        SERVICE.storage.add_blacklist(
          item_id=int(data["item_id"]),
          reason=str(data.get("reason") or "Muted via Event Guard"),
          event_tag=str(data.get("event_tag") or "manual"),
          expires_at=expires_at,
        )
        self._send_json({"ok": True})
        return
      if path == "/api/blacklist/preset":
        preset_key = str(data.get("preset") or "")
        preset = EVENT_PRESETS.get(preset_key)
        if not preset:
          self._send_json({"error": f"Unknown preset: {preset_key}"}, status=400)
          return
        hours = float(data.get("hours") or preset["default_hours"])
        expires_at = (datetime.now(timezone.utc) + timedelta(hours=hours)).isoformat()
        for item in preset["items"]:
          SERVICE.storage.add_blacklist(
            item_id=int(item["item_id"]),
            reason=str(preset["reason"]),
            event_tag=preset_key,
            expires_at=expires_at,
          )
        self._send_json({"ok": True, "muted_items": len(preset["items"]), "expires_at": expires_at})
        return
      if path == "/api/console/launch-watch":
        minute = int(data.get("minute") or 4)
        bg = bool(data.get("background", False))
        self._send_json(SERVICE.launch_watch_console(minute=minute, background=bg))
        return
      if path == "/api/console/stop-watch":
        self._send_json(SERVICE.stop_watch_console())
        return
      if path == "/api/logs/clear":
        self._send_json(SERVICE.clear_logs())
        return
      if path == "/api/app/shutdown":
        self._send_json({"ok": True, "message": "Desktop app shutting down (console watch untouched)."})
        schedule_app_shutdown()
        return
      if path == "/api/app/restart":
        self._send_json({"ok": True, "message": "Desktop app restarting (console watch untouched)."})
        schedule_app_restart()
        return
      if path == "/api/app/update/apply":
        res = SERVICE.apply_app_update()
        self._send_json(res)
        if res.get("ok") and res.get("restarting"):
          schedule_app_restart()
        return
      if path == "/api/app/notifications":
        self._send_json(SERVICE.set_notifications_enabled(bool(data.get("enabled"))))
        return
      if path == "/api/app/telegram/test":
        self._send_json(SERVICE.test_telegram())
        return
      if path == "/api/collect":
        self._send_json(SERVICE.trigger_collect_now())
        return
      if path == "/api/portfolio/cost-basis":
        self._send_json(
          SERVICE.set_cost_basis(
            item_id=int(data["item_id"]),
            avg_buy_unit=int(data.get("avg_buy_unit") or 0),
            note=str(data.get("note") or ""),
          )
        )
        return
      if path == "/api/portfolio/settings":
        self._send_json(
          SERVICE.update_portfolio_settings(
            wow_dir=data.get("wow_dir"),
            goal_copper=int(data["goal_copper"]) if data.get("goal_copper") is not None else None,
          )
        )
        return
      if path == "/api/portfolio/install-addon":
        self._send_json(SERVICE.install_addon(wow_dir=data.get("wow_dir")))
        return
      if path == "/api/catalog/sync":
        self._send_json(SERVICE.start_catalog_sync())
        return
      self._send_json({"error": "Not found"}, status=404)
    except Exception as exc:
      self._send_json({"error": str(exc)}, status=500)

  def do_DELETE(self) -> None:
    parsed = urlparse(self.path)
    path = parsed.path
    try:
      if path.startswith("/api/watchlist/"):
        item_id = int(path.split("/api/watchlist/")[1])
        SERVICE.storage.remove_watchlist(item_id)
        self._send_json({"ok": True})
        return
      if path.startswith("/api/blacklist/"):
        item_id = int(path.split("/api/blacklist/")[1])
        SERVICE.storage.remove_blacklist(item_id)
        self._send_json({"ok": True})
        return
      self._send_json({"error": "Not found"}, status=404)
    except Exception as exc:
      self._send_json({"error": str(exc)}, status=500)

  def _handle_sse(self) -> None:
    self.send_response(200)
    self._send_cors_headers()
    self.send_header("Content-Type", "text/event-stream")
    self.send_header("Cache-Control", "no-cache")
    self.send_header("Connection", "keep-alive")
    self.end_headers()

    last_sig: tuple[int, bool, int] | None = None
    try:
      while True:
        status = SERVICE.get_status()
        sig = (
          int(status.get("latest_id") or 0),
          bool(status.get("watch_running")),
          len(status.get("watch_log_tail") or []),
        )
        if sig != last_sig:
          last_sig = sig
          msg = f"event: snapshot\ndata: {json.dumps(status, ensure_ascii=False)}\n\n"
          self.wfile.write(msg.encode("utf-8"))
          self.wfile.flush()
        else:
          self.wfile.write(b": heartbeat\n\n")
          self.wfile.flush()
        time.sleep(3)
    except (BrokenPipeError, ConnectionResetError, OSError):
      return

  def _handle_logs_sse(self) -> None:
    self.send_response(200)
    self._send_cors_headers()
    self.send_header("Content-Type", "text/event-stream")
    self.send_header("Cache-Control", "no-cache")
    self.send_header("Connection", "keep-alive")
    self.end_headers()
    try:
      initial = SERVICE.get_logs(tail=150)["lines"]
      offset = WATCH_LOG_PATH.stat().st_size if WATCH_LOG_PATH.exists() else 0
      self.wfile.write(
        f"event: init\ndata: {json.dumps({'lines': initial}, ensure_ascii=False)}\n\n".encode("utf-8")
      )
      self.wfile.flush()
      ticks = 0
      while True:
        time.sleep(0.5)
        ticks += 1
        new_lines, offset = read_appended_log_lines(WATCH_LOG_PATH, offset)
        if new_lines:
          self.wfile.write(
            f"event: lines\ndata: {json.dumps({'lines': new_lines}, ensure_ascii=False)}\n\n".encode("utf-8")
          )
          self.wfile.flush()
        elif ticks % 30 == 0:
          self.wfile.write(b": keepalive\n\n")
          self.wfile.flush()
    except (BrokenPipeError, ConnectionResetError, OSError):
      return

  def _serve_static(self, path: str) -> None:
    if not STATIC_DIR.exists():
      self._send_json({"message": "API running. Build desktop/ui to serve static frontend."})
      return
    rel = "index.html" if path in ("/", "") else path.lstrip("/")
    target = (STATIC_DIR / rel).resolve()
    if not str(target).startswith(str(STATIC_DIR.resolve())) or not target.is_file():
      target = STATIC_DIR / "index.html"
    if not target.is_file():
      self._send_json({"error": "Not found"}, status=404)
      return
    ctype, _ = mimetypes.guess_type(str(target))
    body = target.read_bytes()
    self.send_response(200)
    self.send_header("Cache-Control", "no-cache")
    self.send_header("Content-Type", ctype or "application/octet-stream")
    self.send_header("Content-Length", str(len(body)))
    self.end_headers()
    self.wfile.write(body)


class ReusableThreadingHTTPServer(ThreadingHTTPServer):
  allow_reuse_address = True
  daemon_threads = True


def run_server(host: str = "127.0.0.1", port: int = 8741) -> None:
  global SERVER_INSTANCE, SERVER_HOST, SERVER_PORT, RESTART_REQUESTED
  SERVER_HOST = host
  SERVER_PORT = port
  RESTART_REQUESTED = False
  server = ReusableThreadingHTTPServer((host, port), FlipperHTTPHandler)
  SERVER_INSTANCE = server
  # Warm history cache in background right on boot so first UI request is instant
  threading.Thread(
    target=lambda: SERVICE._load_history_cached() if SERVICE else None,
    daemon=True,
  ).start()
  def _lookup_item_for_bot(query: str) -> dict[str, Any] | None:
    if not SERVICE:
      return None
    res = SERVICE.search_items(query=query, lang="ru", limit=3)
    items = res.get("items") or []
    if not items:
      return None
    top_id = int(items[0]["item_id"])
    return SERVICE.get_item_inspector(item_id=top_id, lang="ru", limit=168)

  tg_worker = TelegramBotWorker(
    repo_dir=ROOT_DIR,
    get_actions_fn=lambda: SERVICE.get_actions(lang="ru") if SERVICE else {},
    lookup_item_fn=_lookup_item_for_bot,
    set_digest_fn=(
      lambda enabled: SERVICE.storage.set_setting("telegram_hourly_digest", "1" if enabled else "0")
      if SERVICE
      else None
    ),
    log_fn=SERVICE._append_watch_log if SERVICE else None,
  )
  tg_worker.start()
  print(f"AH Flipper Desktop API v{__version__} listening on http://{host}:{port}", flush=True)
  try:
    server.serve_forever()
  except KeyboardInterrupt:
    pass
  finally:
    server.server_close()
  if RESTART_REQUESTED:
    print("Restarting AH Flipper Desktop API in-place...", flush=True)
    os.execv(
      sys.executable,
      [sys.executable, str(Path(__file__).resolve()), "--host", host, "--port", str(port)],
    )


if __name__ == "__main__":
  parser = argparse.ArgumentParser(description="Local HTTP/SSE API server for AH Flipper Desktop")
  parser.add_argument("--host", default="127.0.0.1")
  parser.add_argument("--port", type=int, default=8741)
  args = parser.parse_args()
  run_server(host=args.host, port=args.port)
