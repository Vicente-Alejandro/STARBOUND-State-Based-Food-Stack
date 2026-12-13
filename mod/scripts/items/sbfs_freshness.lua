-- State-Based Food Stack: shared discrete freshness engine.
--
-- Replaces continuous per-second `timeToRot` drift with canonical freshness-tier
-- ceilings derived dynamically from `/items/rotting.config`. Items within the
-- same freshness tier therefore share bit-identical parameters and stack
-- natively across player inventories, hotbars, chests, and refrigerators.
--
-- Transitions between freshness tiers follow a memoryless continuous-time Markov
-- chain (CTMC) whose stage durations partition `baseTimeToRot * rottingMultiplier`
-- exactly, preserving expected shelf life across arbitrary aging intervals.

sbfsFreshness = sbfsFreshness or {}

sbfsFreshness.DEFAULT_SINGLE_STACK_LIMIT = 64
sbfsFreshness.BAR_STEPS = 12
sbfsFreshness.BAR_IMAGE_PATH = "/interface/sbfs/freshness_bar.png"

local MIN_UNIFORM_SAMPLE = 1e-12
local MAX_UNIFORM_SAMPLE = 1.0 - 1e-12

local cachedConfig = nil
local cachedSettings = nil
local cachedTiersByMaxRot = {}
local cachedItemMeta = {}
local cachedRng = nil

