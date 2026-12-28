-- AHFlipperSync v5.2.0
-- Passive, zero-UI SavedVariables sync for AH Flipper Desktop (WoW Forever / Classic)

local ADDON_NAME = ...
local MAX_PURCHASES = 500
local MAX_SALES = 500

local frame = CreateFrame("Frame")
local pendingCommodity = nil
local lastCommodityUnitPrice = {}
local itemNameToId = {}
local requeryPending = false

local function RequestOwnedAuctionsRefresh()
  if not (C_AuctionHouse and C_AuctionHouse.QueryOwnedAuctions) then
    return
  end
  if requeryPending then return end
  requeryPending = true
  local function doQuery()
    requeryPending = false
    pcall(C_AuctionHouse.QueryOwnedAuctions, {})
  end
  if C_Timer and C_Timer.After then
    C_Timer.After(0.8, doQuery)
  else
    doQuery()
  end
end

local function GetCharKey()
  local realm = GetRealmName() or "Unknown"
  local name = UnitName("player") or "Unknown"
  return realm .. " - " .. name
end

local function EnsureDB()
  AHFlipperSyncDB = AHFlipperSyncDB or {}
  AHFlipperSyncDB.version = 3
  AHFlipperSyncDB.item_names = AHFlipperSyncDB.item_names or {}
  AHFlipperSyncDB.characters = AHFlipperSyncDB.characters or {}
  local key = GetCharKey()
  local char = AHFlipperSyncDB.characters[key]
  if not char then
    char = {
      updated_at = 0,
      money = 0,
      bags = {},
      bank = {},
      mail = { money = 0, items = {} },
      auctions = {},
      purchases = {},
      sales = {},
      seen_sales = {},
    }
    AHFlipperSyncDB.characters[key] = char
  end
  char.bags = char.bags or {}
  char.bank = char.bank or {}
  char.mail = char.mail or { money = 0, items = {} }
  char.auctions = char.auctions or {}
  char.purchases = char.purchases or {}
  char.sales = char.sales or {}
  char.seen_sales = char.seen_sales or {}
  return char
end

local function CacheItemName(itemID)
  if not itemID then return end
  if GetItemInfo then
    local name = GetItemInfo(itemID)
    if name and name ~= "" then
      itemNameToId[name] = itemID
      if AHFlipperSyncDB and AHFlipperSyncDB.item_names then
        AHFlipperSyncDB.item_names[name] = itemID
      end
    end
  end
end

local function RecordSale(tradeKey, itemID, qty, unitPrice, itemName)
  if (not itemID or itemID <= 0) and itemName then
    itemID = itemNameToId[itemName] or (AHFlipperSyncDB and AHFlipperSyncDB.item_names and AHFlipperSyncDB.item_names[itemName]) or 0
  end
  if (not itemID or itemID <= 0) and itemName and GetItemInfoInstant then
    itemID = GetItemInfoInstant(itemName)
  end
  if not qty or qty <= 0 or not unitPrice or unitPrice <= 0 then
    return
  end
  local char = EnsureDB()
  if tradeKey and char.seen_sales[tradeKey] then
    return
  end
  if tradeKey then
    char.seen_sales[tradeKey] = time()
  end
  table.insert(char.sales, {
    trade_key = tradeKey or "",
    ts = time(),
    item_id = itemID or 0,
    item_name = itemName or "",
    qty = qty,
    unit_price = math.floor(unitPrice),
  })
  while #char.sales > MAX_SALES do
    local removed = table.remove(char.sales, 1)
    if removed and removed.trade_key and removed.trade_key ~= "" then
      char.seen_sales[removed.trade_key] = nil
    end
  end
  char.updated_at = time()
end

local function GetBagNumSlots(bag)
  if C_Container and C_Container.GetContainerNumSlots then
    return C_Container.GetContainerNumSlots(bag) or 0
  end
  if GetContainerNumSlots then
    return GetContainerNumSlots(bag) or 0
  end
  return 0
