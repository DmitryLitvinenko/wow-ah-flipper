"""Terminal formatting and standalone HTML dashboard for Blizzard AH analysis."""

from __future__ import annotations

import html
from pathlib import Path

from .orderbook import FlipOpportunity, SellPeakOpportunity


def format_gold(copper: int) -> str:
  """Format copper integer as WoW gold/silver/copper string."""
  sign = "-" if copper < 0 else ""
  value = abs(int(copper))
  gold = value // 10000
  silver = (value % 10000) // 100
  rem = value % 100
  if gold > 0:
    return f"{sign}{gold:,}g {silver:02d}s"
  if silver > 0:
    return f"{sign}{silver}s {rem:02d}c"
  return f"{sign}{rem}c"


def format_table(headers: list[str], rows: list[list[str]]) -> str:
  """Render an aligned plain-text table for terminal output."""
  if not rows:
    return "  (no opportunities matched filters)"
  widths = [len(h) for h in headers]
  for row in rows:
    for idx, cell in enumerate(row):
      widths[idx] = max(widths[idx], len(cell))

  sep = "+-" + "-+-".join("-" * w for w in widths) + "-+"
  header_line = "| " + " | ".join(h.ljust(widths[i]) for i, h in enumerate(headers)) + " |"
  lines = [sep, header_line, sep]
  for row in rows:
    lines.append("| " + " | ".join(cell.ljust(widths[i]) for i, cell in enumerate(row)) + " |")
  lines.append(sep)
  return "\n".join(lines)


def render_sparkline_svg(
  prices: tuple[int, ...],
  stroke: str = "#58a6ff",
  width: int = 96,
  height: int = 26,
) -> str:
  """Render a self-contained inline SVG sparkline for recent hourly prices."""
  if len(prices) < 2:
    return "<span class='muted'>-</span>"

  lo = min(prices)
  hi = max(prices)
  span = max(1, hi - lo)
  pad_x = 3
  pad_y = 3
  usable_w = width - 2 * pad_x
  usable_h = height - 2 * pad_y

  points = []
  n = len(prices)
  for idx, val in enumerate(prices):
    x = pad_x + (usable_w * idx) / (n - 1)
    y = pad_y + usable_h * (1.0 - (val - lo) / span)
    points.append((x, y))

  poly = " ".join(f"{x:.1f},{y:.1f}" for x, y in points)
  last_x, last_y = points[-1]
  tooltip = f"Low {format_gold(lo)} · High {format_gold(hi)} · Now {format_gold(prices[-1])}"
  return (
    f"<svg width='{width}' height='{height}' viewBox='0 0 {width} {height}' "
    f"title='{html.escape(tooltip)}' aria-label='{html.escape(tooltip)}'>"
    f"<polyline fill='none' stroke='{stroke}' stroke-width='1.8' "
    f"stroke-linecap='round' stroke-linejoin='round' points='{poly}'/>"
    f"<circle cx='{last_x:.1f}' cy='{last_y:.1f}' r='2.4' fill='{stroke}'/>"
    "</svg>"
  )


