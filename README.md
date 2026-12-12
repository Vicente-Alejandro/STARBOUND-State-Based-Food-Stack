# State-Based Food Stack

[![Steam Workshop](https://img.shields.io/badge/Steam%20Workshop-Subscribe-1b2838?logo=steam&logoColor=white)](https://steamcommunity.com/sharedfiles/filedetails/?id=3855174454)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

A lightweight Starbound mod that enables **native food stacking by freshness state** without removing spoilage mechanics. Works out of the box with both **Vanilla Starbound** and **Frackin' Universe** (plus food mods that use Starbound's standard `buildfood.lua` and `rotting.lua` pipeline).

![State-Based Food Stack — Before vs After](workshop/showcase_comparison.png)

---

## The Problem

In Starbound, two inventory items can only stack if:
1. Their `maxStack` is greater than `1`, and
2. Their internal `parameters` JSON tables are **bit-for-bit identical**.

Vanilla perishable food items track remaining shelf life using a continuous floating-point `timeToRot` value that ticks down every 10 seconds (for example, `11989.94` vs `11973.12`), and most prepared meals are hardcoded to `maxStack: 1`. As a result, identical foods harvested or cooked a few seconds apart refuse to stack — even when they display the exact same freshness description.

## How It Works

**State-Based Food Stack** replaces continuous per-second drift with **canonical discrete freshness states**:

- **Dynamic Freshness Tiers:** Reads `/items/rotting.config` dynamically at runtime, automatically supporting both Vanilla's freshness tiers and Frackin' Universe's expanded 11-tier spoilage descriptions (as well as any custom `rotting.config` patches).
- **100% Native Stacking Everywhere:** Every food item in the same freshness state carries the exact same canonical integer `timeToRot` and `rotTimeLabel`. Stacks merge natively across your inventory, hotbar, chests, refrigerators, crafting output, harvest pickups, Shift+Click transfers, and the Sort button — with no extra UI buttons, no background inventory loops, and no pickup-sound spam.
- **Smart Stack-Limit Preservation:** Raises single-stack perishable food (`maxStack == 1`) up to **64**, while leaving any custom stack limit `> 1` defined by Frackin' Universe or other mods (`10`, `20`, `99`, `100`, `1000`, etc.) completely untouched.
- **Mathematically Preserved Spoilage:** Transitions from one freshness state to the next follow a memoryless continuous-time Markov chain (CTMC) whose stage durations partition `baseTimeToRot * rottingMultiplier` exactly. Expected shelf life matches vanilla/modded values identically, whether carried in your inventory (10-second ticks) or stored in an unrefrigerated chest for hours.
- **Refrigerator Safe & Legacy Save Friendly:** Refrigerated containers pause aging completely (`aging <= 0`). Pre-existing food from older saves automatically normalizes into its matching discrete freshness state on load or first tick.

---

## Frequently Asked Questions

### Can adding a nearly-spoiled item ruin a fresh stack?
No. Items in different freshness states never stack together. Within the same freshness state, there is no hidden per-second timer — every item in that state has the exact same independent probability of advancing to the next state on each aging tick (similar to Minecraft's random tick mechanic). Merging two stacks in the same freshness state neither ruins the fresher items nor resets the spoilage timer as an exploit.

### When a stack degrades, does the whole stack change state?
Yes. Starbound's `ageItem` hook returns a single item descriptor per slot, so when a stack transitions to the next freshness tier (or spoils into rotten food from the final tier), the entire stack transitions together — and can immediately stack with any other stack already in that lower tier.

### Is this safe to install or uninstall mid-playthrough?
- **Installing mid-save:** Yes. Existing food automatically snaps to its matching freshness tier and becomes stackable immediately.
- **Uninstalling mid-save:** Yes. Because the mod only uses standard `timeToRot` and `tooltipFields.rotTimeLabel` parameters (no custom items or custom parameter keys), uninstalling returns all food to standard continuous countdown behavior cleanly.

---

## Compatibility

- **Vanilla Starbound:** Fully supported.
- **Frackin' Universe:** Fully supported (`includes: ["FrackinUniverse"]`, `priority: 100`). Preserves FU's `Food: X` tooltip field, FU's 11 freshness tiers, and FU's custom stack limits (`20` for produce, `99` for meats, `1000` for applicable foods, etc.).
- **Other Food & Inventory Mods:** Compatible with Elithian Races, Shellguard, `bk3k_inventory`, Enhanced Storage, Quickbar Mini, and any mod whose perishable foods use `/items/buildscripts/buildfood.lua` and `/scripts/items/rotting.lua`.
- **Incompatibilities:** Mods that also replace `/items/buildscripts/buildfood.lua` or `/scripts/items/rotting.lua` (such as *Rot-B-Gone*, *Classic Food Mechanics*, or *Improved Food Descriptions*) will conflict depending on load order.

---

## Project Structure

```text
state-based-food-stack/
├── mod/                                 # Clean Starbound mod root (for mods/ or Mod Uploader Tool)
│   ├── _metadata                        # Mod manifest, load priority, and Steam Workshop ID
│   ├── _previewimage                    # Steam Workshop preview image (512x512 PNG)
│   ├── items/buildscripts/buildfood.lua # Stack limit preservation + canonical freshness builder
│   └── scripts/items/
│       ├── rotting.lua                  # Discrete CTMC item aging hook
│       └── sbfs_freshness.lua           # Shared freshness-tier engine
├── tests/verify_freshness.py            # Static Lua audit, unit tests, and Monte Carlo verifier
└── workshop/                            # Steam Workshop BBCode description, art generator, and gallery assets
    ├── build_art.py                     # Native Starbound pixel-art generator (reads packed.pak)
    ├── preview.png                      # Workshop cover image
    ├── showcase_comparison.png          # Before vs After showcase graphic
    ├── screenshot_ingame.jpg            # Live in-game verification screenshot (Frackin' Universe)
    └── WORKSHOP_DESCRIPTION.bbcode      # Steam Workshop listing text
```

---

## Installation

### Steam Workshop (Recommended)

Subscribe directly on the [Steam Workshop](https://steamcommunity.com/sharedfiles/filedetails/?id=3855174454).

### Manual Installation

1. Copy the `mod/` folder into your Starbound `mods/` directory and rename it to `state_based_food_stack` (or pack it with Starbound's `asset_packer.exe` into a `.pak` file inside `mods/`).
2. Launch Starbound.

> **Note:** Do not keep both the Steam Workshop subscription and a manual copy in `mods/` at the same time.

## Running Verification Tests

```bash
python tests/verify_freshness.py
```

---

## License

Source code and scripts are released under the [MIT License](LICENSE). Starbound game sprites and font assets referenced in Workshop preview graphics remain the property of Chucklefish Ltd.
