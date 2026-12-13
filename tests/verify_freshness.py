"""Verification suite for State-Based Food Stack.

Performs:
1. Static Lua structural and symbol-contract checks against the mod scripts.
2. Deterministic unit tests for tier partitioning, canonical parameter identity,
   maxStack preservation rules, legacy save migration, and edge cases.
3. Monte Carlo simulations validating expected shelf life conservation and
   memoryless equivalence between 10-second inventory ticks and long chest gaps.
"""

from __future__ import annotations

import json
import math
import pathlib
import random
import re
from typing import Any

PROJECT_ROOT = pathlib.Path(__file__).resolve().parent.parent
MOD_ROOT = PROJECT_ROOT / "mod"

VANILLA_ROTTING_CONFIG = {
    "baseTimeToRot": 10800,
    "rottedItem": "rottenfood",
    "rotTimeDescriptions": [
        [300, "^red;Almost too rotten to eat^reset;"],
        [1800, "^orange;Starting to smell rotten^reset;"],
        [3600, "^yellow;Will probably go bad soon^reset;"],
        [10800, "^green;Should stay fresh for awhile^reset;"],
        [999999, "^green;Extremely well preserved^reset;"],
    ],
}

FU_ROTTING_CONFIG = {
    "baseTimeToRot": 12000,
    "rottedItem": "rottenfood",
    "rotTimeDescriptions": [
        [120, "^red;Eating this would be a gamble^reset;"],
        [300, "^red;Almost too rotten to eat^reset;"],
        [700, "^orange;Starting to look gross^reset;"],
        [1800, "^orange;Starting to smell rotten^reset;"],
        [2400, "^yellow;Looks less than fresh^reset;"],
        [3600, "^yellow;Will probably go bad soon^reset;"],
        [4800, "^cyan;Still safely edible^reset;"],
        [5800, "^cyan;Looks like its still fresh^reset;"],
        [7800, "^green;Still looks delicious^reset;"],
        [10800, "^green;Should stay fresh for awhile^reset;"],
        [12000, "^green;Pristine, fresh and delicious^reset;"],
        [999999, "^green;Extremely well preserved^reset;"],
    ],
}

DEFAULT_SINGLE_STACK_LIMIT = 64
MIN_U = 1e-12
MAX_U = 1.0 - 1e-12


