# WoW Forever AH Flipper

Zero-dependency Python 3 tool for monitoring **World of Warcraft: Forever** Auction Houses directly through the official **Blizzard Game Data API** (`dynamic-forever-*`).

It downloads full hourly commodity and auction order books, stores historical depth metrics in SQLite, detects thin-wall resets and market dips, resolves official Russian (`ruRU`) or English (`enUS`) item names, tracks personal P&L, and exports ready-to-paste **Auctionator** shopping lists.

## Key Features
- **Direct Official Blizzard API:** Uses OAuth2 Client Credentials (`oauth.battle.net`), `gzip` transfers, automatic `401` token refresh / `429`/`5xx` retries, and `If-Modified-Since` (`304 Not Modified`) polling.
- **Full Order-Book Depth:** Aggregates hundreds of thousands of raw auction lots into per-item metrics (`min_unit`, `qty_at_min`, `p10_unit`, quantity-weighted `median_unit`, and exact `reset_cost_to_median`).
- **Anti-Manipulation Safeguards:**
  - Defaults to stackable **commodities** to avoid random-suffix BoE gear traps (`--include-gear` is opt-in).
  - Ignores 1–2 unit lowball bait listings when `p10` sits significantly higher.
  - Uses weighted average wall cost for `THIN_WALL_RESET` ROI calculations.
  - Automatically applies 5% faction AH cut or 15% Blackwater neutral AH cut.
- **Quant Statistical Engine (12+ Snapshots):**
  - Uses **MAD Modified Z-Score** (`M <= -1.0`) to detect genuine dips scaled to each item's volatility.
  - Uses **EWMA** (`alpha=0.25`) capped by historical median as a realistic `Target Sell`.
  - Requires proven **mean-reversion oscillation** (`>= 3` median crossings) and wall-absorption safety (`<= 25%` of total supply).
  - Detects **Sell Peaks** (items currently trading +20% to +250% above their historical median).
- **Walk-Forward Backtesting (`cli.py backtest`):** Empirically measures LIFO Win Rate, Target Hit Rate, and Median ROI across `+1h/+3h/+6h/+12h` horizons directly on your collected SQLite database.
- **Russian (`ruRU`) & English Localization:** Resolves official WoW Forever item names (`dataEnv=16`) and verified NPC vendor sell prices via Wowhead tooltips, cached permanently in SQLite.
- **Outputs:** Aligned terminal tables, self-contained dark-mode HTML dashboard (`reports/latest_report.html`) with inline **12h SVG Sparklines** and Sell Peaks table, one-click **Auctionator** import string, and personal trade P&L tracker.

## Project Structure
```text
wow_ah_flipper/
  cli.py                     # CLI entry point (houses, collect, analyze, run, trade, schedule)
  .env.example               # Environment configuration template
  ah_flipper/
    blizzard_api.py          # Blizzard OAuth2 + WoW Forever dynamic ruleset client
    config.py                # Stdlib .env loader
    orderbook.py             # Order-book aggregator, strategies, Auctionator export
    localization.py          # ruRU/enUS Wowhead Forever (dataEnv=16) resolver + vendor check
    storage.py               # SQLite schema for snapshots, orderbook history, locales, P&L
    formatter.py             # Terminal tables & HTML dashboard generator
  tests/
    test_blizzard.py         # Unit tests
```

## Security & ToS Compliance
- Uses **Blizzard's official Game Data API** (read-only public game data; no access to your Battle.net account, characters, gold, or mail).
- Does **not** interact with the WoW game client, read memory, or automate in-game clicks. All in-game purchases and postings are performed manually via legal addons such as **Auctionator**.
- `.env`, `data/`, and `reports/` are excluded in `.gitignore` so credentials and local databases are never committed.

## Quick Start

### 1. Create Blizzard API Credentials
1. Sign in at `https://develop.battle.net/access/clients` and click **Create Client**.
2. Set any unique client name, Redirect URL `http://localhost`, check **I do not have a service URL for this client**, and describe your personal price-tracking usage.
3. Copy your **Client ID** and **Client Secret**.

### 2. Configure `.env`
```bash
cp .env.example .env
chmod 600 .env
```
Fill in `BLIZZARD_CLIENT_ID`, `BLIZZARD_CLIENT_SECRET`, `BLIZZARD_REGION`, `BLIZZARD_RULESET_ID`, and `BLIZZARD_HOUSE_ID`.

#### WoW Forever Ruleset & House IDs
| Ruleset | `BLIZZARD_RULESET_ID` | Alliance `HOUSE_ID` | Horde `HOUSE_ID` | Blackwater (15% fee) |
|---|---:|---:|---:|---:|
| PvP | `1` | `110` | `113` | `116` |
| Normal | `2` | `111` | `114` | `117` |
| Hardcore | `4` | `112` | `115` | `118` |
| RP | `3` | `119` | `120` | `121` |
| RP-PvP | `15` | `123` | `124` | `125` |

### 3. Run the CLI
```bash
# List auction houses for your configured ruleset
python3 cli.py houses

# Download the latest hourly snapshot into SQLite (skips on HTTP 304)
python3 cli.py collect

# Analyze locally stored snapshots and generate HTML dashboard + Auctionator list
python3 cli.py analyze --budget 500 --lang ru

# Collect + analyze in a single command
python3 cli.py run --budget 500 --lang ru

# Run walk-forward backtest on your collected SQLite history
python3 cli.py backtest --budget 50 --horizons 1,3,6,12

# Foreground auto-collector (polls every hour at XX:38 with 30s retry on 304; stops on Ctrl+C)
python3 cli.py watch --analyze --budget 500

# Open the generated HTML dashboard (macOS)
open reports/latest_report.html
```

Useful flags for `analyze` / `run`:
- `--budget 500` — trading bankroll in gold (caps single-item allocation to 20–25% of budget)
- `--min-roi 15` — minimum net ROI % after AH cut
- `--lang ru` or `--lang en` — item localization (default: `ru`)
- `--include-gear` — include non-commodity gear/recipes in addition to stackable commodities
- `--fee 0.15` — override AH cut (auto-detected as `0.05` for faction AHs and `0.15` for Blackwater)

### 4. Personal Trade Ledger (P&L)
```bash
python3 cli.py trade add --item "Арканитовый слиток" --side buy --qty 5 --price 28.5
python3 cli.py trade add --item "Арканитовый слиток" --side sell --qty 5 --price 33.0
python3 cli.py trade pnl
```

### 5. Hourly Background Collection on macOS (`launchd`)
Accumulating 12+ hourly snapshots enables `MARKET_DIP` detection and volume-delta turnover estimates:
```bash
python3 cli.py schedule > ~/Library/LaunchAgents/com.local.wow-ah-flipper.collector.plist
launchctl load ~/Library/LaunchAgents/com.local.wow-ah-flipper.collector.plist
```
To stop the background collector:
```bash
launchctl unload ~/Library/LaunchAgents/com.local.wow-ah-flipper.collector.plist
```

## Running Tests
```bash
python3 -m unittest discover -s tests -v
```