end

local function GetSlotItem(bag, slot)
  if C_Container and C_Container.GetContainerItemInfo then
    local info = C_Container.GetContainerItemInfo(bag, slot)
    if not info then return nil, 0, false end
    return info.itemID, info.stackCount or 1, info.isBound or false
  end
  if GetContainerItemInfo then
    local _, count, _, _, _, _, link, _, _, itemID = GetContainerItemInfo(bag, slot)
    if not itemID and link then
      itemID = tonumber(string.match(link, "item:(%d+)"))
    end
    return itemID, count or 1, false
  end
  return nil, 0, false
end

local function ScanBags()
  local char = EnsureDB()
  local items = {}
  for bag = 0, 4 do
    local numSlots = GetBagNumSlots(bag)
    for slot = 1, numSlots do
      local itemID, count, isBound = GetSlotItem(bag, slot)
      if itemID and count > 0 and not isBound then
        items[itemID] = (items[itemID] or 0) + count
        CacheItemName(itemID)
      end
    end
  end
  char.bags = items
  char.money = GetMoney() or 0
  char.updated_at = time()
end

local function ScanBank()
  local char = EnsureDB()
  local items = {}
  local bankBags = { -1, 5, 6, 7, 8, 9, 10, 11 }
  for _, bag in ipairs(bankBags) do
    local numSlots = GetBagNumSlots(bag)
    for slot = 1, numSlots do
      local itemID, count, isBound = GetSlotItem(bag, slot)
      if itemID and count > 0 and not isBound then
        items[itemID] = (items[itemID] or 0) + count
        CacheItemName(itemID)
      end
    end
  end
  char.bank = items
  char.updated_at = time()
end

local function ScanMail()
  local char = EnsureDB()
  local totalMoney = 0
  local items = {}
  local numItems = GetInboxNumItems and GetInboxNumItems() or 0
  for i = 1, numItems do
    local _, _, _, _, money, _, daysLeft, hasItem = GetInboxHeaderInfo(i)
    if money and money > 0 then
      totalMoney = totalMoney + money
    end
    -- Detect AH sale invoices in mailbox automatically
    if GetInboxInvoiceInfo then
      local invType, itemName, playerName, bid, buyout, _, _, _, _, _, count = GetInboxInvoiceInfo(i)
      if invType == "seller" and itemName then
        local totalGross = (buyout and buyout > 0) and buyout or (bid or 0)
        local qty = (count and count > 0) and count or 1
        if totalGross > 0 then
          local unitPrice = math.floor(totalGross / qty)
          local dayBucket = math.floor((daysLeft or 0) * 10)
          local key = string.format("mail:%s:%s:%d:%d:%d", itemName, playerName or "", qty, totalGross, dayBucket)
          RecordSale(key, 0, qty, unitPrice, itemName)
        end
      end
    end
    if hasItem and hasItem > 0 then
      local maxAttach = ATTACHMENTS_MAX_RECEIVE or 16
      for a = 1, maxAttach do
        local _, itemID, _, count = GetInboxItem(i, a)
        if not itemID and GetInboxItemLink then
          local link = GetInboxItemLink(i, a)
          if link then
            itemID = tonumber(string.match(link, "item:(%d+)"))
          end
        end
        if itemID and count and count > 0 then
          items[itemID] = (items[itemID] or 0) + count
          CacheItemName(itemID)
        end
      end
    end
  end
  char.mail = { money = totalMoney, items = items }
  char.updated_at = time()
end

