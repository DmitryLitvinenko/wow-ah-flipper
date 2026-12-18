# WoW Forever Market Notes & Event Cycles (EU PvP Horde, house=113)

Operational trading notes, recurring calendar/event patterns, and outlier-filtered price baselines observed on EU PvP Horde (`ruleset=1`, `house_id=113`).

## 1. Darkmoon Faire Cycle (First Full Week of Each Month)

* **Key turn-in items:**
  * `Glowing Scorpid Blood` (`ID 19933`) — repeatable 10x ticket turn-in
  * `Evil Bat Eye` (`ID 11404`) — repeatable 10x ticket turn-in
  * `Thorium Widget` (`ID 15994`) — engineering ticket turn-in
  * `Dense Grinding Stone` (`ID 12644`) — blacksmithing ticket turn-in
* **Observed behavior:**
  * Prices surge during Faire week (e.g., `Glowing Scorpid Blood` at `40–70s+`).
  * On the **Monday immediately after the Faire ends**, farmers and players dump leftover stock, causing sharp multi-hour drops (`40s -> 13–16s`) that trigger false-positive short-term `QUANT_DIP` alerts.
* **Trading rule:**
  * **Do not** trade post-Faire Monday crashes as 24h mean-reversion flips.
  * Either skip them for short-term flipping, or intentionally buy small positions to **bank and hold for ~3 weeks** until the next Darkmoon Faire opens.
  * Note: `Glowing Scorpid Blood` carries a high AH deposit (`~1g 41s` per 20 pcs for 24h; `~47s` for 8h) — never relist repeatedly at high prices and prefer **8h** if listing.

## 2. Raid-Reset Cycles (Blasted Lands & Winterspring Buff Materials)

* **Key items:**
  * `Snickerfang Jowl` (`ID 8391`) — used for `R.O.I.D.S.` (+25 Strength, 1h)
  * `Scorpok Pincer` (`ID 8393`) — used for `Ground Scorpok Assay` (+25 Agility, 1h)
  * `Frostmaul E'ko` (`ID 12432`) — 3x turn-in in Winterspring for `Juju Power` (+30 Strength, 30m); **AH deposit is only `1c`**, making 24h ladder posting and LIFO cancel/repost virtually free.
* **Observed behavior:**
  * Demand is evergreen and driven by melee raiders preparing for weekly lockouts.
  * Prices bottom out on low-raid days such as **Monday afternoon** (e.g., `Snickerfang Jowl` dropping to `~4s 20c` vs `~7s 45c` median as supply doubles).
  * Prices rebound sharply ahead of EU raid nights (**Wednesday, Thursday, and Sunday `19:00–21:00 UTC+2`**).
* **Trading rule:**
  * Hold or accumulate during Monday/Tuesday dips; sell into Wed/Thu/Sun pre-raid windows.
  * For `Frostmaul E'ko` (`1c` deposit), always post on **24h** in 25–30 unit ladder tiers and freely cancel/repost to match LIFO front-of-queue.

## 3. Evergreen Utility & Consumables

* **`Repair Bot` (`ID 279949`)** — WoW Forever engineering consumable (skill 140) used to repair gear and buy reagents in the open world, dungeons, and raids.
  * Normal baseline trades around `40s–46s` (with occasional shortage spikes up to `75s–99s` when AH stock drops below ~300 units, followed by crafter supply pushback).
  * Treat dips below `36s–38s` as conservative `+14–20%` flips back to `43s–45s`, not `90s` moonshots.

## 4. Seasonal & Weekly Event Calendar

* **Feast of Winter Veil (Dec 15 – Jan 2):**
  * *Key items:* `Small Egg` (`ID 6889`), `Frost Oil` (`ID 3829`), `Gyrochronatom` (`ID 4389`), `Deeprock Salt` (`ID 8150`), `Snowball` (`ID 17202`), limited Smokywood Pastures vendor recipes.
  * *Timing:* Accumulate 2–3 weeks before Dec 15; unload during the first 2–4 days of the holiday (Dec 15–19). Avoid buying hyped `Small Egg` stacks on Dec 14–15 when goblins dump into each other.
* **Stranglethorn Fishing Extravaganza (Every Sunday `14:00–16:00` server time):**
  * *Key items:* `Aquadynamic Fish Attractor`, `Bright Baubles`, `Elixir of Water Walking`, `Swiftness Potion`.
  * *Timing:* Buy Fri–Sat; sell Sunday `12:30–14:00` right before the tournament starts.