class FreshnessEngineModel:
    """Exact algorithmic mirror of `scripts/items/sbfs_freshness.lua`, `buildfood.lua`, and `rotting.lua`."""

    def __init__(self, rotting_config: dict[str, Any]) -> None:
        descs = sorted(
            [(entry[0], entry[1]) for entry in rotting_config["rotTimeDescriptions"]],
            key=lambda x: x[0],
        )
        self.base_time = rotting_config["baseTimeToRot"]
        self.rotted_item = rotting_config["rottedItem"]
        self.descriptions = descs

    def get_rot_description(self, rot_time: float | None) -> str:
        if rot_time is None or not self.descriptions:
            return ""
        for threshold, label in self.descriptions:
            if rot_time <= threshold:
                return label
        return self.descriptions[-1][1]

    def compute_max_rot_time(self, rotting_multiplier: float | None) -> int | None:
        mult = 1.0 if rotting_multiplier is None else rotting_multiplier
        if mult <= 0 or self.base_time <= 0:
            return None
        return max(1, math.floor(self.base_time * mult + 0.5))

    def get_tiers(self, max_rot_time: int) -> list[dict[str, Any]]:
        tiers: list[dict[str, Any]] = []
        prev_ceiling = 0
        for raw_threshold, label in self.descriptions:
            threshold = math.floor(raw_threshold + 0.5)
            if threshold > prev_ceiling and threshold < max_rot_time:
                tiers.append(
                    {
                        "ceiling": threshold,
                        "duration": threshold - prev_ceiling,
                        "label": label,
                    }
                )
                prev_ceiling = threshold
        tiers.append(
            {
                "ceiling": max_rot_time,
                "duration": max_rot_time - prev_ceiling,
                "label": self.get_rot_description(max_rot_time),
            }
        )
        return tiers

    @staticmethod
    def find_stage(time_to_rot: float | None, tiers: list[dict[str, Any]]) -> int:
        if time_to_rot is None or time_to_rot <= 0:
            return 0
        for idx, tier in enumerate(tiers, start=1):
            if time_to_rot <= tier["ceiling"]:
                return idx
        return len(tiers)

    @staticmethod
    def advance_stage(
        stage: int,
        aging: float | None,
        tiers: list[dict[str, Any]],
        rng: random.Random,
    ) -> tuple[int, int]:
        if stage <= 0 or aging is None or aging <= 0:
            return stage, 0
        remaining = float(aging)
        iterations = 0
        while remaining > 0 and stage > 0:
            iterations += 1
            duration = tiers[stage - 1]["duration"]
            if duration <= 0:
                stage -= 1
            else:
                u = min(MAX_U, max(MIN_U, rng.random()))
                wait_time = -math.log(u) * duration
                if wait_time <= remaining:
                    remaining -= wait_time
                    stage -= 1
                else:
                    break
        return stage, iterations

    def build_food(self, config: dict[str, Any], parameters: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        cfg = dict(config)
        params = dict(parameters)
        has_aging = isinstance(cfg.get("itemAgingScripts"), list) and len(cfg["itemAgingScripts"]) > 0
        is_perishable = has_aging or ("timeToRot" in params)

        if is_perishable:
            current_max = params.get("maxStack", cfg.get("maxStack"))
            if current_max == 1:
                cfg["maxStack"] = DEFAULT_SINGLE_STACK_LIMIT
                if params.get("maxStack") == 1:
                    del params["maxStack"]

            mult = params.get("rottingMultiplier", cfg.get("rottingMultiplier", 1.0))
            max_rot = self.compute_max_rot_time(mult)
            if max_rot is not None:
                tiers = self.get_tiers(max_rot)
                if "timeToRot" not in params:
                    tier = tiers[-1]
                    params["timeToRot"] = tier["ceiling"]
                    params.setdefault("tooltipFields", {})["rotTimeLabel"] = tier["label"]
                elif params["timeToRot"] > 0:
                    stage = self.find_stage(params["timeToRot"], tiers)
                    tier = tiers[stage - 1]
                    params["timeToRot"] = tier["ceiling"]
                    params.setdefault("tooltipFields", {})["rotTimeLabel"] = tier["label"]

        cfg.setdefault("tooltipFields", {})["rotTimeLabel"] = self.get_rot_description(params.get("timeToRot"))
        cfg["tooltipFields"]["foodValueLabel"] = f"Food: ^green;{cfg.get('foodValue', 0)}^reset;"
        return cfg, params

    def age_item(
        self,
        base_item: dict[str, Any],
        aging: float,
        item_cfg: dict[str, Any],
        rng: random.Random,
    ) -> dict[str, Any]:
        params = base_item.get("parameters")
        if not params or "timeToRot" not in params or params["timeToRot"] is None:
            return base_item

        mult = params.get("rottingMultiplier", item_cfg.get("rottingMultiplier", 1.0))
        rotted_item = item_cfg.get("rottedItem", self.rotted_item)
        max_rot = self.compute_max_rot_time(mult)
        if max_rot is None:
            return base_item

        tiers = self.get_tiers(max_rot)
        stage = self.find_stage(params["timeToRot"], tiers)
        if stage > 0 and aging > 0:
            stage, _ = self.advance_stage(stage, aging, tiers, rng)

        if stage <= 0:
            return {"name": rotted_item, "count": base_item["count"], "parameters": {}}

        tier = tiers[stage - 1]
        params["timeToRot"] = tier["ceiling"]
        params.setdefault("tooltipFields", {})["rotTimeLabel"] = tier["label"]
        return base_item


def test_lua_static_audit() -> None:
    """Verify Lua block balance, requires, and exported/imported symbol parity."""
    files = {
        "sbfs": MOD_ROOT / "scripts/items/sbfs_freshness.lua",
        "buildfood": MOD_ROOT / "items/buildscripts/buildfood.lua",
        "rotting": MOD_ROOT / "scripts/items/rotting.lua",
    }
    contents = {name: path.read_text(encoding="utf-8") for name, path in files.items()}

    # Strip comments and double-quoted strings before counting Lua block tokens.
    for name, src in contents.items():
        cleaned = re.sub(r"--[^\n]*", "", src)
        cleaned = re.sub(r'"(?:\\.|[^"\\])*"', '""', cleaned)
        openers = len(re.findall(r"\b(?:function|if|for|while)\b", cleaned))
        closers = len(re.findall(r"\bend\b", cleaned))
        assert openers == closers, f"{name}: unbalanced Lua blocks (openers={openers}, closers={closers})"
        assert cleaned.count("(") == cleaned.count(")"), f"{name}: unbalanced parentheses"
        assert cleaned.count("{") == cleaned.count("}"), f"{name}: unbalanced braces"
        assert cleaned.count("[") == cleaned.count("]"), f"{name}: unbalanced brackets"

    # Verify required module path and symbol contract.
    assert 'require "/scripts/items/sbfs_freshness.lua"' in contents["buildfood"]
    assert 'require "/scripts/items/sbfs_freshness.lua"' in contents["rotting"]
    assert "DEFAULT_SINGLE_STACK_LIMIT = 64" in contents["sbfs"]

    defined_funcs = set(re.findall(r"function\s+sbfsFreshness\.(\w+)\s*\(", contents["sbfs"]))
    called_funcs = set(re.findall(r"sbfsFreshness\.(\w+)\s*\(", contents["buildfood"] + "\n" + contents["rotting"]))
    missing = called_funcs - defined_funcs
    assert not missing, f"Undefined sbfsFreshness functions referenced: {missing}"
    print("[PASS] Static Lua structural and symbol-contract audit")


def test_tier_partitioning_and_conservation() -> None:
    """Ensure tier durations partition maxRotTime exactly across vanilla, FU, and multipliers."""
    vanilla = FreshnessEngineModel(VANILLA_ROTTING_CONFIG)
    fu = FreshnessEngineModel(FU_ROTTING_CONFIG)

    cases = [
        ("Vanilla 1.0x", vanilla, 1.0, 4, 10800),
        ("Vanilla 2.0x preserved", vanilla, 2.0, 5, 21600),
        ("Vanilla 0.25x fast", vanilla, 0.25, 3, 2700),
        ("FU 1.0x", fu, 1.0, 11, 12000),
        ("FU 2.0x preserved", fu, 2.0, 12, 24000),
        ("FU 0.25x fast", fu, 0.25, 6, 3000),
    ]

    for label, engine, mult, expected_tiers, expected_total in cases:
        max_rot = engine.compute_max_rot_time(mult)
        assert max_rot == expected_total, f"{label}: expected {expected_total}, got {max_rot}"
        tiers = engine.get_tiers(max_rot)
        assert len(tiers) == expected_tiers, f"{label}: expected {expected_tiers} tiers, got {len(tiers)}"
        total_duration = sum(t["duration"] for t in tiers)
        assert total_duration == expected_total, f"{label}: duration sum {total_duration} != {expected_total}"
        assert all(t["duration"] > 0 for t in tiers), f"{label}: non-positive tier duration"
        # Idempotence: every ceiling maps back onto its own stage.
        for idx, t in enumerate(tiers, start=1):
            assert engine.find_stage(t["ceiling"], tiers) == idx
    print("[PASS] Tier partitioning and exact shelf-life conservation")


def test_max_stack_preservation_and_parameter_identity() -> None:
    """Verify Option A maxStack rules and exact parameter equality for native stacking."""
    fu = FreshnessEngineModel(FU_ROTTING_CONFIG)
    rng = random.Random(42)

    # 1 -> 64 for single-stack perishable food.
    cfg1, params1 = fu.build_food(
        {"itemName": "bakedpotato", "maxStack": 1, "foodValue": 20, "itemAgingScripts": ["/scripts/items/rotting.lua"]},
        {},
    )
    assert cfg1["maxStack"] == 64
    assert cfg1["tooltipFields"]["foodValueLabel"] == "Food: ^green;20^reset;"

    # Preserve existing limits > 1 or nil (1000 default).
    for existing in (10, 20, 99, 100, 1000, None):
        raw_cfg: dict[str, Any] = {"itemName": "testfood", "itemAgingScripts": ["/scripts/items/rotting.lua"]}
        if existing is not None:
            raw_cfg["maxStack"] = existing
        out_cfg, _ = fu.build_food(raw_cfg, {})
        assert out_cfg.get("maxStack") == existing, f"Expected maxStack={existing}, got {out_cfg.get('maxStack')}"

    # Non-perishable item with maxStack == 1 must remain untouched.
    non_perish_cfg, non_perish_params = fu.build_food({"itemName": "bandage", "maxStack": 1}, {})
    assert non_perish_cfg["maxStack"] == 1
    assert "timeToRot" not in non_perish_params

    # parameters.maxStack == 1 should be normalized cleanly out of parameters.
    cfg_pm, params_pm = fu.build_food(
        {"itemName": "cookedmeat", "maxStack": 1, "itemAgingScripts": ["/scripts/items/rotting.lua"]},
        {"maxStack": 1},
    )
    assert cfg_pm["maxStack"] == 64
    assert "maxStack" not in params_pm

    # Freshly created item, aged item (same state), and migrated legacy save item MUST have identical parameters.
    legacy_cfg, legacy_params = fu.build_food(
        {"itemName": "bakedpotato", "maxStack": 1, "itemAgingScripts": ["/scripts/items/rotting.lua"]},
        {"timeToRot": 11432.5189},
    )
    assert legacy_cfg["maxStack"] == 64
    assert params1 == legacy_params, f"Fresh vs legacy mismatch: {params1} vs {legacy_params}"

    # Aging with aging=0 (refrigerator) must preserve exact parameter equality.
    item_desc = {"name": "bakedpotato", "count": 5, "parameters": dict(params1)}
    aged_fridge = fu.age_item(item_desc, 0.0, {"rottingMultiplier": 1.0}, rng)
    assert aged_fridge["parameters"] == params1
    print("[PASS] maxStack preservation rules and bit-identical parameter stacking contract")


def test_edge_cases() -> None:
    """Verify safety against zero/negative multipliers, huge aging deltas, and nil/rotted items."""
    vanilla = FreshnessEngineModel(VANILLA_ROTTING_CONFIG)
    rng = random.Random(123)

    # Non-spoiling (rottingMultiplier = 0)
    assert vanilla.compute_max_rot_time(0.0) is None
    item_no_rot = {"name": "canned", "count": 3, "parameters": {"timeToRot": 5000, "rottingMultiplier": 0.0}}
    out = vanilla.age_item(item_no_rot, 999999.0, {"rottingMultiplier": 0.0}, rng)
    assert out["name"] == "canned" and out["parameters"]["timeToRot"] == 5000

    # Already rotted (timeToRot <= 0)
    item_rotted = {"name": "custommeal", "count": 12, "parameters": {"timeToRot": 0}}
    out_rot = vanilla.age_item(item_rotted, 10.0, {"rottingMultiplier": 1.0, "rottedItem": "customrot"}, rng)
    assert out_rot == {"name": "customrot", "count": 12, "parameters": {}}

    # Missing timeToRot
    item_nil = {"name": "water", "count": 1, "parameters": {}}
    assert vanilla.age_item(item_nil, 100.0, {}, rng) is item_nil

    # Massive chest aging delta terminates in at most #tiers iterations
    tiers = vanilla.get_tiers(10800)
    final_stage, iters = vanilla.advance_stage(len(tiers), 1e9, tiers, rng)
    assert final_stage == 0
    assert iters <= len(tiers), f"Too many iterations: {iters}"

    # Legacy item with timeToRot > maxRotTime clamps to top tier cleanly
    assert vanilla.find_stage(999999.0, tiers) == len(tiers)
    print("[PASS] Edge cases (fridge pause, huge aging, custom rottedItem, nil/zero guards)")


def test_monte_carlo_shelf_life_and_memorylessness() -> None:
    """Confirm empirical expected shelf life and exact 10s-tick vs 3600s-jump equivalence."""
    rng = random.Random(20261212)
    trials = 40_000

    scenarios = [
        ("Vanilla 1.0x (10800s)", FreshnessEngineModel(VANILLA_ROTTING_CONFIG), 1.0, 10800.0),
        ("Vanilla 2.0x (21600s)", FreshnessEngineModel(VANILLA_ROTTING_CONFIG), 2.0, 21600.0),
        ("FU 1.0x (12000s)", FreshnessEngineModel(FU_ROTTING_CONFIG), 1.0, 12000.0),
        ("FU 0.25x (3000s)", FreshnessEngineModel(FU_ROTTING_CONFIG), 0.25, 3000.0),
    ]

    for label, engine, mult, expected_mean in scenarios:
        max_rot = engine.compute_max_rot_time(mult)
        assert max_rot is not None
        tiers = engine.get_tiers(max_rot)
        total_time = 0.0
        for _ in range(trials):
            # Sample exact absorption time of the CTMC from top stage down to 0
            elapsed = 0.0
            for tier in reversed(tiers):
                u = min(MAX_U, max(MIN_U, rng.random()))
                elapsed += -math.log(u) * tier["duration"]
            total_time += elapsed
        empirical_mean = total_time / trials
        rel_err = abs(empirical_mean - expected_mean) / expected_mean
        assert rel_err < 0.015, f"{label}: empirical mean {empirical_mean:.1f}s vs expected {expected_mean:.1f}s ({rel_err:.3%})"
        print(f"  [OK] {label}: empirical mean = {empirical_mean:.1f}s (error {rel_err:.2%})")

    # Memorylessness check: 360 ticks of 10s vs 1 tick of 3600s on FU 11-tier food
    fu = FreshnessEngineModel(FU_ROTTING_CONFIG)
    tiers = fu.get_tiers(12000)
    dist_chunked = [0] * (len(tiers) + 1)
    dist_single = [0] * (len(tiers) + 1)
    compare_trials = 25_000

    for _ in range(compare_trials):
        s_chunk = len(tiers)
        for _ in range(360):
            s_chunk, _ = fu.advance_stage(s_chunk, 10.0, tiers, rng)
            if s_chunk == 0:
                break
        dist_chunked[s_chunk] += 1

        s_single, _ = fu.advance_stage(len(tiers), 3600.0, tiers, rng)
        dist_single[s_single] += 1

    max_diff = max(abs(a - b) / compare_trials for a, b in zip(dist_chunked, dist_single))
    assert max_diff < 0.012, f"Chunked vs single-step distribution diverged: max_diff={max_diff:.4f}"
    print(f"  [OK] Memorylessness (360x10s vs 1x3600s): max tier probability diff = {max_diff:.4f}")
    print("[PASS] Monte Carlo shelf-life and memorylessness verification")


def resolve_bar_color(stage: int, total_stages: int, label: str | None) -> str:
    if stage >= total_stages:
        return "emerald"
    if isinstance(label, str):
        low = label.lower()
        for tag, color in (("^red;", "red"), ("^orange;", "orange"), ("^yellow;", "yellow"), ("^cyan;", "lime"), ("^green;", "green")):
            if tag in low:
                return color
    ratio = stage / max(1, total_stages)
    if ratio > 0.85:
        return "emerald"
    if ratio > 0.68:
        return "green"
    if ratio > 0.50:
        return "lime"
    if ratio > 0.32:
        return "yellow"
    if ratio > 0.16:
        return "orange"
    return "red"


def resolve_bar_step(stage: int, total_stages: int) -> int:
    if stage <= 0 or total_stages <= 0:
        return 1
    return max(1, min(12, math.floor((stage / total_stages) * 12 + 0.5)))


def strip_legacy_spoil_bar(parameters: dict[str, Any]) -> None:
    inv = parameters.get("inventoryIcon")
    if isinstance(inv, list):
        for layer in inv:
            if isinstance(layer, dict) and isinstance(layer.get("image"), str) and "durability-bar.png" in layer["image"]:
                del parameters["inventoryIcon"]
                return


def test_freshness_bar_assets_and_mapping() -> None:
    """Verify freshness bar spritesheet, frames manifest, sbfs_config.json, and color/step mappings."""
    cfg = json.loads((MOD_ROOT / "items/sbfs_config.json").read_text(encoding="utf-8"))
    assert cfg["showFreshnessBar"] is True
    assert cfg["barOffset"] == [0, 6]

    meta = json.loads((MOD_ROOT / "_metadata").read_text(encoding="utf-8"))
    assert meta["version"] == "1.1.0"
    assert "food_spoil_bars" in meta["includes"]

    frames_data = json.loads((MOD_ROOT / "interface/sbfs/freshness_bar.frames").read_text(encoding="utf-8"))
    grid = frames_data["frameGrid"]
    assert grid["size"] == [14, 4]
    assert grid["dimensions"] == [12, 6]
    all_frames = {name for row in grid["names"] for name in row}
    assert len(all_frames) == 72

    png_path = MOD_ROOT / "interface/sbfs/freshness_bar.png"
    assert png_path.exists() and png_path.stat().st_size > 0

    # Vanilla 4-tier progression: emerald.12 -> yellow.9 -> orange.6 -> red.3
    vanilla = FreshnessEngineModel(VANILLA_ROTTING_CONFIG)
    v_tiers = vanilla.get_tiers(10800)
    v_frames = [f"{resolve_bar_color(i, len(v_tiers), t['label'])}.{resolve_bar_step(i, len(v_tiers))}" for i, t in enumerate(v_tiers, 1)]
    assert v_frames == ["red.3", "orange.6", "yellow.9", "emerald.12"], f"Unexpected Vanilla bar frames: {v_frames}"
    assert all(f in all_frames for f in v_frames)

    # FU 11-tier progression: monotonic widths 1..12 across 6 smooth color tiers
    fu = FreshnessEngineModel(FU_ROTTING_CONFIG)
    fu_tiers = fu.get_tiers(12000)
    fu_frames = [f"{resolve_bar_color(i, len(fu_tiers), t['label'])}.{resolve_bar_step(i, len(fu_tiers))}" for i, t in enumerate(fu_tiers, 1)]
    assert fu_frames == [
        "red.1", "red.2", "orange.3", "orange.4", "yellow.5", "yellow.7",
        "lime.8", "lime.9", "green.10", "green.11", "emerald.12",
    ], f"Unexpected FU bar frames: {fu_frames}"
    assert all(f in all_frames for f in fu_frames)

    # Legacy Food Spoil Bars cleanup strips durability-bar.png while preserving custom parameter icons
    legacy_params: dict[str, Any] = {
        "timeToRot": 10800,
        "inventoryIcon": [
            {"image": "bakedpotato.png"},
            {"image": "/interface/durability-bar.png:0?scale=0.66;1;", "position": [0, -4]},
            {"image": "/interface/durability-bar.png:1?scale=0.66;1;?addmask=/interface/durability-bar.png;4;0;", "position": [0, -4]},
        ],
    }
    strip_legacy_spoil_bar(legacy_params)
    assert "inventoryIcon" not in legacy_params

    custom_params: dict[str, Any] = {"inventoryIcon": [{"image": "/custom/badge.png"}]}
    strip_legacy_spoil_bar(custom_params)
    assert "inventoryIcon" in custom_params

    print("[PASS] Freshness bar assets, 6-color/12-step Vanilla+FU mapping, and legacy Food Spoil Bars cleanup")


if __name__ == "__main__":
    test_lua_static_audit()
    test_tier_partitioning_and_conservation()
    test_max_stack_preservation_and_parameter_identity()
    test_edge_cases()
    test_freshness_bar_assets_and_mapping()
    test_monte_carlo_shelf_life_and_memorylessness()
    print("\nALL VERIFICATION CHECKS PASSED.")
