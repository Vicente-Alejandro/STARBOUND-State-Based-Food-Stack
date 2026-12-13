require "/scripts/items/sbfs_freshness.lua"

function ageItem(baseItem, aging)
  if not baseItem or not baseItem.parameters or baseItem.parameters.timeToRot == nil then
    return baseItem
  end

  local meta = sbfsFreshness.getItemRottingMeta(baseItem.name)
  local rottingMultiplier = baseItem.parameters.rottingMultiplier or meta.rottingMultiplier or 1.0
  local maxRotTime = sbfsFreshness.computeMaxRotTime(rottingMultiplier)

  if not maxRotTime then
    return baseItem
  end

  local tiers = sbfsFreshness.getTiers(maxRotTime)
  local stage = sbfsFreshness.findStage(baseItem.parameters.timeToRot, tiers)

  if stage > 0 and aging and aging > 0 then
    stage = sbfsFreshness.advanceStage(stage, aging, tiers)
  end

  if stage <= 0 then
    return {
      name = meta.rottedItem,
      count = baseItem.count,
      parameters = {}
    }
  end

  sbfsFreshness.stripLegacySpoilBarIcon(baseItem.parameters)
  sbfsFreshness.applyStageToParameters(baseItem.parameters, stage, tiers)
  return baseItem
end

function getRotTimeDescription(rotTime)
  return sbfsFreshness.getRotTimeDescription(rotTime)
end