* **Upcoming Q1 Holidays:**
  * *Lunar Festival (late Jan – Feb):* Stone/blasting powder for fireworks and cloth for festive outfits.
  * *Love is in the Air (mid Feb):* Quest buff consumables (high raider demand) and dyes/cloth.
  * *Rule:* Always buy holiday materials 2–3 weeks ahead and exit aggressively before the final day.

## 5. Tracked Item Price Ranges (Outlier-Filtered)

*Methodology: 5th percentile (`Min p05`), median (`Med`), and 95th percentile (`Max p95`) of hourly `p10_unit` across `data/market.db`. Trimming the bottom/top 5% removes 1-unit bait listings and 200x troll walls.*
*Last updated: `2026-12-14` (`57` hourly snapshots on `house=113`).*

| Item | ID | Category | Min (`p05`) | Median | Max (`p95`) | Est. Vol / Day | Deposit / Notes |
| :--- | :---: | :--- | :---: | :---: | :---: | :---: | :--- |
| Glowing Scorpid Blood | `19933` | Darkmoon Faire | `16s 00c` | `38s 44c` | `70s 00c` | `6 648/d` | High deposit (`~47s` 8h / `~1g 41s` 24h per 20) |
| Evil Bat Eye | `11404` | Darkmoon Faire | `20s 94c` | `40s 48c` | `59s 96c` | `3 819/d` | Post-Faire Monday dump |
| Thorium Widget | `15994` | Darkmoon Faire | `48s 00c` | `61s 99c` | `84s 20c` | `7 362/d` | Post-Faire Monday dump |
| Dense Grinding Stone | `12644` | Darkmoon Faire | `39s 62c` | `47s 00c` | `57s 96c` | `13 561/d` | High supply (`5k+`) |
| Snickerfang Jowl | `8391` | Raid Buff (`R.O.I.D.S.`) | `4s 17c` | `7s 45c` | `11s 96c` | `3 589/d` | Buy Mon–Tue, sell Wed/Thu/Sun |
| Scorpok Pincer | `8393` | Raid Buff (`Scorpok`) | `50s 98c` | `60s 09c` | `80s 55c` | `1 727/d` | Raid-driven demand |
| Frostmaul E'ko | `12432` | Raid Buff (`Juju Power`) | `12s 75c` | `22s 90c` | `65s 69c` | `1 101/d` | **`1c` deposit** — 24h ladder + free LIFO |
| Repair Bot | `279949` | Evergreen Utility | `39s 67c` | `44s 99c` | `98s 99c` | `940/d` | Base `40–46s`; `98s` was shortage spike |
| Small Egg | `6889` | Winter Veil | `7s 00c` | `13s 49c` | `17s 03c` | `20 551/d` | Pre-hyped before Dec 15 |
| Frost Oil | `3829` | Winter Veil | `46s 99c` | `52s 99c` | `82s 89c` | `1 895/d` | Thin supply on AH |
| Gyrochronatom | `4389` | Winter Veil | `7s 80c` | `9s 49c` | `49s 77c` | `2 370/d` | Holiday quest spike |
| Deeprock Salt | `8150` | Winter Veil | `2s 64c` | `2s 99c` | `8s 00c` | `7 508/d` | Holiday + leatherworking |
| Snowball | `17202` | Winter Veil | `1s 48c` | `2s 97c` | `19s 80c` | `1 187/d` | Seasonal novelty |

## 6. Zero/1c-Deposit Swing Accumulation Strategy

Items with **no vendor sell price (`0c` / `1c` AH deposit)** — enchanting materials, E'ko, Blasted Lands lungs/jowls, Twilight Texts, Sealed Writs, and Contraband Crates — allow **risk-free multi-day swing trading**:

* **Why it works:** Posting on **24h** and canceling/reposting to claim LIFO front-of-queue costs essentially `0c`. You never bleed gold on expired auction deposits while waiting for a `+30–100%` spike.
* **Playbook:**
  1. **Accumulate gradually** in small tranches (`10–20%` of bankroll max per item) whenever price approaches `Min (p05)` (typically Mon–Tue or `02:00–06:00` / `21:00–23:00`).
  2. **Sell in 2–4 ladder tiers** on **24h** into daytime shortage (`11:00–16:00`) or pre-raid evenings (`Wed/Thu/Sun 19:00–21:00`).
  3. **Verify deposit once in-game** on custom WoW Forever items (`248xxx–279xxx`) before scaling up (some custom consumables carry high deposits despite missing tooltip vendor prices).