local function ScanOwnedAuctions()
  local char = EnsureDB()
  local list = {}

  if C_AuctionHouse and C_AuctionHouse.GetOwnedAuctions then
    local ok, owned = pcall(C_AuctionHouse.GetOwnedAuctions)
    if ok and type(owned) == "table" then
      for _, auc in ipairs(owned) do
        local itemID = auc.itemKey and auc.itemKey.itemID
        local qty = auc.quantity or 1
        local buyout = (auc.buyoutAmount and auc.buyoutAmount > 0) and auc.buyoutAmount or (auc.bidAmount or 0)
        local isSold = (auc.status == 1)
        if itemID and qty > 0 then
          CacheItemName(itemID)
          local unitPrice = buyout
          if C_AuctionHouse.GetItemKeyInfo then
            local infoOk, keyInfo = pcall(C_AuctionHouse.GetItemKeyInfo, auc.itemKey)
            if infoOk and keyInfo and keyInfo.isCommodity == false and qty > 1 and buyout > 0 then
              unitPrice = math.floor(buyout / qty)
            end
          end
          if isSold and unitPrice > 0 then
            local aid = auc.auctionID and ("auc:" .. tostring(auc.auctionID)) or string.format("auc:%d:%d:%d", itemID, qty, unitPrice)
            RecordSale(aid, itemID, qty, unitPrice, "")
          end
          table.insert(list, {
            auction_id = auc.auctionID or 0,
            item_id = itemID,
            qty = qty,
            unit_price = unitPrice,
            time_left = auc.timeLeft or 0,
            sold = isSold,
          })
        end
      end
    end
  elseif GetNumAuctionItems then
    local num = GetNumAuctionItems("owner") or 0
    for i = 1, num do
      local _, _, count, _, _, _, _, _, _, buyoutPrice, _, _, _, _, _, saleStatus, itemID = GetAuctionItemInfo("owner", i)
      if itemID and count and count > 0 and buyoutPrice and buyoutPrice > 0 then
        local unitPrice = math.floor(buyoutPrice / count)
        local isSold = (saleStatus == 1)
        if isSold then
          RecordSale(string.format("auc:%d:%d:%d", itemID, count, unitPrice), itemID, count, unitPrice, "")
        end
        table.insert(list, {
          item_id = itemID,
          qty = count,
          unit_price = unitPrice,
          time_left = GetAuctionItemTimeLeft("owner", i) or 0,
          sold = isSold,
        })
      end
    end
  end

  -- Never wipe saved auctions if AH window is already closed and API returned empty
  local ahOpen = (AuctionHouseFrame and AuctionHouseFrame:IsShown()) or (AuctionFrame and AuctionFrame:IsShown())
  if #list > 0 or ahOpen then
    char.auctions = list
  end
  char.money = GetMoney() or 0
  char.updated_at = time()
end

local function RecordPurchase(itemID, qty, unitPrice)
  if not itemID or not qty or qty <= 0 or not unitPrice or unitPrice <= 0 then
    return
  end
  local char = EnsureDB()
  table.insert(char.purchases, {
    ts = time(),
    item_id = itemID,
    qty = qty,
    unit_price = math.floor(unitPrice),
  })
  while #char.purchases > MAX_PURCHASES do
    table.remove(char.purchases, 1)
  end
  char.updated_at = time()
end

local function HookAuctionPurchases()
  if not C_AuctionHouse then return end

  if C_AuctionHouse.StartCommoditiesPurchase then
    hooksecurefunc(C_AuctionHouse, "StartCommoditiesPurchase", function(itemID, quantity)
      pendingCommodity = { item_id = itemID, qty = quantity or 1, unit_price = lastCommodityUnitPrice[itemID] or 0 }
    end)
  end

  if C_AuctionHouse.ConfirmCommoditiesPurchase then
    hooksecurefunc(C_AuctionHouse, "ConfirmCommoditiesPurchase", function(itemID, quantity)
      if not pendingCommodity or pendingCommodity.item_id ~= itemID then
        pendingCommodity = { item_id = itemID, qty = quantity or 1, unit_price = lastCommodityUnitPrice[itemID] or 0 }
      else
        pendingCommodity.qty = quantity or pendingCommodity.qty
      end
    end)
  end
end

local function FormatGold(copper)
  local g = math.floor(copper / 10000)
  local s = math.floor((copper % 10000) / 100)
  local c = copper % 100
  return string.format("%dg %ds %dc", g, s, c)
