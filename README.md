<div align="center">

# State-Based Food Stack

**Stacks Starbound food by freshness state while preserving spoilage.**

[![Steam Workshop: 3855174454](https://img.shields.io/badge/Steam%20Workshop-3855174454-24292f?style=flat-square&logo=steam&logoColor=white)](https://steamcommunity.com/sharedfiles/filedetails/?id=3855174454)
[![Starbound: Vanilla and FU](https://img.shields.io/badge/Starbound-Vanilla%20%2B%20FU-2e7d32?style=flat-square)](./mod/_metadata)
[![Lua 5.3](https://img.shields.io/badge/Lua-5.3-0366d6?style=flat-square&logo=lua&logoColor=white)](./mod/scripts/items/sbfs_freshness.lua)
[![License: MIT](https://img.shields.io/badge/License-MIT-0366d6?style=flat-square)](./LICENSE)

Native&nbsp;stacking · Color&nbsp;freshness&nbsp;bars · Discrete&nbsp;CTMC&nbsp;decay · Preserves&nbsp;FU&nbsp;limits

</div>

---

## Overview

State-Based Food Stack replaces Starbound's per-second `timeToRot` countdown with canonical freshness tiers and color-graded pixel-art freshness bars so perishable items in the same state share identical parameters and stack natively. It raises single-stack perishable food (`maxStack: 1`) to 64 while keeping higher stack limits from Frackin' Universe and other mods intact.

<img src="workshop/showcase_comparison.png" alt="Before and after Starbound inventory grids comparing eight scattered single and small food stacks against four consolidated freshness-grouped stacks with top-edge color-graded freshness bars and four empty slots" width="838">

*(Before-and-after inventory comparison built from native Starbound sprites via `workshop/build_art.py`; verified live in Starbound 1.4 with Frackin' Universe 6.5.8 and Food Spoil Bars.)*

- Eight full slots of scattered tomatoes, baked potatoes, and cooked alien meat consolidate into four freshness-grouped slots, freeing four slots.
- Every perishable food item displays a 14x4 pixel-art freshness bar at the top edge of its icon (six color tiers from emerald to red across 12 fill widths), leaving stack counts unobstructed and distinguishing perishable food from seeds at a glance.

See [Installation](#installation).

---

## Why State-Based Food Stack

In Starbound, two inventory items stack only when `maxStack > 1` and their `parameters` tables match identically. Vanilla food subtracts a continuous float from `timeToRot` every 10 seconds (`ageItemsEvery: 10`), splitting identical items harvested seconds apart into stacks of 1, 2, or 3 even while displaying the same freshness text.

- **Canonical tier parameters.** `buildfood.lua` and `rotting.lua` both write the exact integer tier ceiling to `parameters.timeToRot` and matching text to `parameters.tooltipFields.rotTimeLabel`, so newly harvested, cooked, aged, and legacy-save items in the same tier stack natively across inventories, hotbars, chests, and refrigerators.
- **Color-graded icon freshness bars.** `buildfood.lua` composites a 14x4 pixel-art capsule (`freshness_bar.png`, 6 colors x 12 widths) onto `config.inventoryIcon` at `barOffset: [0, 6]` without mutating `parameters`, keeping bars visible above stack counts, showing freshness immediately on pickup, and stripping legacy `durability-bar.png` parameter icons left by *Food Spoil Bars*.
- **Memoryless CTMC decay.** Tier transitions sample exponential waiting times sized to each tier's width (`baseTimeToRot * rottingMultiplier`), conserving expected shelf life within 0.5% across 40,000 simulated lifecycles and yielding identical decay distributions across 10-second inventory ticks and hour-long chest intervals.
- **Preserved mod stack limits.** `sbfsFreshness.applyDefaultStackLimit` raises only perishable consumables locked at `maxStack: 1` to `64`, preserving higher limits such as Frackin' Universe's `20` (produce), `99` (meats), or `1000` (desserts).
- **Standard-only item metadata.** Items carry no custom parameter keys outside Starbound's native `timeToRot` and `tooltipFields.rotTimeLabel`, allowing clean mid-save installation and uninstallation.

| Axis | State-Based Food Stack | Traditional Food Stackers |
|---|---|---|
| Stacking trigger | Automatic in any inventory slot or container | Manual fridge button or disables rotting |
| Spoilage model | Memoryless CTMC matching expected shelf life | Exact countdown (averaged on merge) or none |
| Stack limits | Raises `maxStack: 1` to `64`; keeps limits `> 1` | Overrides all food to a fixed limit such as `1000` |

Use a manual container stacker (such as *Food Stack*) if you need strictly deterministic per-second timers, or a no-rot mod if you want spoilage removed completely.

### Non-Goals

- **No spoilage removal.** Food still degrades through every freshness tier defined in `/items/rotting.config` and turns into `rottedItem` (`rottenfood` by default) when the final tier expires.
- **No stack splitting on decay.** Starbound's `ageItem` hook returns a single item descriptor per slot, so when a stack transitions to a lower freshness tier, the full stack moves together.
- **No custom UI buttons or background player loops.** Avoiding `player.consumeItem` and `player.giveItem` prevents pickup-sound spam, toast popups, and hotbar displacement.

---

## Requirements

| Requirement | Version |
|---|---|
| Starbound | 1.4+ (Vanilla or modded) |
| Python *(optional, local tests and art script)* | 3.10+ |
| Pillow *(optional, `workshop/build_art.py` only)* | 10+ |

---

## Installation

> [!NOTE]
> Installing mid-save normalizes pre-existing perishable food onto its matching discrete freshness tier on load or first aging tick. Do not keep both the Steam Workshop subscription and a manual folder in `mods/` active at the same time.

Subscribe on the [Steam Workshop](https://steamcommunity.com/sharedfiles/filedetails/?id=3855174454), then launch Starbound and confirm in `storage/starbound.log` that `state_based_food_stack` loads after `FrackinUniverse` (when present) with zero Lua errors.

### Manual installation

Clone the repository and copy `mod/` into `<Starbound>/mods/state_based_food_stack`:

```bash
git clone https://github.com/Vicente-Alejandro/STARBOUND-State-Based-Food-Stack.git
cd STARBOUND-State-Based-Food-Stack
```

To distribute or install as a packed archive instead of a loose directory, run Starbound's bundled `asset_packer` and place the resulting `.pak` into `<Starbound>/mods/`:

```powershell
& "<Starbound>\win32\asset_packer.exe" .\mod .\dist\state_based_food_stack.pak
```

To uninstall, unsubscribe on Steam or delete the installed folder/archive from `<Starbound>/mods/`; remaining food reverts cleanly to standard continuous countdowns.

---

## Architecture

Every perishable consumable in Vanilla Starbound (210 items), Frackin' Universe (188 items), Elithian Races (31 items), and Shellguard (2 items) executes `/items/buildscripts/buildfood.lua` on instantiation and `/scripts/items/rotting.lua` on aging ticks. Both hooks delegate to a single shared Lua module (`mod/scripts/items/sbfs_freshness.lua`).

```mermaid
flowchart LR
    RC["/items/rotting.config"] --> ENG["sbfs_freshness.lua"]
    BF["buildfood.lua (init + maxStack)"] --> ENG
    RT["rotting.lua (CTMC ageItem)"] --> ENG
    ENG --> ITEM["Canonical Item Parameters"]
    ITEM --> STACK["Native Inventory Stacking"]
```

| Path | Role |
|---|---|
| `mod/_metadata` | Mod manifest, `includes: ["FrackinUniverse", "food_spoil_bars"]`, `priority: 100`, Steam ID `3855174454` |
| `mod/items/sbfs_config.json` | Bar configuration (`showFreshnessBar: true`, `barOffset: [0, 6]`), patchable by addon mods |
| `mod/interface/sbfs/freshness_bar.png` | 168x24 spritesheet (6 color tiers x 12 fill widths, 14x4 rounded capsules) + `.frames` |
| `mod/scripts/items/sbfs_freshness.lua` | Tier partitioning, `sb.makeRandomSource()` CTMC transitions, bar frame mapping, stack-limit helper |
| `mod/items/buildscripts/buildfood.lua` | Item builder hook applying freshness bars to `config.inventoryIcon`, preserving `foodValueLabel` and `maxStack > 1` |
| `mod/scripts/items/rotting.lua` | `ageItem` hook with per-item metadata cache, fridge pause (`aging <= 0`), legacy bar cleanup, and `rottedItem` conversion |
| `tests/verify_freshness.py` | Static Lua contract audit, unit tests, bar-mapping checks, and 40,000-trial Monte Carlo verifier |
| `workshop/build_bar_sprite.py` | Reproducible pixel-art generator for `freshness_bar.png` and `freshness_bar.frames` |
| `workshop/build_art.py` | Reproducible Workshop artwork generator reading `/hobo.ttf` and sprites from `packed.pak` |

---

## Compatibility

| Mod or Environment | Status | Behavior |
|---|---|---|
| Vanilla Starbound | Supported | Reads base `/items/rotting.config` tiers; raises all 210 perishable items from `maxStack: 1` to `64` and renders 4-tier freshness bars |
| Frackin' Universe | Supported | Loads after FU (`includes` + `priority: 100`); preserves all 11 tiers, `Food: X` tooltips, 6-color bars, and FU limits (`10`, `20`, `99`, `100`, `1000`) |
| Food Spoil Bars | Replaced natively | Loads safely after `food_spoil_bars`, strips legacy `durability-bar.png` parameter icons, and renders built-in color-graded bars on pickup |
| Elithian Races, Shellguard, bk3k Inventory, Quickbar Mini | Verified | Tested together in Starbound 1.4 with zero warnings or Lua exceptions in `storage/starbound.log` |
| Multiplayer | Client and server | Install on both client and server so player and container aging match |
| Rot-B-Gone, Classic Food Mechanics, Improved Food Descriptions | Incompatible | Overwrites `/items/buildscripts/buildfood.lua` or `/scripts/items/rotting.lua` |

---

## Contributing

Run the verification suite after any Lua change, and regenerate sprites or Workshop images when modifying the art generators (requires a local Starbound `packed.pak`):

```bash
python tests/verify_freshness.py
python workshop/build_bar_sprite.py
python workshop/build_art.py
```

`tests/verify_freshness.py` checks Lua block balance and symbol parity, 72-frame freshness-bar asset integrity and Vanilla/FU color mapping, legacy *Food Spoil Bars* cleanup, tier-duration conservation across multipliers (`0.25x`, `1.0x`, `2.0x`), `maxStack` preservation, edge cases (`aging <= 0`, `rottingMultiplier <= 0`, massive chest gaps), and 40,000-trial Monte Carlo shelf-life and memorylessness stability.

---

## License

[MIT](./LICENSE) — Source code and scripts are released under the MIT License. Starbound sprites and font assets referenced in Workshop preview graphics remain the property of Chucklefish Ltd.