### Top Popular Zero/1c-Deposit Swing Candidates (`house=113`, `57` snapshots)

| Item | ID | Category | Min (`p05`) | Median | Max (`p95`) | Swing | Est. Vol / Day |
| :--- | :---: | :--- | :---: | :---: | :---: | :---: | :---: |
| Winterfall Firewater | `12820` | Raid Buff (Melee AP) | `79s 98c` | `95s 00c` | `1g 54s` | `93%` | `7 551/d` |
| Illusion Dust | `16204` | Enchanting | `14s 49c` | `16s 24c` | `24s 91c` | `72%` | `19 705/d` |
| Greater Astral Essence | `11082` | Enchanting | `29s 65c` | `33s 50c` | `79s 94c` | `170%` | `3 146/d` |
| Small Brilliant Shard | `14343` | Enchanting | `51s 90c` | `63s 69c` | `1g 89s` | `266%` | `1 513/d` |
| Encrypted Twilight Text | `20404` | Cenarion Rep Turn-In | `18s 85c` | `22s 00c` | `40s 85c` | `117%` | `4 197/d` |
| Blasted Boar Lung | `8392` | Raid Buff (`Ground Scorpok`) | `36s 92c` | `50s 26c` | `79s 99c` | `117%` | `2 080/d` |
| Frostmaul E'ko | `12432` | Raid Buff (`Juju Power`) | `12s 75c` | `22s 90c` | `65s 69c` | `415%` | `1 101/d` |
| Savory Deviate Delight | `6657` | Novelty Food | `5s 83c` | `5s 93c` | `11s 50c` | `97%` | `21 845/d` |
| Sage Tea | `249870` | Forever Consumable* | `22s 98c` | `29s 26c` | `44s 56c` | `94%` | `19 802/d` |
| Contraband Crate: Expert Cloth | `248708` | Forever Crate (`1c` dep) | `99s 11c` | `1g 22s` | `1g 40s` | `42%` | `840/d` |
| Contraband Crate: Apprentice Textiles | `248684` | Forever Crate (`1c` dep) | `15s 97c` | `21s 00c` | `40s 00c` | `150%` | `1 200/d` |
| Contraband Crate: Apprentice Curios | `248685` | Forever Crate (`1c` dep) | `1s 00c` | `5s 05c` | `19s 17c` | `1 817%` | `1 385/d` |
| Contraband Crate: Expert Ingots | `248709` | Forever Crate (`1c` dep) | `2s 14c` | `6s 13c` | `21s 00c` | `881%` | `1 311/d` |
| Sealed Artisan Writ | `262890` | Forever Writ (`1c` dep) | `2s 97c` | `4s 99c` | `8s 98c` | `202%` | `7 895/d` |
| Sealed Expert Writ | `262889` | Forever Writ (`1c` dep) | `3s 89c` | `8s 00c` | `18s 64c` | `379%` | `4 901/d` |
| Sealed Journeyman Writ | `262888` | Forever Writ (`1c` dep) | `14s 00c` | `18s 87c` | `40s 00c` | `186%` | `1 589/d` |
| Ice Thistle E'ko | `12435` | Winterspring E'ko (`1c` dep) | `10s 00c` | `14s 15c` | `1g 97s` | `1 870%` | `1 736/d` |

*\*Verify deposit in-game on custom WoW Forever consumables before posting 24h.*

## 7. Intraday EU PvP Horde Windows (Local UTC+2)

* **Best buy windows (discounts & dumps):** `17:00–19:00`, `21:00–22:30`, and overnight `02:00–06:00`.
* **Best sell windows (shortage & raid prep):** daytime `11:00–16:00` and pre-raid `19:00–20:30`.
* **Worst sell window:** late night `22:00–02:00` (especially for fish and cloth).

## 8. Risk & Posting Execution Rules

* **Position sizing:** Cap any single item at **20–25%** of total liquid gold.
* **Ladder posting:** Split large quantities into 2–4 price/quantity tiers instead of one big wall to avoid provoking competitor undercut walls.
* **LIFO matching:** On commodities with tiny deposits, match the current minimum price (LIFO puts your stack first in line) rather than undercutting. Never drop your price below live AH minimum to match an older snapshot.
* **Duration vs. deposit:** Use **24h** in the evening when deposit is negligible (`0–2s`); use **8h** whenever deposit is expensive (weapons, armor, high-vendor consumables).
