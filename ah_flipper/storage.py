"""SQLite storage for direct Blizzard API order-book snapshots, locales, and P&L."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
import math
from pathlib import Path
from typing import Any, Iterator


class MarketStorage:
  """Persists Blizzard order-book snapshots, item locales, and personal trades."""

  def __init__(self, db_path: Path) -> None:
    self.db_path = db_path
    self.db_path.parent.mkdir(parents=True, exist_ok=True)
    self._init_schema()

  @contextmanager
  def _connect(self) -> Iterator[sqlite3.Connection]:
    conn = sqlite3.connect(self.db_path, timeout=5.0)
    conn.row_factory = sqlite3.Row
    try:
      conn.execute("PRAGMA journal_mode=WAL")
      conn.execute("PRAGMA synchronous=NORMAL")
      conn.execute("PRAGMA busy_timeout=5000")
      conn.execute("PRAGMA foreign_keys=ON")
      yield conn
      conn.commit()
    except Exception:
      conn.rollback()
      raise
    finally:
      conn.close()

  def _init_schema(self) -> None:
    with self._connect() as conn:
      conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS snapshots (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          fetched_at TEXT NOT NULL,
          region TEXT NOT NULL,
          ruleset_id INTEGER NOT NULL,
          house_id INTEGER NOT NULL,
          source_type TEXT NOT NULL,
          last_modified TEXT NOT NULL,
          raw_lots_count INTEGER NOT NULL,
          items_count INTEGER NOT NULL
        );

        CREATE TABLE IF NOT EXISTS orderbook (
          snapshot_id INTEGER NOT NULL,
          item_id INTEGER NOT NULL,
          is_commodity INTEGER NOT NULL,
          min_unit INTEGER NOT NULL,
          qty_at_min INTEGER NOT NULL,
          p10_unit INTEGER NOT NULL,
          p25_unit INTEGER NOT NULL DEFAULT 0,
          median_unit INTEGER NOT NULL,
          reset_cost_to_p10 INTEGER NOT NULL DEFAULT 0,
          reset_qty_to_p10 INTEGER NOT NULL DEFAULT 0,
          reset_cost_to_median INTEGER NOT NULL,
          reset_qty_to_median INTEGER NOT NULL,
          total_qty INTEGER NOT NULL,
          listings INTEGER NOT NULL,
          PRIMARY KEY (snapshot_id, item_id, is_commodity),
          FOREIGN KEY (snapshot_id) REFERENCES snapshots(id)
        );

        CREATE INDEX IF NOT EXISTS idx_orderbook_item ON orderbook (item_id, snapshot_id);

        CREATE TABLE IF NOT EXISTS item_locales (
          item_id INTEGER NOT NULL,
          lang TEXT NOT NULL,
          name TEXT NOT NULL,
          vendor_price INTEGER,
          updated_at TEXT NOT NULL,
          PRIMARY KEY (item_id, lang)
        );

        CREATE TABLE IF NOT EXISTS trades (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          created_at TEXT NOT NULL,
          house_id INTEGER NOT NULL,
          item_name TEXT NOT NULL,
          side TEXT NOT NULL CHECK (side IN ('buy', 'sell')),
          quantity INTEGER NOT NULL,
          unit_price_copper INTEGER NOT NULL,
          fee_rate REAL NOT NULL DEFAULT 0.05,
          note TEXT
        );

        CREATE TABLE IF NOT EXISTS watchlist (
          item_id INTEGER PRIMARY KEY,
          tag TEXT NOT NULL DEFAULT 'trading',
          target_buy INTEGER,
          target_sell INTEGER,
          notes TEXT NOT NULL DEFAULT '',
          created_at TEXT NOT NULL,
          updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS blacklist (
          item_id INTEGER PRIMARY KEY,
          reason TEXT NOT NULL DEFAULT '',
          event_tag TEXT NOT NULL DEFAULT 'manual',
          expires_at TEXT,
          created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS item_meta (
          item_id INTEGER PRIMARY KEY,
          name_ru TEXT NOT NULL DEFAULT '',
          name_en TEXT NOT NULL DEFAULT '',
          quality TEXT NOT NULL DEFAULT 'COMMON',
          item_class_ru TEXT NOT NULL DEFAULT '',
          item_class_en TEXT NOT NULL DEFAULT '',
          sell_price INTEGER,
          icon_url TEXT NOT NULL DEFAULT '',
          updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS portfolio_cost_basis (
          item_id INTEGER PRIMARY KEY,
          avg_buy_unit INTEGER NOT NULL,
          note TEXT NOT NULL DEFAULT '',
          updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS app_settings (
          key TEXT PRIMARY KEY,
          value TEXT NOT NULL,
          updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS portfolio_trades (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          character TEXT NOT NULL,
          side TEXT NOT NULL CHECK (side IN ('buy', 'sell')),
          trade_key TEXT NOT NULL,
          ts INTEGER NOT NULL,
          item_id INTEGER NOT NULL,
          item_name TEXT NOT NULL DEFAULT '',
          qty INTEGER NOT NULL,
          unit_price INTEGER NOT NULL,
          cost_unit INTEGER NOT NULL DEFAULT 0,
          UNIQUE (character, side, trade_key)
        );

        CREATE INDEX IF NOT EXISTS idx_portfolio_trades_ts ON portfolio_trades (ts DESC, id DESC);
        CREATE INDEX IF NOT EXISTS idx_portfolio_trades_item ON portfolio_trades (item_id, side);

        CREATE TABLE IF NOT EXISTS signal_journal (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          snapshot_id INTEGER NOT NULL,
          created_at TEXT NOT NULL,
          item_id INTEGER NOT NULL,
          strategy TEXT NOT NULL,
          buy_price INTEGER NOT NULL,
          target_price INTEGER NOT NULL,
          regime TEXT NOT NULL DEFAULT 'RANGE',
          confidence TEXT NOT NULL DEFAULT 'MEDIUM',
          evaluated_at TEXT,
          max_price_48h INTEGER,
          outcome TEXT NOT NULL DEFAULT 'PENDING',
          UNIQUE (snapshot_id, item_id, strategy)
        );
        CREATE INDEX IF NOT EXISTS idx_signal_journal_outcome ON signal_journal (outcome, created_at);
        """
      )
      self._migrate_orderbook_columns(conn)

  def _migrate_orderbook_columns(self, conn: sqlite3.Connection) -> None:
    """Safely add new orderbook columns to existing SQLite databases."""
    existing = {
      str(row["name"])
      for row in conn.execute("PRAGMA table_info(orderbook)").fetchall()
    }
    migrations = [
      ("p25_unit", "INTEGER NOT NULL DEFAULT 0"),
      ("reset_cost_to_p10", "INTEGER NOT NULL DEFAULT 0"),
      ("reset_qty_to_p10", "INTEGER NOT NULL DEFAULT 0"),
    ]
    for col_name, col_def in migrations:
      if col_name not in existing:
        conn.execute(f"ALTER TABLE orderbook ADD COLUMN {col_name} {col_def}")

  def get_last_modified(
    self,
    region: str,
    ruleset_id: int,
    house_id: int,
    source_type: str,
  ) -> str | None:
    with self._connect() as conn:
      row = conn.execute(
        """
        SELECT last_modified FROM snapshots
        WHERE region = ? AND ruleset_id = ? AND house_id = ? AND source_type = ?
        ORDER BY id DESC LIMIT 1
        """,
        (region, ruleset_id, house_id, source_type),
      ).fetchone()
    return str(row["last_modified"]) if row and row["last_modified"] else None

  def save_orderbook(
    self,
    region: str,
    ruleset_id: int,
    house_id: int,
    source_type: str,
    last_modified: str,
    raw_lots_count: int,
    summaries: list[Any],
  ) -> int:
    fetched_at = datetime.now(timezone.utc).isoformat()
    with self._connect() as conn:
      cur = conn.execute(
        """
        INSERT INTO snapshots (
          fetched_at, region, ruleset_id, house_id, source_type,
          last_modified, raw_lots_count, items_count
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
          fetched_at,
          region,
          ruleset_id,
          house_id,
          source_type,
          last_modified,
          raw_lots_count,
          len(summaries),
        ),
      )
      snapshot_id = int(cur.lastrowid)
      records = [
        (
          snapshot_id,
          s.item_id,
          1 if s.is_commodity else 0,
          s.min_unit,
          s.qty_at_min,
          s.p10_unit,
          s.p25_unit,
          s.median_unit,
          s.reset_cost_to_p10,
          s.reset_qty_to_p10,
          s.reset_cost_to_median,
          s.reset_qty_to_median,
          s.total_qty,
          s.listings,
        )
        for s in summaries
      ]
      conn.executemany(
        """
        INSERT OR REPLACE INTO orderbook (
          snapshot_id, item_id, is_commodity, min_unit, qty_at_min,
          p10_unit, p25_unit, median_unit, reset_cost_to_p10, reset_qty_to_p10,
          reset_cost_to_median, reset_qty_to_median, total_qty, listings
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        records,
      )
      return snapshot_id

  def load_history(
    self,
    region: str,
    ruleset_id: int,
    house_id: int,
    max_snapshots: int = 336,
    since_iso: str | None = None,
  ) -> tuple[list[dict[str, Any]], dict[tuple[int, int], list[dict[str, Any]]], int, str]:
    """Load latest orderbook rows and historical median/qty series from SQLite."""
    with self._connect() as conn:
      if since_iso:
        snaps = conn.execute(
          """
          SELECT id, fetched_at, last_modified, source_type
          FROM snapshots
          WHERE region = ? AND ruleset_id = ? AND house_id = ? AND fetched_at >= ?
          ORDER BY id DESC LIMIT ?
          """,
          (region, ruleset_id, house_id, since_iso, max_snapshots * 2),
        ).fetchall()
      else:
        snaps = conn.execute(
          """
          SELECT id, fetched_at, last_modified, source_type
          FROM snapshots
          WHERE region = ? AND ruleset_id = ? AND house_id = ?
          ORDER BY id DESC LIMIT ?
          """,
          (region, ruleset_id, house_id, max_snapshots * 2),
        ).fetchall()
      if not snaps:
        return [], {}, 0, ""

      snap_ids = [int(s["id"]) for s in reversed(snaps)]
      latest_by_source: dict[str, int] = {}
      source_counts: dict[str, int] = {}
      for s in snaps:
        st = str(s["source_type"])
        source_counts[st] = source_counts.get(st, 0) + 1
        if st not in latest_by_source:
          latest_by_source[st] = int(s["id"])

      latest_ids = list(latest_by_source.values())
      ph_latest = ",".join("?" for _ in latest_ids)
      latest_rows = [
        dict(r)
        for r in conn.execute(
          f"SELECT * FROM orderbook WHERE snapshot_id IN ({ph_latest})",
          latest_ids,
        ).fetchall()
      ]

      ph_all = ",".join("?" for _ in snap_ids)
      hist_rows = conn.execute(
        f"""
        SELECT snapshot_id, item_id, is_commodity, min_unit, p10_unit, p25_unit, median_unit, total_qty
        FROM orderbook
        WHERE snapshot_id IN ({ph_all})
        ORDER BY snapshot_id ASC
        """,
        snap_ids,
      ).fetchall()

    history_by_item: dict[tuple[int, int], list[dict[str, Any]]] = {}
    for row in hist_rows:
      key = (int(row["item_id"]), int(row["is_commodity"]))
      history_by_item.setdefault(key, []).append(dict(row))

    hourly_count = max(source_counts.values()) if source_counts else 0
    latest_ts = str(snaps[0]["last_modified"] or snaps[0]["fetched_at"])
    return latest_rows, history_by_item, hourly_count, latest_ts

  def get_item_locales(
    self,
    item_ids: list[int],
    lang: str,
  ) -> dict[int, dict[str, Any]]:
    if not item_ids:
      return {}
    placeholders = ",".join("?" for _ in item_ids)
    with self._connect() as conn:
      rows = conn.execute(
        f"SELECT item_id, name, vendor_price FROM item_locales WHERE lang = ? AND item_id IN ({placeholders})",
        [lang, *item_ids],
      ).fetchall()
    return {
      int(row["item_id"]): {
        "name": str(row["name"]),
        "vendor_price": row["vendor_price"],
      }
      for row in rows
    }

  def save_item_locales(
    self,
    lang: str,
    entries: dict[int, dict[str, Any]],
  ) -> None:
    updated_at = datetime.now(timezone.utc).isoformat()
    records = [
      (item_id, lang, str(data["name"]), data.get("vendor_price"), updated_at)
      for item_id, data in entries.items()
    ]
    with self._connect() as conn:
      conn.executemany(
        """
        INSERT OR REPLACE INTO item_locales (item_id, lang, name, vendor_price, updated_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        records,
      )

  def add_trade(
    self,
    house_id: int,
    item_name: str,
    side: str,
    quantity: int,
    unit_price_copper: int,
    fee_rate: float = 0.05,
    note: str = "",
  ) -> int:
    created_at = datetime.now(timezone.utc).isoformat()
    with self._connect() as conn:
      cur = conn.execute(
        """
        INSERT INTO trades (
          created_at, house_id, item_name, side,
          quantity, unit_price_copper, fee_rate, note
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
          created_at,
          house_id,
          item_name,
          side,
          quantity,
          unit_price_copper,
          fee_rate,
          note,
        ),
      )
      return int(cur.lastrowid)

  def get_pnl_summary(self) -> dict[str, Any]:
    with self._connect() as conn:
      rows = conn.execute(
        "SELECT item_name, side, quantity, unit_price_copper, fee_rate FROM trades ORDER BY id ASC"
      ).fetchall()

    total_spent = 0
    total_revenue = 0
    by_item: dict[str, dict[str, int]] = {}

    for row in rows:
      name = str(row["item_name"])
      entry = by_item.setdefault(
        name,
        {"bought_qty": 0, "sold_qty": 0, "spent": 0, "revenue": 0},
      )
      qty = int(row["quantity"])
      gross = qty * int(row["unit_price_copper"])
      if row["side"] == "buy":
        total_spent += gross
        entry["bought_qty"] += qty
        entry["spent"] += gross
      else:
        net = int(round(gross * (1.0 - float(row["fee_rate"]))))
        total_revenue += net
        entry["sold_qty"] += qty
        entry["revenue"] += net

    return {
      "trades_count": len(rows),
      "total_spent": total_spent,
      "total_revenue": total_revenue,
      "net_profit": total_revenue - total_spent,
      "by_item": by_item,
    }

  def get_latest_snapshot_meta(
    self,
    region: str,
    ruleset_id: int,
    house_id: int,
  ) -> dict[str, Any]:
    with self._connect() as conn:
      latest = conn.execute(
        """
        SELECT id, fetched_at, last_modified, source_type, items_count
        FROM snapshots
        WHERE region = ? AND ruleset_id = ? AND house_id = ? AND source_type = 'commodities'
        ORDER BY id DESC LIMIT 1
        """,
        (region, ruleset_id, house_id),
      ).fetchone()
      agg = conn.execute(
        """
        SELECT COUNT(*) AS c, MIN(fetched_at) AS min_ts, MAX(fetched_at) AS max_ts
        FROM snapshots
        WHERE region = ? AND ruleset_id = ? AND house_id = ? AND source_type = 'commodities'
        """,
        (region, ruleset_id, house_id),
      ).fetchone()
    if not latest:
      return {
        "latest_id": 0,
        "fetched_at": "",
        "last_modified": "",
        "items_count": 0,
        "total_snapshots": 0,
        "min_date": "",
        "max_date": "",
      }
    min_ts = str(agg["min_ts"] or "") if agg else ""
    max_ts = str(agg["max_ts"] or "") if agg else ""
    return {
      "latest_id": int(latest["id"]),
      "fetched_at": str(latest["fetched_at"]),
      "last_modified": str(latest["last_modified"]),
      "items_count": int(latest["items_count"]),
      "total_snapshots": int(agg["c"]) if agg else 0,
      "min_date": min_ts[:10],
      "max_date": max_ts[:10],
    }

  def get_item_series(
    self,
    item_id: int,
    region: str,
    ruleset_id: int,
    house_id: int,
    limit: int = 336,
    since_iso: str | None = None,
  ) -> list[dict[str, Any]]:
    """Fast indexed lookup of a single item's historical orderbook snapshots."""
    with self._connect() as conn:
      if since_iso:
        rows = conn.execute(
          """
          SELECT s.id AS snapshot_id, s.fetched_at, o.min_unit, o.qty_at_min,
                 o.p10_unit, o.p25_unit, o.median_unit, o.total_qty,
                 o.listings, o.reset_cost_to_p10, o.reset_qty_to_p10
          FROM orderbook o
          JOIN snapshots s ON s.id = o.snapshot_id
          WHERE o.item_id = ? AND s.region = ? AND s.ruleset_id = ?
            AND s.house_id = ? AND s.source_type = 'commodities'
            AND s.fetched_at >= ?
          ORDER BY s.id DESC LIMIT ?
          """,
          (item_id, region, ruleset_id, house_id, since_iso, limit),
        ).fetchall()
      else:
        rows = conn.execute(
          """
          SELECT s.id AS snapshot_id, s.fetched_at, o.min_unit, o.qty_at_min,
                 o.p10_unit, o.p25_unit, o.median_unit, o.total_qty,
                 o.listings, o.reset_cost_to_p10, o.reset_qty_to_p10
          FROM orderbook o
          JOIN snapshots s ON s.id = o.snapshot_id
          WHERE o.item_id = ? AND s.region = ? AND s.ruleset_id = ?
            AND s.house_id = ? AND s.source_type = 'commodities'
          ORDER BY s.id DESC LIMIT ?
          """,
          (item_id, region, ruleset_id, house_id, limit),
        ).fetchall()
    return [dict(r) for r in reversed(rows)]

  def search_items(
    self,
    query: str,
    lang: str = "ru",
    limit: int = 30,
  ) -> list[dict[str, Any]]:
    """Unicode-aware (Cyrillic-safe) multi-word search & popular suggestions."""
    q = query.strip()
    with self._connect() as conn:
      latest_snap = conn.execute(
        "SELECT MAX(id) AS sid FROM snapshots WHERE source_type = 'commodities'"
      ).fetchone()
      latest_sid = int(latest_snap["sid"]) if latest_snap and latest_snap["sid"] else 0

      rows = conn.execute(
        """
        SELECT l.item_id,
               l.name,
               COALESCE(m.sell_price, l.vendor_price) AS vendor_price,
               COALESCE(m.icon_url, '') AS icon_url,
               COALESCE(m.quality, 'COMMON') AS quality,
               COALESCE(o.total_qty, 0) AS market_qty,
               COALESCE(o.listings, 0) AS market_listings
        FROM item_locales l
        LEFT JOIN item_meta m ON m.item_id = l.item_id
        LEFT JOIN orderbook o ON o.item_id = l.item_id AND o.snapshot_id = ?
        WHERE l.lang = ?
        """,
        (latest_sid, lang),
      ).fetchall()

    items = [dict(r) for r in rows]
    if not q:
      # Popular suggestions: actively traded items (prefer 1c deposit & high listings)
      items.sort(
        key=lambda r: (
          0 if (r["vendor_price"] is None or int(r["vendor_price"]) == 0) else 1,
          -int(r["market_listings"]),
          -int(r["market_qty"]),
          len(str(r["name"])),
        )
      )
      return items[:limit]

    q_norm = q.replace("ё", "е").replace("Ё", "е").casefold()
    tokens = [t for t in q_norm.split() if t]

    scored: list[tuple[int, int, int, dict[str, Any]]] = []
    for r in items:
      iid_str = str(r["item_id"])
      name_norm = str(r["name"]).replace("ё", "е").replace("Ё", "е").casefold()
      if all((tok in name_norm or tok in iid_str) for tok in tokens):
        # Rank: exact ID/prefix > full substring > token match, then market activity & length
        if iid_str == q or name_norm.startswith(q_norm):
          rank = 0
        elif q_norm in name_norm:
          rank = 1
        else:
          rank = 2
        scored.append((rank, -int(r["market_listings"]), len(name_norm), r))

    scored.sort(key=lambda x: (x[0], x[1], x[2]))
    return [x[3] for x in scored[:limit]]

  def list_watchlist(self) -> list[dict[str, Any]]:
    with self._connect() as conn:
      rows = conn.execute(
        "SELECT * FROM watchlist ORDER BY updated_at DESC"
      ).fetchall()
    return [dict(r) for r in rows]

  def upsert_watchlist(
    self,
    item_id: int,
    tag: str = "trading",
    target_buy: int | None = None,
    target_sell: int | None = None,
    notes: str = "",
  ) -> None:
    now = datetime.now(timezone.utc).isoformat()
    with self._connect() as conn:
      existing = conn.execute(
        "SELECT created_at FROM watchlist WHERE item_id = ?",
        (item_id,),
      ).fetchone()
      created_at = str(existing["created_at"]) if existing else now
      conn.execute(
        """
        INSERT OR REPLACE INTO watchlist (
          item_id, tag, target_buy, target_sell, notes, created_at, updated_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (item_id, tag, target_buy, target_sell, notes, created_at, now),
      )

  def remove_watchlist(self, item_id: int) -> None:
    with self._connect() as conn:
      conn.execute("DELETE FROM watchlist WHERE item_id = ?", (item_id,))

  def list_blacklist(self, active_only: bool = True) -> list[dict[str, Any]]:
    now = datetime.now(timezone.utc).isoformat()
    with self._connect() as conn:
      if active_only:
        rows = conn.execute(
          """
          SELECT * FROM blacklist
          WHERE expires_at IS NULL OR expires_at > ?
          ORDER BY created_at DESC
          """,
          (now,),
        ).fetchall()
      else:
        rows = conn.execute(
          "SELECT * FROM blacklist ORDER BY created_at DESC"
        ).fetchall()
    return [dict(r) for r in rows]

  def get_active_blacklisted_ids(self) -> set[int]:
    return {int(r["item_id"]) for r in self.list_blacklist(active_only=True)}

  def add_blacklist(
    self,
    item_id: int,
    reason: str = "",
    event_tag: str = "manual",
    expires_at: str | None = None,
  ) -> None:
    now = datetime.now(timezone.utc).isoformat()
    with self._connect() as conn:
      conn.execute(
        """
        INSERT OR REPLACE INTO blacklist (
          item_id, reason, event_tag, expires_at, created_at
        )
        VALUES (?, ?, ?, ?, ?)
        """,
        (item_id, reason, event_tag, expires_at, now),
      )

  def remove_blacklist(self, item_id: int) -> None:
    with self._connect() as conn:
      conn.execute("DELETE FROM blacklist WHERE item_id = ?", (item_id,))

  def get_item_meta(self, item_ids: list[int]) -> dict[int, dict[str, Any]]:
    if not item_ids:
      return {}
    placeholders = ",".join("?" for _ in item_ids)
    with self._connect() as conn:
      rows = conn.execute(
        f"SELECT * FROM item_meta WHERE item_id IN ({placeholders})",
        item_ids,
      ).fetchall()
    return {int(r["item_id"]): dict(r) for r in rows}

  def save_item_meta(self, entries: list[dict[str, Any]]) -> None:
    if not entries:
      return
    now = datetime.now(timezone.utc).isoformat()
    meta_rows = [
      (
        int(e["item_id"]),
        str(e.get("name_ru") or ""),
        str(e.get("name_en") or ""),
        str(e.get("quality") or "COMMON"),
        str(e.get("item_class_ru") or ""),
        str(e.get("item_class_en") or ""),
        e.get("sell_price"),
        str(e.get("icon_url") or ""),
        now,
      )
      for e in entries
    ]
    locale_rows = []
    for e in entries:
      iid = int(e["item_id"])
      sp = e.get("sell_price")
      if e.get("name_ru"):
        locale_rows.append((iid, "ru", str(e["name_ru"]), sp, now))
      if e.get("name_en"):
        locale_rows.append((iid, "en", str(e["name_en"]), sp, now))

    with self._connect() as conn:
      conn.executemany(
        """
        INSERT OR REPLACE INTO item_meta (
          item_id, name_ru, name_en, quality, item_class_ru, item_class_en,
          sell_price, icon_url, updated_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        meta_rows,
      )
      if locale_rows:
        conn.executemany(
          """
          INSERT OR REPLACE INTO item_locales (item_id, lang, name, vendor_price, updated_at)
          VALUES (?, ?, ?, ?, ?)
          """,
          locale_rows,
        )

  def get_setting(self, key: str, default: str = "") -> str:
    with self._connect() as conn:
      row = conn.execute(
        "SELECT value FROM app_settings WHERE key = ?", (key,)
      ).fetchone()
    return str(row["value"]) if row else default

  def set_setting(self, key: str, value: str) -> None:
    now = datetime.now(timezone.utc).isoformat()
    with self._connect() as conn:
      conn.execute(
        """
        INSERT OR REPLACE INTO app_settings (key, value, updated_at)
        VALUES (?, ?, ?)
        """,
        (key, str(value), now),
      )

  def get_all_cost_basis(self) -> dict[int, dict[str, Any]]:
    with self._connect() as conn:
      rows = conn.execute("SELECT * FROM portfolio_cost_basis").fetchall()
    return {int(r["item_id"]): dict(r) for r in rows}

  def set_cost_basis(self, item_id: int, avg_buy_unit: int, note: str = "") -> None:
    now = datetime.now(timezone.utc).isoformat()
    with self._connect() as conn:
      if avg_buy_unit <= 0:
        conn.execute("DELETE FROM portfolio_cost_basis WHERE item_id = ?", (int(item_id),))
      else:
        conn.execute(
          """
          INSERT OR REPLACE INTO portfolio_cost_basis (item_id, avg_buy_unit, note, updated_at)
          VALUES (?, ?, ?, ?)
          """,
          (int(item_id), int(avg_buy_unit), str(note), now),
        )

  def get_latest_orderbook_map(
    self,
    region: str,
    ruleset_id: int,
    house_id: int,
    item_ids: list[int],
  ) -> dict[int, dict[str, Any]]:
    if not item_ids:
      return {}
    with self._connect() as conn:
      snap_rows = conn.execute(
        """
        SELECT MAX(id) AS latest_id
        FROM snapshots
        WHERE region = ? AND ruleset_id = ? AND house_id = ?
        GROUP BY source_type
        """,
        (region, ruleset_id, house_id),
      ).fetchall()
      snap_ids = [int(r["latest_id"]) for r in snap_rows if r["latest_id"] is not None]
      if not snap_ids:
        return {}
      snap_ph = ",".join("?" for _ in snap_ids)
      item_ph = ",".join("?" for _ in item_ids)
      rows = conn.execute(
        f"""
        SELECT snapshot_id, item_id, min_unit, qty_at_min, p10_unit, p25_unit, median_unit, total_qty, listings
        FROM orderbook
        WHERE snapshot_id IN ({snap_ph}) AND item_id IN ({item_ph})
        ORDER BY snapshot_id ASC
        """,
        [*snap_ids, *item_ids],
      ).fetchall()
    return {int(r["item_id"]): dict(r) for r in rows}

  def ingest_portfolio_trades(
    self,
    trades: list[dict[str, Any]],
    max_rows: int = 2000,
  ) -> int:
    """Insert deduplicated buy/sell trades and enforce strict FIFO row cap."""
    if not trades:
      return 0
    rows = [
      (
        str(t.get("character") or ""),
        str(t.get("side") or "buy"),
        str(t.get("trade_key") or ""),
        int(t.get("ts") or 0),
        int(t.get("item_id") or 0),
        str(t.get("item_name") or ""),
        int(t.get("qty") or 0),
        int(t.get("unit_price") or 0),
        int(t.get("cost_unit") or 0),
      )
      for t in trades
      if int(t.get("qty") or 0) > 0 and int(t.get("unit_price") or 0) > 0
    ]
    if not rows:
      return 0
    with self._connect() as conn:
      before = int(conn.execute("SELECT COUNT(*) FROM portfolio_trades").fetchone()[0])
      conn.executemany(
        """
        INSERT OR IGNORE INTO portfolio_trades (
          character, side, trade_key, ts, item_id, item_name, qty, unit_price, cost_unit
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        rows,
      )
      if max_rows > 0:
        conn.execute(
          """
          DELETE FROM portfolio_trades
          WHERE id NOT IN (
            SELECT id FROM portfolio_trades
            ORDER BY ts DESC, id DESC
            LIMIT ?
          )
          """,
          (int(max_rows),),
        )
      after = int(conn.execute("SELECT COUNT(*) FROM portfolio_trades").fetchone()[0])
    return max(0, after - before)

  def list_portfolio_trades(self, limit: int = 200) -> tuple[list[dict[str, Any]], int]:
    with self._connect() as conn:
      total = int(conn.execute("SELECT COUNT(*) FROM portfolio_trades").fetchone()[0])
      rows = conn.execute(
        """
        SELECT id, character, side, trade_key, ts, item_id, item_name, qty, unit_price, cost_unit
        FROM portfolio_trades
        ORDER BY ts DESC, id DESC
        LIMIT ?
        """,
        (int(limit),),
      ).fetchall()
    return [dict(r) for r in rows], total

  def list_item_trades(self, item_id: int, limit: int = 100) -> list[dict[str, Any]]:
    with self._connect() as conn:
      rows = conn.execute(
        """
        SELECT side, ts, qty, unit_price, cost_unit
        FROM portfolio_trades
        WHERE item_id = ?
        ORDER BY ts ASC, id ASC
        LIMIT ?
        """,
        (int(item_id), int(limit)),
      ).fetchall()
    return [dict(r) for r in rows]

  def get_portfolio_sell_stats(self) -> dict[int, dict[str, Any]]:
    """Return last_sell_unit, avg_sell_unit, sell_count per item_id from portfolio_trades."""
    with self._connect() as conn:
      rows = conn.execute(
        """
        SELECT item_id, qty, unit_price, ts, id
        FROM portfolio_trades
        WHERE side = 'sell' AND item_id > 0
        ORDER BY ts DESC, id DESC
        """
      ).fetchall()
    stats: dict[int, dict[str, Any]] = {}
    for r in rows:
      iid = int(r["item_id"])
      q = int(r["qty"])
      up = int(r["unit_price"])
      if iid not in stats:
        stats[iid] = {
          "last_sell_unit": up,
          "total_qty": q,
          "total_rev": q * up,
          "sell_count": 1,
        }
      else:
        stats[iid]["total_qty"] += q
        stats[iid]["total_rev"] += q * up
        stats[iid]["sell_count"] += 1
    out: dict[int, dict[str, Any]] = {}
    for iid, s in stats.items():
      avg_sell = int(round(s["total_rev"] / s["total_qty"])) if s["total_qty"] > 0 else s["last_sell_unit"]
      out[iid] = {
        "last_sell_unit": s["last_sell_unit"],
        "avg_sell_unit": avg_sell,
        "sell_count": s["sell_count"],
      }
    return out

  def get_uncached_orderbook_item_ids(
    self,
    region: str,
    ruleset_id: int,
    house_id: int,
    limit: int = 2000,
  ) -> list[int]:
    """Return active commodities item_ids from latest snapshot missing from item_meta."""
    with self._connect() as conn:
      snap = conn.execute(
        """
        SELECT id FROM snapshots
        WHERE region = ? AND ruleset_id = ? AND house_id = ? AND source_type = 'commodities'
        ORDER BY id DESC LIMIT 1
        """,
        (region, ruleset_id, house_id),
      ).fetchone()
      if not snap:
        return []
      rows = conn.execute(
        """
        SELECT o.item_id
        FROM orderbook o
        LEFT JOIN item_meta m ON m.item_id = o.item_id
        WHERE o.snapshot_id = ? AND (m.item_id IS NULL OR m.name_ru = '')
        ORDER BY o.listings DESC, o.total_qty DESC
        LIMIT ?
        """,
        (int(snap["id"]), int(limit)),
      ).fetchall()
    return [int(r["item_id"]) for r in rows]

  def get_catalog_coverage(
    self,
    region: str,
    ruleset_id: int,
    house_id: int,
  ) -> dict[str, int]:
    """Return total active commodities count vs indexed count in item_meta."""
    with self._connect() as conn:
      snap = conn.execute(
        """
        SELECT id FROM snapshots
        WHERE region = ? AND ruleset_id = ? AND house_id = ? AND source_type = 'commodities'
        ORDER BY id DESC LIMIT 1
        """,
        (region, ruleset_id, house_id),
      ).fetchone()
      if not snap:
        return {"total_commodities": 0, "indexed_commodities": 0}
      sid = int(snap["id"])
      total = int(
        conn.execute("SELECT COUNT(*) FROM orderbook WHERE snapshot_id = ?", (sid,)).fetchone()[0]
      )
      indexed = int(
        conn.execute(
          """
          SELECT COUNT(*)
          FROM orderbook o
          JOIN item_meta m ON m.item_id = o.item_id
          WHERE o.snapshot_id = ? AND m.name_ru != ''
          """,
          (sid,),
        ).fetchone()[0]
      )
    return {"total_commodities": total, "indexed_commodities": indexed}

  def find_item_id_by_name(self, name: str) -> int:
    """Resolve item_id by exact case-insensitive Russian/English item name."""
    target = (name or "").strip().lower()
    if not target:
      return 0
    with self._connect() as conn:
      for r in conn.execute("SELECT item_id, name_ru, name_en FROM item_meta"):
        if str(r["name_ru"] or "").strip().lower() == target or str(r["name_en"] or "").strip().lower() == target:
          return int(r["item_id"])
      for r in conn.execute("SELECT item_id, name FROM item_locales"):
        if str(r["name"] or "").strip().lower() == target:
          return int(r["item_id"])
    return 0

  def log_signals(
    self,
    snapshot_id: int,
    created_at: str,
    signals: list[dict[str, Any]],
    max_rows: int = 5000,
  ) -> int:
    """Persist top signals into signal_journal with FIFO cap."""
    if not signals:
      return 0
    inserted = 0
    with self._connect() as conn:
      for s in signals:
        iid = int(s.get("item_id") or 0)
        buy_p = int(s.get("buy_max") or s.get("buy_price") or 0)
        tgt_p = int(s.get("sell_target") or s.get("target_price") or 0)
        if iid <= 0 or buy_p <= 0 or tgt_p <= 0:
          continue
        cur = conn.execute(
          """
          INSERT OR IGNORE INTO signal_journal (
            snapshot_id, created_at, item_id, strategy, buy_price, target_price, regime, confidence
          ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
          """,
          (
            int(snapshot_id),
            str(created_at),
            iid,
            str(s.get("strategy") or "scanner"),
            buy_p,
            tgt_p,
            str(s.get("regime") or "RANGE"),
            str(s.get("confidence") or "MEDIUM"),
          ),
        )
        inserted += cur.rowcount
      # Enforce FIFO cap
      conn.execute(
        """
        DELETE FROM signal_journal
        WHERE id NOT IN (
          SELECT id FROM signal_journal ORDER BY id DESC LIMIT ?
        )
        """,
        (max(1, int(max_rows)),),
      )
    return inserted

  def evaluate_signal_outcomes(
    self,
    now_utc: datetime | None = None,
    future_max_price_fn: Any = None,
    region: str = "eu",
    ruleset_id: int = 1,
    house_id: int = 113,
  ) -> int:
    """Evaluate PENDING signals older than 24h against subsequent max min_unit prices."""
    now = now_utc or datetime.now(timezone.utc)
    cutoff_24h = (now - timedelta(hours=24)).isoformat()
    evaluated = 0
    with self._connect() as conn:
      pending = conn.execute(
        """
        SELECT id, created_at, item_id, buy_price, target_price
        FROM signal_journal
        WHERE outcome = 'PENDING' AND created_at <= ?
        ORDER BY id ASC
        LIMIT 200
        """,
        (cutoff_24h,),
      ).fetchall()
      for row in pending:
        iid = int(row["item_id"])
        created = str(row["created_at"])
        if future_max_price_fn is not None:
          max_p = int(future_max_price_fn(iid, created) or 0)
        else:
          r_max = conn.execute(
            """
            SELECT MAX(o.min_unit) AS mx
            FROM orderbook o
            JOIN snapshots s ON s.id = o.snapshot_id
            WHERE o.item_id = ? AND s.region = ? AND s.ruleset_id = ? AND s.house_id = ?
              AND s.source_type = 'commodities' AND s.fetched_at > ?
            """,
            (iid, region, ruleset_id, house_id, created),
          ).fetchone()
          max_p = int(r_max["mx"] or 0) if r_max else 0
        if max_p <= 0:
          continue
        buy_p = int(row["buy_price"])
        tgt_p = int(row["target_price"])
        # WIN if price reached breakeven + at least 50% of target upside (or >= target * 0.95)
        breakeven = int(round(buy_p / 0.95))
        win_threshold = max(breakeven, int(round(buy_p + (tgt_p - buy_p) * 0.7)))
        outcome = "WIN" if max_p >= win_threshold else "LOSS"
        conn.execute(
          """
          UPDATE signal_journal
          SET evaluated_at = ?, max_price_48h = ?, outcome = ?
          WHERE id = ?
          """,
          (now.isoformat(), max_p, outcome, int(row["id"])),
        )
        evaluated += 1
    return evaluated

  def get_strategy_win_rates(
    self,
    days: int = 7,
    now_utc: datetime | None = None,
  ) -> dict[str, dict[str, Any]]:
    """Return win-rate statistics per strategy over the last N days."""
    now = now_utc or datetime.now(timezone.utc)
    since_iso = (now - timedelta(days=days)).isoformat()
    out: dict[str, dict[str, Any]] = {}
    with self._connect() as conn:
      rows = conn.execute(
        """
        SELECT strategy,
               COUNT(*) AS total,
               SUM(CASE WHEN outcome = 'WIN' THEN 1 ELSE 0 END) AS wins
        FROM signal_journal
        WHERE outcome IN ('WIN', 'LOSS') AND created_at >= ?
        GROUP BY strategy
        """,
        (since_iso,),
      ).fetchall()
      for r in rows:
        tot = int(r["total"] or 0)
        wins = int(r["wins"] or 0)
        out[str(r["strategy"])] = {
          "wins": wins,
          "total": tot,
          "win_rate_pct": round((wins / tot) * 100.0, 1) if tot > 0 else 0.0,
        }
    return out

  def list_signal_journal(self, limit: int = 50) -> list[dict[str, Any]]:
    with self._connect() as conn:
      rows = conn.execute(
        "SELECT * FROM signal_journal ORDER BY id DESC LIMIT ?",
        (int(limit),),
      ).fetchall()
    return [dict(r) for r in rows]

  def get_recommended_watch_minute(
    self,
    region: str,
    ruleset_id: int,
    house_id: int,
    buffer_minutes: int = 2,
    fallback: int = 4,
  ) -> int:
    """Infer optimal hourly collection minute from recent Blizzard Last-Modified headers."""
    with self._connect() as conn:
      rows = conn.execute(
        """
        SELECT last_modified
        FROM snapshots
        WHERE region = ? AND ruleset_id = ? AND house_id = ?
          AND source_type = 'commodities' AND last_modified IS NOT NULL AND last_modified != ''
        ORDER BY id DESC
        LIMIT 5
        """,
        (region, ruleset_id, house_id),
      ).fetchall()
    headers = [str(r["last_modified"]) for r in rows if r["last_modified"]]
    return infer_optimal_watch_minute(headers, buffer_minutes=buffer_minutes, fallback=fallback)


def infer_optimal_watch_minute(
  last_modified_headers: list[str],
  buffer_minutes: int = 2,
  fallback: int = 4,
) -> int:
  """Compute circular-safe target minute (Blizzard publish minute + buffer) modulo 60."""
  mins: list[int] = []
  for hdr in last_modified_headers:
    try:
      dt = parsedate_to_datetime(str(hdr).strip())
      if dt is not None:
        mins.append(int(dt.minute))
    except Exception:
      continue
  if not mins:
    return int(fallback) % 60
  # Use circular mean on the 60-minute clock so 59 -> 00 wraps seamlessly
  sin_sum = sum(math.sin(2.0 * math.pi * m / 60.0) for m in mins)
  cos_sum = sum(math.cos(2.0 * math.pi * m / 60.0) for m in mins)
  angle = math.atan2(sin_sum, cos_sum)
  if angle < 0:
    angle += 2.0 * math.pi
  avg_min = int(round((angle / (2.0 * math.pi)) * 60.0)) % 60
  return (avg_min + int(buffer_minutes)) % 60