--- Loads and normalizes `/items/rotting.config` once per script context.
function sbfsFreshness.getRottingConfig()
  if cachedConfig then
    return cachedConfig
  end

  local raw = root.assetJson("/items/rotting.config")
  local descriptions = {}

  if raw and raw.rotTimeDescriptions then
    for _, entry in ipairs(raw.rotTimeDescriptions) do
      if type(entry) == "table" and type(entry[1]) == "number" and type(entry[2]) == "string" then
        descriptions[#descriptions + 1] = { entry[1], entry[2] }
      end
    end
  end

  table.sort(descriptions, function(a, b)
    return a[1] < b[1]
  end)

  cachedConfig = {
    baseTimeToRot = (raw and raw.baseTimeToRot) or 10800,
    rottedItem = (raw and raw.rottedItem) or "rottenfood",
    rotTimeDescriptions = descriptions
  }

  return cachedConfig
end

--- Clears internal module caches (intended for test harnesses).
function sbfsFreshness.resetCaches()
  cachedConfig = nil
  cachedSettings = nil
  cachedTiersByMaxRot = {}
  cachedItemMeta = {}
  cachedRng = nil
end

--- Loads `/items/sbfs_config.json` once per script context with safe defaults.
function sbfsFreshness.getSettings()
  if cachedSettings then
    return cachedSettings
  end

  local defaults = {
    showFreshnessBar = true,
    barOffset = { 0, 6 }
  }

  local ok, raw = pcall(root.assetJson, "/items/sbfs_config.json")
  if ok and type(raw) == "table" then
    if type(raw.showFreshnessBar) == "boolean" then
      defaults.showFreshnessBar = raw.showFreshnessBar
    end
    if type(raw.barOffset) == "table" and type(raw.barOffset[1]) == "number" and type(raw.barOffset[2]) == "number" then
      defaults.barOffset = { raw.barOffset[1], raw.barOffset[2] }
    end
  end

  cachedSettings = defaults
  return cachedSettings
end

--- Returns the localized tooltip freshness description for a given `rotTime`.
function sbfsFreshness.getRotTimeDescription(rotTime)
  if not rotTime then
    return ""
  end

  local descList = sbfsFreshness.getRottingConfig().rotTimeDescriptions
  if #descList == 0 then
    return ""
  end

  for _, desc in ipairs(descList) do
    if rotTime <= desc[1] then
      return desc[2]
    end
  end

  return descList[#descList][2]
end

--- Computes the canonical integer maximum shelf life in seconds for an item.
-- Returns `nil` when `rottingMultiplier` is non-positive (non-spoiling).
function sbfsFreshness.computeMaxRotTime(rottingMultiplier)
  local multiplier = rottingMultiplier
  if multiplier == nil then
    multiplier = 1.0
  end

  if multiplier <= 0 then
    return nil
  end

  local baseTime = sbfsFreshness.getRottingConfig().baseTimeToRot
  if not baseTime or baseTime <= 0 then
    return nil
  end

  local rawMax = baseTime * multiplier
  return math.max(1, math.floor(rawMax + 0.5))
end

--- Builds and caches the ordered freshness tiers partitioning `(0, maxRotTime]`.
-- Each tier entry contains:
--   `ceiling`  : canonical integer `timeToRot` representing the tier
--   `duration` : expected residence time in seconds within the tier
--   `label`    : canonical tooltip label for the tier
function sbfsFreshness.getTiers(maxRotTime)
  local cached = cachedTiersByMaxRot[maxRotTime]
  if cached then
    return cached
  end

  local descList = sbfsFreshness.getRottingConfig().rotTimeDescriptions
  local tiers = {}
  local prevCeiling = 0

  for _, entry in ipairs(descList) do
    local threshold = math.floor(entry[1] + 0.5)
    if threshold > prevCeiling and threshold < maxRotTime then
      tiers[#tiers + 1] = {
        ceiling = threshold,
        duration = threshold - prevCeiling,
        label = entry[2]
      }
      prevCeiling = threshold
    end
  end

  tiers[#tiers + 1] = {
    ceiling = maxRotTime,
    duration = maxRotTime - prevCeiling,
    label = sbfsFreshness.getRotTimeDescription(maxRotTime)
  }

  cachedTiersByMaxRot[maxRotTime] = tiers
  return tiers
end

--- Maps any numeric `timeToRot` value onto its discrete tier index (`0` = rotted).
function sbfsFreshness.findStage(timeToRot, tiers)
  if not timeToRot or timeToRot <= 0 then
    return 0
  end

  for i = 1, #tiers do
    if timeToRot <= tiers[i].ceiling then
      return i
    end
  end

  return #tiers
end

--- Draws a uniform sample in `(0, 1)` using Starbound's entropy-seeded PRNG.
function sbfsFreshness.nextUniform()
  if not cachedRng and sb and sb.makeRandomSource then
    cachedRng = sb.makeRandomSource()
  end

  if cachedRng then
    return cachedRng:randf()
  end

  return math.random()
end

--- Simulates `aging` seconds of memoryless CTMC decay across discrete tiers.
-- Guaranteed to terminate in at most `#tiers` iterations regardless of `aging`.
function sbfsFreshness.advanceStage(stage, aging, tiers, rngFn)
  if stage <= 0 or not aging or aging <= 0 then
    return stage
  end

  local sampleUniform = rngFn or sbfsFreshness.nextUniform
  local remaining = aging

  while remaining > 0 and stage > 0 do
    local duration = tiers[stage].duration
    if duration <= 0 then
      stage = stage - 1
    else
      local u = sampleUniform()
      if u < MIN_UNIFORM_SAMPLE then
        u = MIN_UNIFORM_SAMPLE
      elseif u > MAX_UNIFORM_SAMPLE then
        u = MAX_UNIFORM_SAMPLE
      end

      local waitTime = -math.log(u) * duration
      if waitTime <= remaining then
        remaining = remaining - waitTime
        stage = stage - 1
      else
        break
      end
    end
  end

  return stage
end

--- Writes the canonical `timeToRot` and `tooltipFields.rotTimeLabel` into `parameters`
-- so freshly created and aged items in the same state remain bit-identical.
function sbfsFreshness.applyStageToParameters(parameters, stage, tiers)
  local tier = tiers[stage]
  parameters.timeToRot = tier.ceiling
  parameters.tooltipFields = parameters.tooltipFields or {}
  parameters.tooltipFields.rotTimeLabel = tier.label
  return tier.label
end

--- Raises single-stack perishable food (`maxStack == 1`) to 64 while preserving
-- any custom stack limit (`> 1` or engine default `nil`) defined by other mods.
function sbfsFreshness.applyDefaultStackLimit(config, parameters)
  local currentMax = (parameters and parameters.maxStack) or config.maxStack
  if currentMax == 1 then
    config.maxStack = sbfsFreshness.DEFAULT_SINGLE_STACK_LIMIT
    if parameters and parameters.maxStack == 1 then
      parameters.maxStack = nil
    end
  end
end

--- Resolves and caches static `rottingMultiplier` and `rottedItem` metadata by item name.
function sbfsFreshness.getItemRottingMeta(itemName)
  local cached = cachedItemMeta[itemName]
  if cached then
    return cached
  end

  local itemConfig = root.itemConfig(itemName)
  local cfg = (itemConfig and itemConfig.config) or {}
  local meta = {
    rottingMultiplier = cfg.rottingMultiplier or 1.0,
    rottedItem = cfg.rottedItem or sbfsFreshness.getRottingConfig().rottedItem
  }

  cachedItemMeta[itemName] = meta
  return meta
end

local function resolveIconPath(directory, imagePath)
  if type(imagePath) ~= "string" or imagePath == "" then
    return imagePath
  end
  if string.sub(imagePath, 1, 1) == "/" then
    return imagePath
  end
  if type(directory) == "string" and directory ~= "" then
    if string.sub(directory, -1) == "/" then
      return directory .. imagePath
    end
    return directory .. "/" .. imagePath
  end
  return imagePath
end

--- Maps a discrete stage and its tooltip label onto one of six bar color tiers.
function sbfsFreshness.resolveBarColor(stage, totalStages, label)
  local total = totalStages or 1
  local current = stage or 1
  if current >= total then
    return "emerald"
  end

  if type(label) == "string" then
    local lower = string.lower(label)
    if string.find(lower, "^red;", 1, true) then
      return "red"
    elseif string.find(lower, "^orange;", 1, true) then
      return "orange"
    elseif string.find(lower, "^yellow;", 1, true) then
      return "yellow"
    elseif string.find(lower, "^cyan;", 1, true) then
      return "lime"
    elseif string.find(lower, "^green;", 1, true) then
      return "green"
    end
  end

  local ratio = current / math.max(1, total)
  if ratio > 0.85 then
    return "emerald"
  elseif ratio > 0.68 then
    return "green"
  elseif ratio > 0.50 then
    return "lime"
  elseif ratio > 0.32 then
    return "yellow"
  elseif ratio > 0.16 then
    return "orange"
  end
  return "red"
end

--- Maps a discrete stage index onto a 1..12 pixel fill step.
function sbfsFreshness.resolveBarStep(stage, totalStages)
  if not stage or stage <= 0 or not totalStages or totalStages <= 0 then
    return 1
  end
  local step = math.floor((stage / totalStages) * sbfsFreshness.BAR_STEPS + 0.5)
  if step < 1 then
    return 1
  elseif step > sbfsFreshness.BAR_STEPS then
    return sbfsFreshness.BAR_STEPS
  end
  return step
end

--- Removes legacy `durability-bar.png` parameter overlays left behind by
-- Food Spoil Bars so pre-existing items normalize and stack cleanly.
function sbfsFreshness.stripLegacySpoilBarIcon(parameters)
  if type(parameters) ~= "table" or type(parameters.inventoryIcon) ~= "table" then
    return
  end

  for _, layer in ipairs(parameters.inventoryIcon) do
    if type(layer) == "table" and type(layer.image) == "string" then
      if string.find(layer.image, "durability-bar.png", 1, true) then
        parameters.inventoryIcon = nil
        return
      end
    end
  end
end

--- Appends the native pixel-art freshness bar overlay onto `config.inventoryIcon`
-- without mutating `parameters`, preserving bit-identical stack parameters and
-- clean uninstallation.
function sbfsFreshness.applyFreshnessBarIcon(directory, config, stage, tiers)
  local settings = sbfsFreshness.getSettings()
  if not settings.showFreshnessBar then
    return
  end

  if type(config) ~= "table" or not config.inventoryIcon or type(tiers) ~= "table" or #tiers == 0 then
    return
  end

  local safeStage = stage or #tiers
  if safeStage < 1 then
    safeStage = 1
  elseif safeStage > #tiers then
    safeStage = #tiers
  end

  local tier = tiers[safeStage]
  local color = sbfsFreshness.resolveBarColor(safeStage, #tiers, tier and tier.label)
  local step = sbfsFreshness.resolveBarStep(safeStage, #tiers)
  local offset = settings.barOffset or { 0, 6 }
  local barLayer = {
    image = string.format("%s:%s.%d", sbfsFreshness.BAR_IMAGE_PATH, color, step),
    position = { offset[1], offset[2] }
  }

  local baseIcon = config.inventoryIcon
  if type(baseIcon) == "string" then
    config.inventoryIcon = {
      { image = resolveIconPath(directory, baseIcon) },
      barLayer
    }
  elseif type(baseIcon) == "table" then
    local layers = {}
    for _, layer in ipairs(baseIcon) do
      if type(layer) == "table" and type(layer.image) == "string" then
        if not string.find(layer.image, "freshness_bar.png", 1, true) then
          local copy = {}
          for k, v in pairs(layer) do
            copy[k] = v
          end
          copy.image = resolveIconPath(directory, copy.image)
          layers[#layers + 1] = copy
        end
      else
        layers[#layers + 1] = layer
      end
    end
    layers[#layers + 1] = barLayer
    config.inventoryIcon = layers
  end
end