def render_html_report(
  output_path: Path,
  region: str,
  ruleset_id: int,
  house_id: int,
  as_of: str,
  snapshots_count: int,
  budget_copper: int,
  flips: list[FlipOpportunity],
  auctionator_string: str,
  sell_peaks: list[SellPeakOpportunity] | None = None,
) -> Path:
  """Write a self-contained dark-mode HTML dashboard report with sparklines."""
  output_path.parent.mkdir(parents=True, exist_ok=True)
  sell_peaks = sell_peaks or []

  rows_html = []
  for op in flips:
    badge = f"badge-{op.confidence.lower()}"
    kind = "Commodity" if op.is_commodity else "Auction"
    vendor_tag = ""
    if op.vendor_price and op.vendor_price > op.buy_unit:
      vendor_tag = f" <span class='tag-vendor'>VENDOR +{format_gold(op.vendor_price - op.buy_unit)}</span>"
    wall_cls = "num pos" if 0 < op.wall_cost <= budget_copper else "num"
    wall_str = (
      f"{format_gold(op.wall_cost)}<br><span class='muted'>{op.wall_qty} pcs · ~{op.wall_hours:.1f}h</span>"
      if op.wall_cost > 0
      else "-"
    )
    quant_meta = f"Z={op.mad_z:.1f} · {op.crossings}x" if op.crossings > 0 else op.trend
    spark = render_sparkline_svg(op.recent_prices, stroke="#3fb950" if op.trend == "ABSORBING" else "#58a6ff")
    rows_html.append(
      "<tr>"
      f"<td><strong>{html.escape(op.display_name)}</strong>{vendor_tag}"
      f"<br><span class='muted'>ID {op.item_id} · {kind} · {op.listings} listings</span></td>"
      f"<td><span class='tag'>{html.escape(op.flip_type)}</span>"
      f"<br><span class='muted'>{html.escape(quant_meta)}</span></td>"
      f"<td>{spark}</td>"
      f"<td class='num'>{format_gold(op.buy_unit)}<br><span class='muted'>{op.qty_at_min} at min</span></td>"
      f"<td class='num'>{format_gold(op.target_sell_unit)}</td>"
      f"<td class='{wall_cls}'>{wall_str}</td>"
      f"<td class='num pos'>{format_gold(op.net_profit_unit)}</td>"
      f"<td class='num pos'>{op.roi_pct:.1f}%</td>"
      f"<td class='num'>{op.est_daily_vol:.0f}/d</td>"
      f"<td class='num'>{op.recommended_qty} ({format_gold(op.total_cost)})</td>"
      f"<td class='num pos'><strong>{format_gold(op.est_daily_profit)}</strong></td>"
      f"<td><span class='badge {badge}'>{op.confidence}</span></td>"
      "</tr>"
    )
  table_body = "\n".join(rows_html) or "<tr><td colspan='12' class='muted'>No flips matched filters.</td></tr>"

  peak_rows_html = []
  for p in sell_peaks:
    spark = render_sparkline_svg(p.recent_prices, stroke="#f0883e")
    peak_rows_html.append(
      "<tr>"
      f"<td><strong>{html.escape(p.display_name)}</strong>"
      f"<br><span class='muted'>ID {p.item_id}</span></td>"
      f"<td>{spark}</td>"
      f"<td class='num pos'><strong>{format_gold(p.current_min)}</strong></td>"
      f"<td class='num'>{format_gold(p.hist_median)}</td>"
      f"<td class='num pos'>+{p.premium_pct:.1f}%</td>"
      f"<td class='num'>{p.total_qty:,}</td>"
      f"<td class='num'>{p.listings}</td>"
      "</tr>"
    )
  peaks_body = (
    "\n".join(peak_rows_html)
    or "<tr><td colspan='7' class='muted'>Need 6+ snapshots to detect sell peaks.</td></tr>"
  )

  doc = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>WoW Forever AH Flipper (Blizzard Quant)</title>
  <style>
    :root {{
      --bg: #0f1419;
      --card: #171f27;
      --border: #26323f;
      --text: #e6edf3;
      --muted: #8b98a5;
      --pos: #3fb950;
      --accent: #58a6ff;
      --warn: #f0883e;
    }}
    body {{
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
      background: var(--bg);
      color: var(--text);
      margin: 0;
      padding: 24px;
      line-height: 1.45;
    }}
    .wrap {{ max-width: 1360px; margin: 0 auto; }}
    h1 {{ margin: 0 0 6px; font-size: 24px; }}
    h2 {{ margin: 28px 0 12px; font-size: 18px; color: var(--accent); }}
    h2.sell {{ color: var(--warn); }}
    .meta {{ color: var(--muted); margin-bottom: 20px; font-size: 14px; }}
    .card {{
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 16px;
      margin-bottom: 20px;
      overflow-x: auto;
    }}
    table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
    th, td {{ padding: 10px 8px; border-bottom: 1px solid var(--border); text-align: left; vertical-align: middle; }}
    th {{ color: var(--muted); font-weight: 600; font-size: 12px; text-transform: uppercase; }}
    .num {{ text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }}
    .pos {{ color: var(--pos); }}
    .muted {{ color: var(--muted); font-size: 12px; }}
    .tag {{
      background: #1f2d3d;
      color: var(--accent);
      padding: 2px 6px;
      border-radius: 4px;
      font-size: 11px;
    }}
    .tag-vendor {{
      background: #143620;
      color: #3fb950;
      padding: 2px 6px;
      border-radius: 4px;
      font-size: 11px;
      margin-left: 4px;
    }}
    .badge {{ padding: 2px 7px; border-radius: 999px; font-size: 11px; font-weight: 600; }}
    .badge-high {{ background: #143620; color: #3fb950; }}
    .badge-medium {{ background: #362c14; color: #d29922; }}
    .badge-low {{ background: #2d2326; color: #f85149; }}
    textarea {{
      width: 100%;
      min-height: 90px;
      background: #0b0f14;
      color: var(--text);
      border: 1px solid var(--border);
      border-radius: 6px;
      padding: 10px;
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      font-size: 12px;
      box-sizing: border-box;
    }}
    button {{
      margin-top: 8px;
      background: var(--accent);
      color: #0b0f14;
      border: 0;
      border-radius: 6px;
      padding: 8px 14px;
      font-weight: 600;
      cursor: pointer;
    }}
  </style>
</head>
<body>
  <div class="wrap">
    <h1>WoW Forever AH Flipper — Blizzard Quant Engine</h1>
    <div class="meta">
      Region: <strong>{html.escape(region.upper())}</strong> |
      Ruleset: <strong>{ruleset_id}</strong> |
      House: <strong>#{house_id}</strong> |
      Snapshots in DB: <strong>{snapshots_count}</strong> |
      Latest: <strong>{html.escape(as_of)}</strong> |
      Budget: <strong>{format_gold(budget_copper)}</strong>
    </div>

    <h2>1. Buy Signals (Quant MAD Z-Score + EWMA + Oscillator)</h2>
    <div class="card">
      <table>
        <thead>
          <tr>
            <th>Item</th>
            <th>Strategy</th>
            <th>12h Trend</th>
            <th class="num">Buy</th>
            <th class="num">Target Sell</th>
            <th class="num">Wall Cost</th>
            <th class="num">Net / Unit</th>
            <th class="num">ROI</th>
            <th class="num">Est. Vol</th>
            <th class="num">Rec. Buy</th>
            <th class="num">Est. Daily Profit</th>
            <th>Conf.</th>
          </tr>
        </thead>
        <tbody>{table_body}</tbody>
      </table>
    </div>

    <h2 class="sell">2. Sell Peaks (Best Items to Sell / Farm Right Now)</h2>
    <div class="card">
      <table>
        <thead>
          <tr>
            <th>Item</th>
            <th>12h Trend</th>
            <th class="num">Now</th>
            <th class="num">Hist. Median</th>
            <th class="num">Premium</th>
            <th class="num">Available Qty</th>
            <th class="num">Listings</th>
          </tr>
        </thead>
        <tbody>{peaks_body}</tbody>
      </table>
    </div>

    <h2>3. Auctionator Shopping List Import</h2>
    <div class="card">
      <textarea id="aucStr" readonly>{html.escape(auctionator_string)}</textarea>
      <button onclick="navigator.clipboard.writeText(document.getElementById('aucStr').value); this.textContent='Copied!';">
        Copy Auctionator String
      </button>
    </div>
  </div>
</body>
</html>
"""
  output_path.write_text(doc, encoding="utf-8")
  return output_path
