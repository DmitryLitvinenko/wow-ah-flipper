"""WoW Forever item localization (ruRU) via Wowhead tooltip API with SQLite cache."""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request
from typing import Any

from .storage import MarketStorage

WOWHEAD_TOOLTIP_URL = "https://nether.wowhead.com/tooltip/item/{item_id}?dataEnv=16&locale={locale_id}"
USER_AGENT = "wow-forever-ah-flipper/0.2"

# Wowhead locale IDs
LOCALE_IDS = {
  "en": 0,
  "ru": 7,
}

_GOLD_RE = re.compile(r'class="moneygold">(\d+)<')
_SILVER_RE = re.compile(r'class="moneysilver">(\d+)<')
_COPPER_RE = re.compile(r'class="moneycopper">(\d+)<')
_SELLPRICE_RE = re.compile(r'class="whtt-sellprice">(.*?)</div>', re.DOTALL)


def parse_wowhead_sell_price(tooltip_html: str) -> int | None:
  """Extract exact NPC vendor sell price in copper from Wowhead tooltip HTML."""
  match = _SELLPRICE_RE.search(tooltip_html)
  if not match:
    return None
  block = match.group(1)
  gold = int(m.group(1)) if (m := _GOLD_RE.search(block)) else 0
  silver = int(m.group(1)) if (m := _SILVER_RE.search(block)) else 0
  copper = int(m.group(1)) if (m := _COPPER_RE.search(block)) else 0
  total = gold * 10000 + silver * 100 + copper
  return total if total > 0 else None


class ItemLocalizer:
  """Resolves official WoW Forever localized item names and verified vendor prices."""

  def __init__(
    self,
    storage: MarketStorage,
    lang: str = "ru",
    min_interval_sec: float = 0.15,
    timeout_sec: float = 10.0,
  ) -> None:
    self.storage = storage
    self.lang = lang.lower()
    self.locale_id = LOCALE_IDS.get(self.lang, 0)
    self.min_interval_sec = min_interval_sec
    self.timeout_sec = timeout_sec
    self._last_ts = 0.0

  def _fetch_tooltip(self, item_id: int) -> dict[str, Any] | None:
    elapsed = time.monotonic() - self._last_ts
    if elapsed < self.min_interval_sec:
      time.sleep(self.min_interval_sec - elapsed)
    self._last_ts = time.monotonic()

    url = WOWHEAD_TOOLTIP_URL.format(item_id=item_id, locale_id=self.locale_id)
    req = urllib.request.Request(
      url,
      headers={
        "Accept": "application/json",
        "User-Agent": USER_AGENT,
      },
    )
    try:
      with urllib.request.urlopen(req, timeout=self.timeout_sec) as resp:
        data = json.loads(resp.read().decode("utf-8"))
        if isinstance(data, dict) and data.get("name"):
          return data
    except (urllib.error.URLError, urllib.error.HTTPError, json.JSONDecodeError, TimeoutError):
      return None
    return None

  def resolve_items(self, item_ids: list[int]) -> dict[int, dict[str, Any]]:
    """Return cached or freshly fetched {item_id: {name, vendor_price}} mapping."""
    unique_ids = sorted({int(i) for i in item_ids if int(i) > 0})
    if not unique_ids:
      return {}

    cached = self.storage.get_item_locales(unique_ids, self.lang)
    missing = [item_id for item_id in unique_ids if item_id not in cached]

    fetched: dict[int, dict[str, Any]] = {}
    for item_id in missing:
      data = self._fetch_tooltip(item_id)
      if not data:
        continue
      name = str(data.get("name") or "").strip()
      tooltip_html = str(data.get("tooltip") or "")
      vendor_price = parse_wowhead_sell_price(tooltip_html)
      if name:
        entry = {"name": name, "vendor_price": vendor_price}
        fetched[item_id] = entry
        cached[item_id] = entry

    if fetched:
      self.storage.save_item_locales(self.lang, fetched)

    return cached
