require "/scripts/items/sbfs_freshness.lua"

function build(directory, config, parameters, level, seed)
  parameters = parameters or {}

  local hasAgingScripts = type(config.itemAgingScripts) == "table" and #config.itemAgingScripts > 0
  local isPerishable = hasAgingScripts or (parameters.timeToRot ~= nil)

  if isPerishable then
    sbfsFreshness.applyDefaultStackLimit(config, parameters)

    local rottingMultiplier = parameters.rottingMultiplier or config.rottingMultiplier or 1.0
    local maxRotTime = sbfsFreshness.computeMaxRotTime(rottingMultiplier)

    if maxRotTime then
      local tiers = sbfsFreshness.getTiers(maxRotTime)
      if parameters.timeToRot == nil then
        sbfsFreshness.applyStageToParameters(parameters, #tiers, tiers)
      elseif parameters.timeToRot > 0 then
        local stage = sbfsFreshness.findStage(parameters.timeToRot, tiers)
        sbfsFreshness.applyStageToParameters(parameters, stage, tiers)
      end
    end
  end

  config.tooltipFields = config.tooltipFields or {}
  config.tooltipFields.rotTimeLabel = getRotTimeDescription(parameters.timeToRot)
  -- Preserves Frackin' Universe's foodValueLabel tooltip widget while remaining
  -- a harmless no-op in vanilla Starbound's food.tooltip layout.
  config.tooltipFields.foodValueLabel = "Food: ^green;" .. (config.foodValue or 0) .. "^reset;"

  return config, parameters
end

function getRotTimeDescription(rotTime)
  return sbfsFreshness.getRotTimeDescription(rotTime)
end