end

local function CountKeys(tbl)
  local n = 0
  for _ in pairs(tbl) do n = n + 1 end
  return n
end

local function PrintStatus()
  local char = EnsureDB()
  print(string.format(
    "|cff00e5a0[AHFlipperSync]|r %s | Bags: %d | Bank: %d | AH: %d lots | Buys: %d | Sales: %d (/reload to flush)",
    FormatGold(char.money or 0),
    CountKeys(char.bags),
    CountKeys(char.bank),
    #char.auctions,
    #char.purchases,
    #char.sales
  ))
end

frame:RegisterEvent("ADDON_LOADED")
frame:RegisterEvent("PLAYER_ENTERING_WORLD")
frame:RegisterEvent("PLAYER_MONEY")
frame:RegisterEvent("BAG_UPDATE_DELAYED")
frame:RegisterEvent("BANKFRAME_OPENED")
frame:RegisterEvent("PLAYERBANKSLOTS_CHANGED")
frame:RegisterEvent("MAIL_SHOW")
frame:RegisterEvent("MAIL_INBOX_UPDATE")
frame:RegisterEvent("AUCTION_HOUSE_SHOW")
frame:RegisterEvent("AUCTION_HOUSE_CLOSED")
frame:RegisterEvent("AUCTION_HOUSE_AUCTION_CREATED")
frame:RegisterEvent("AUCTION_CANCELED")
frame:RegisterEvent("OWNED_AUCTIONS_UPDATED")
frame:RegisterEvent("COMMODITY_PRICE_UPDATED")
frame:RegisterEvent("COMMODITY_PURCHASE_SUCCEEDED")
frame:RegisterEvent("COMMODITY_PURCHASE_FAILED")

frame:SetScript("OnEvent", function(_, event, arg1, arg2)
  if event == "ADDON_LOADED" and arg1 == ADDON_NAME then
    EnsureDB()
    HookAuctionPurchases()
  elseif event == "PLAYER_ENTERING_WORLD" or event == "BAG_UPDATE_DELAYED" or event == "PLAYER_MONEY" then
    ScanBags()
  elseif event == "BANKFRAME_OPENED" or event == "PLAYERBANKSLOTS_CHANGED" then
    ScanBank()
  elseif event == "MAIL_SHOW" or event == "MAIL_INBOX_UPDATE" then
    ScanMail()
  elseif event == "AUCTION_HOUSE_SHOW" then
    ScanBags()
    RequestOwnedAuctionsRefresh()
  elseif event == "AUCTION_HOUSE_AUCTION_CREATED" or event == "AUCTION_CANCELED" then
    ScanBags()
    RequestOwnedAuctionsRefresh()
  elseif event == "AUCTION_HOUSE_CLOSED" then
    ScanBags()
  elseif event == "OWNED_AUCTIONS_UPDATED" then
    ScanOwnedAuctions()
  elseif event == "COMMODITY_PRICE_UPDATED" then
    if pendingCommodity and arg1 and arg1 > 0 then
      pendingCommodity.unit_price = arg1
      lastCommodityUnitPrice[pendingCommodity.item_id] = arg1
    end
  elseif event == "COMMODITY_PURCHASE_SUCCEEDED" then
    if pendingCommodity then
      RecordPurchase(pendingCommodity.item_id, pendingCommodity.qty, pendingCommodity.unit_price)
      pendingCommodity = nil
    end
    ScanBags()
  elseif event == "COMMODITY_PURCHASE_FAILED" then
    pendingCommodity = nil
  end
end)

SLASH_AHFLIPPERSYNC1 = "/ahsync"
SlashCmdList["AHFLIPPERSYNC"] = function()
  ScanBags()
  if C_AuctionHouse and C_AuctionHouse.QueryOwnedAuctions then
    pcall(C_AuctionHouse.QueryOwnedAuctions, {})
  end
  PrintStatus()
end
