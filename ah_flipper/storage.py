"""SQLite storage for direct Blizzard API order-book snapshots, locales, and P&L."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class MarketStorage:
  """Persists Blizzard order-book snapshots, item locales, and personal trades."""

  def __init__(self, db_path: Path) -> None:
    self.db_path = db_path
    self.db_path.parent.mkdir(parents=True, exist_ok=True)
    self._init_schema()

  def _connect(self) -> sqlite3.Connection:
    conn = sqlite3.connect(self.db_path)
    conn.row_factory = sqlite3.Row
    return conn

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
  ) -> tuple[list[dict[str, Any]], dict[tuple[int, int], list[dict[str, Any]]], int, str]:
    """Load latest orderbook rows and historical median/qty series from SQLite."""
    with self._connect() as conn:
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
