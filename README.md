# WoW Forever AH Flipper — `v3.4.0`

Desktop trading terminal, companion WoW addon (`AHFlipperSync`), and zero-dependency Python CLI for monitoring and flipping on **World of Warcraft: Forever** Auction Houses via the official **Blizzard Game Data API** (`dynamic-forever-*` & `static-forever-*`).

## What It Can Do

### Desktop Trading App (`./start_desktop.sh`)
- **Quant Buy Scanner:** Detects real dips via MAD Modified Z-Score, EWMA targets, mean-reversion checks, wall-absorption limits, and bait-lot filtering (`2c` outlier protection) with instant ROI slider filtering.
- **1c-Deposit Swings Scanner:** Dedicated tab for zero-vendor-value (`1c` deposit) commodities safe for 24h ladder posting and free LIFO reposting, with `p05 / Median / p95` troll-filtered corridors and range position.
- **Market Anomalies Tab:** Deterministic detection of 4 rare setups: **Below NPC Vendor**, **Supply Drain** (rapid qty drop), **Air Pocket** (thin wall to jump shelf), and **Pump** (sell-peak spikes).
- **Portfolio & Auto-Sync (`AHFlipperSync` WoW Addon):**
  - One-click addon installer directly into `_forever_/Interface/AddOns/AHFlipperSync` (auto-detects WoW `## Interface:` version).
  - Passively syncs gold, mailbox, bags, bank, active AH lots, purchases, and sales via read-only `SavedVariables/AHFlipperSync.lua`.
  - Defaults to **On Auction House** with live **UNDERCUT / TOP** badges, bought/sold prices, breakeven (5% AH fee), unrealized P&L/ROI, inline manual cost-basis overrides, and clickable **Trading / Mail / Bags / History / All** sub-tabs.
  - Persistent **Trade History** with deduplication, 24h/7d realized profit summary, and strict FIFO memory caps (`500` buys + `500` sales in Lua, `2,000` trades in SQLite).
- **Search & Charts Tab:** Dedicated search across all active items (RU/EN, Cyrillic case-insensitive, multi-word, item ID) with live **Blizzard Item Search API** fallback and 1-click full catalog indexing. Clicking any item renders the full inline **Price Curve (`Min / P10 / P25 / Median`) + Supply Bars**, **UTC+2 Buy/Sell Heatmap**, and **3-Step Auto-Ladder Calculator**.
- **Favorites Watchlist:** Unified sortable table with official Blizzard icons, quality colors, category filter chips, 1-click Copy Name for WoW AH, and popular suggestions dropdown.
- **Live Collector Controls:** Single green toggle to start/stop the macOS Terminal `cli.py watch` collector, live 1-second **Next Snapshot** countdown timer, date-range slider, RU/EN language switcher, 2 GB SQLite storage indicator, and console-safe Restart/Shutdown.

### Zero-Dependency CLI (`cli.py`)
- **Hourly Order-Book Collector (`cli.py collect` / `cli.py watch`):** Downloads full hourly commodity and auction snapshots into WAL-mode SQLite (`If-Modified-Since` / `304 Not Modified`, automatic OAuth2 token refresh & retries).
- **Walk-Forward Backtesting (`cli.py backtest`):** Empirically measures LIFO Win Rate, Target Hit Rate, and Median ROI across `+1h/+3h/+6h/+12h` horizons on your local SQLite history.
- **Standalone HTML Reports & Auctionator Export (`cli.py analyze` / `cli.py run`):** Generates dark-mode HTML reports with 12h sparklines and ready-to-paste Auctionator import strings.

## Project Structure
```text
wow_ah_flipper/
  start_desktop.sh           # Launch Desktop App (auto-prints current version, opens UI)
  install_addon.sh           # CLI helper to install AHFlipperSync into WoW _forever_
  cli.py                     # CLI entry point (houses, collect, watch, analyze, backtest, trade)
  ah_flipper/
    blizzard_api.py          # Blizzard OAuth2 + Forever AH, Item/Media & Item Search API
    storage.py               # SQLite WAL storage (snapshots, orderbook, item_meta, watchlist, portfolio_trades)
    orderbook.py             # Order-book aggregator, quant strategies, Auctionator export
    analytics.py             # Troll-filtered stats, 1c swings, anomalies, heatmaps, auto-ladder
    portfolio.py             # Zero-dependency Lua SavedVariables parser, addon installer & Portfolio engine
    localization.py          # ruRU/enUS resolver + vendor price verification
    formatter.py             # Terminal tables & HTML dashboard generator
  desktop/
    backend/server.py        # Zero-dependency HTTP/SSE local API server
    ui/                      # React + Vite + Tailwind + Recharts UI
    src-tauri/               # Tauri v2 macOS desktop shell
  wow_addon/
    AHFlipperSync/           # Passive WoW Forever addon (gold, bags, bank, mail, AH lots, buys & sales)
  tests/                     # Automated TDD unit test suite (40+ tests)
```

## Security & ToS Compliance
- Uses **Blizzard's official Game Data API** for public auction house data and item metadata.
- `AHFlipperSync` is a passive, standard WoW UI addon that only writes to `SavedVariables` on `/reload` or logout; the desktop app reads that file strictly in **read-only** mode (same pattern as TSM Desktop App).
- Does **not** read game memory, inject code, or automate in-game clicks.
- `.env`, `data/`, and `reports/` are gitignored so credentials and local databases are never committed.

## Quick Start

### 1. Configure `.env`
```bash
cp .env.example .env
chmod 600 .env
```
Fill in `BLIZZARD_CLIENT_ID`, `BLIZZARD_CLIENT_SECRET`, `BLIZZARD_REGION`, `BLIZZARD_RULESET_ID`, and `BLIZZARD_HOUSE_ID`.

| Ruleset | `BLIZZARD_RULESET_ID` | Alliance `HOUSE_ID` | Horde `HOUSE_ID` | Blackwater (15% fee) |
|---|---:|---:|---:|---:|
| PvP | `1` | `110` | `113` | `116` |
| Normal | `2` | `111` | `114` | `117` |
| Hardcore | `4` | `112` | `115` | `118` |
| RP | `3` | `119` | `120` | `121` |
| RP-PvP | `15` | `123` | `124` | `125` |

### 2. Launch the Desktop App
```bash
./start_desktop.sh
```
Inside the app:
- Click **Console: OFF → ON** to launch the hourly collector (`cli.py watch --analyze --minute 4`) in Terminal.
- Open **Portfolio** → click **Install Addon** (or run `./install_addon.sh`) → in WoW open AH/mail and run `/reload` → click **Refresh**.
- Open **Search / Charts** → click **Index all names** to cache all active item names locally.

### 3. CLI Usage
```bash
python3 cli.py collect                      # Download latest hourly snapshot
python3 cli.py watch --analyze --minute 4   # Foreground hourly auto-collector
python3 cli.py analyze --budget 83 --lang ru
python3 cli.py backtest --budget 83 --horizons 1,3,6,12
```

## Running Tests
```bash
python3 -W error::ResourceWarning -m unittest discover -s tests -v
```
