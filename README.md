# WoW Forever AH Flipper — `v5.0.0`

Desktop trading terminal, companion WoW addon (`AHFlipperSync`), interactive **Telegram Bot**, and zero-dependency Python CLI for monitoring and flipping on **World of Warcraft: Forever** Auction Houses via the official **Blizzard Game Data API** (`dynamic-forever-*` & `static-forever-*`).

## What It Can Do

### Desktop Trading App (`./start_desktop.sh`)
- **Action Center ("What to do now" — default screen):** Unified decision dashboard combining your real addon cash (with a strict 22% per-position cap), ranked multi-strategy buy opportunities (hard-filtered against falling knives), concrete per-lot advice (**REPRICE / HOLD / CUT LOSS / TOP** with 1-click price copy), addon staleness warning (`> 2h`), and 7-day strategy Win Rate stats from the built-in **Signal Journal**.
- **7–14 Day Trend Regime Engine:** Classifies every item from daily medians into `UPTREND`, `RECOVERING`, `RANGE`, `DOWNTREND`, or `CRASH` and automatically blocks buy signals on multi-day falling knives across all scanners.
- **Unified Signals Tab (`Scanner` | `1c Swings` | `Anomalies` | `Patterns`):**
  - **Quant Buy Scanner:** MAD Modified Z-Score, EWMA targets, mean-reversion oscillator, and wall-absorption limits.
  - **1c-Deposit Swings:** Zero-vendor-value (`1c` deposit) commodities safe for 24h ladder posting and free LIFO reposting.
  - **Market Anomalies:** **Below NPC Vendor**, **Supply Drain**, **Air Pocket**, and **Pump** setups.
  - **Patterns:** Detects recurring `INTRADAY` (AM→PM with Win Rate), `RESET_CYCLE`, and `WEEKDAY_PEAK` cycles.
- **Interactive Charts & Demand Flow (`ItemInspector`):**
  - **Smart Scale Modes:** `No spikes` (default outlier-clipped Y-axis so the real floor is clearly visible), `Log`, and `Full`, plus color legend, info tooltips, weekday axis labels, and backdrop/`Esc` dismiss.
  - **Position Overlays:** Shows your bought price, active AH lot, breakeven, and buy/sell trade markers directly on the chart.
  - **Buyout Flow & Bulk-Buyer Detector (est.):** Hourly `Δqty` flow chart distinguishing normal buys, bulk buyouts (`3×+`), whale resets (`+15%` price jump), and new listings (filtering out same-hour price-crash cancellations).
  - **UTC+2 Buy/Sell Heatmap** and **3-Step Auto-Ladder Calculator**.
- **Portfolio & Auto-Sync (`AHFlipperSync` WoW Addon):**
  - One-click addon installer directly into `_forever_/Interface/AddOns/AHFlipperSync` (auto-detects WoW `## Interface:` version).
  - Passively syncs gold, mailbox, bags, bank, active AH lots, purchases, and sales (including sold-flag capture, item-name resolution, and inferred-sale fallback) via read-only `SavedVariables/AHFlipperSync.lua`.
  - Persistent **Trade History** with deduplication, 24h/7d realized profit summary, and strict FIFO memory caps (`500` buys + `500` sales in Lua, `2,000` trades in SQLite).
- **Search & Charts Tab:** Fast RU/EN search (Cyrillic case-insensitive, multi-word, item ID) with live **Blizzard Item Search API** fallback and 1-click full catalog indexing.
- **Favorites Watchlist:** Sortable table with Blizzard icons, vendor/deposit hover tooltips, category chips, and 1-click Copy Name.
- **Live Console Drawer, Notifications & Self-Updater:**
  - Built-in live log drawer streaming `data/watch.log` via SSE alongside the macOS Terminal collector (`Data Sync: ON/OFF`), 1-second **Next Snapshot** countdown, and clean header controls (`⋯` menu).
  - Opt-in **macOS + Telegram alerts** (undercuts, favorite buy targets, stale addon sync) with 3-hour debouncing.
  - **Built-in GitHub Self-Updater:** Checks `origin` automatically (`Up to date` / `Update (+N)`), fast-forward pulls, rebuilds UI when needed, and restarts in-place.

### Interactive Telegram Bot (Optional, Zero-Dependency)
- Runs locally inside the desktop backend (no external server required, read-only, locked to your own `TELEGRAM_CHAT_ID` after `/start`).
- Works strictly **on demand** via the Telegram Menu and inline buttons:
  - `/superbuy` — strict sniper filter (`ROI ≥ 35%`, volume `≥ 400/d`, est. profit `≥ 2g`, excludes items already on your AH)
  - `/buy` — all safe cash-sized buy opportunities
  - `/lots` — active AH lots with concrete `REPRICE / HOLD / CUT LOSS / TOP` advice
  - `/status` — cash, AH value, total net worth, and goal progress
  - `/p <item name>` *(or send any item name)* — instant price, trend regime, deposit, and best buy/sell windows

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
    analytics.py             # Trend regime, troll-filtered stats, swings, anomalies, patterns, demand flow
    actions.py               # Unified Action Center (cash-sized buys & per-lot advice)
    portfolio.py             # Zero-dependency Lua SavedVariables parser, addon installer & Portfolio engine
    telegram_bot.py          # Zero-dependency Telegram bot (/superbuy, /buy, /lots, /status, /p)
    notifier.py              # Debounced macOS + Telegram alert evaluator
    updater.py               # GitHub self-updater (check, ff-only pull, UI rebuild)
    localization.py          # ruRU/enUS resolver + vendor price verification
    formatter.py             # Terminal tables & HTML dashboard generator
  desktop/
    backend/server.py        # Zero-dependency HTTP/SSE local API server
    ui/                      # React + Vite + Tailwind + Recharts UI
    src-tauri/               # Tauri v2 macOS desktop shell
  wow_addon/
    AHFlipperSync/           # Passive WoW Forever addon (gold, bags, bank, mail, AH lots, buys & sales)
  tests/                     # Automated TDD unit test suite (75+ tests)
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

Optional (for Telegram bot): add `TELEGRAM_BOT_TOKEN=<your_botfather_token>` to `.env`, restart the app, and send `/start` to your bot — your `TELEGRAM_CHAT_ID` is linked automatically.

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
