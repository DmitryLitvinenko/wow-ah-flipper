"""Official Blizzard Game Data API client for WoW Forever."""

from __future__ import annotations

import base64
import gzip
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any

OAUTH_TOKEN_URL = "https://oauth.battle.net/token"
USER_AGENT = "wow-forever-ah-flipper/0.3"


@dataclass(frozen=True)
class AuctionFetchResult:
  auctions: list[dict[str, Any]]
  last_modified: str
  not_modified: bool


class BlizzardForeverClient:
  """Direct client for Blizzard WoW Forever dynamic ruleset auction endpoints."""

  def __init__(
    self,
    client_id: str,
    client_secret: str,
    region: str = "eu",
    timeout_sec: float = 30.0,
  ) -> None:
    self.client_id = client_id
    self.client_secret = client_secret
    self.region = region.lower()
    self.timeout_sec = timeout_sec
    self._access_token: str | None = None
    self._token_expires_at: float = 0.0

  @property
  def api_host(self) -> str:
    return f"https://{self.region}.api.blizzard.com"

  @property
  def dynamic_namespace(self) -> str:
    return f"dynamic-forever-{self.region}"

  @property
  def static_namespace(self) -> str:
    return f"static-forever-{self.region}"

  def get_access_token(self) -> str:
    """Acquire or reuse an OAuth2 client_credentials bearer token."""
    now = time.monotonic()
    if self._access_token and now < self._token_expires_at - 60:
      return self._access_token

    raw_creds = f"{self.client_id}:{self.client_secret}".encode("utf-8")
    basic = base64.b64encode(raw_creds).decode("ascii")
    body = urllib.parse.urlencode({"grant_type": "client_credentials"}).encode("ascii")

    req = urllib.request.Request(
      OAUTH_TOKEN_URL,
      data=body,
      method="POST",
      headers={
        "Authorization": f"Basic {basic}",
        "Content-Type": "application/x-www-form-urlencoded",
        "User-Agent": USER_AGENT,
      },
    )
    try:
      with urllib.request.urlopen(req, timeout=self.timeout_sec) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
      err = exc.read().decode("utf-8", errors="replace")
      raise RuntimeError(f"Blizzard OAuth failed (HTTP {exc.code}): {err[:200]}") from exc
    except urllib.error.URLError as exc:
      raise RuntimeError(f"Blizzard OAuth network error: {exc}") from exc

    token = payload.get("access_token")
    expires_in = float(payload.get("expires_in") or 3600)
    if not token:
      raise RuntimeError(f"Blizzard OAuth did not return access_token: {payload}")

    self._access_token = str(token)
    self._token_expires_at = now + expires_in
    return self._access_token

  def _get_json(
    self,
    path: str,
    params: dict[str, Any] | None = None,
    if_modified_since: str | None = None,
    max_retries: int = 3,
  ) -> tuple[Any, str, bool]:
    query_params = {"namespace": self.dynamic_namespace}
    if params:
      query_params.update(params)

    url = f"{self.api_host}{path}?{urllib.parse.urlencode(query_params)}"

    for attempt in range(max_retries):
      token = self.get_access_token()
      headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
        "Accept-Encoding": "gzip",
        "User-Agent": USER_AGENT,
      }
      if if_modified_since:
        headers["If-Modified-Since"] = if_modified_since

      req = urllib.request.Request(url, headers=headers)
      try:
        with urllib.request.urlopen(req, timeout=self.timeout_sec) as resp:
          raw = resp.read()
          if resp.headers.get("Content-Encoding") == "gzip":
            raw = gzip.decompress(raw)
          last_modified = str(resp.headers.get("Last-Modified") or "")
          return json.loads(raw.decode("utf-8")), last_modified, False
      except urllib.error.HTTPError as exc:
        if exc.code == 304:
          return None, if_modified_since or "", True
        if exc.code == 401 and attempt < max_retries - 1:
          self._access_token = None
          self._token_expires_at = 0.0
          continue
        if exc.code in {429, 500, 502, 503, 504} and attempt < max_retries - 1:
          retry_after = exc.headers.get("Retry-After")
          wait_sec = float(retry_after) if retry_after else 2.0 * (attempt + 1)
          time.sleep(wait_sec)
          continue
        err = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Blizzard API HTTP {exc.code} for {path}: {err[:200]}") from exc
      except (urllib.error.URLError, TimeoutError) as exc:
        if attempt < max_retries - 1:
          time.sleep(2.0 * (attempt + 1))
          continue
        raise RuntimeError(f"Blizzard API network error for {path}: {exc}") from exc

    raise RuntimeError(f"Blizzard API request failed after {max_retries} attempts: {path}")

  def get_auction_houses(self, ruleset_id: int) -> list[dict[str, Any]]:
    """List auction houses for a WoW Forever ruleset."""
    data, _, _ = self._get_json(f"/data/wow/ruleset/{ruleset_id}/auctions/index")
    if isinstance(data, dict):
      return list(data.get("auctions") or [])
    return []

  def get_commodities(
    self,
    ruleset_id: int,
    house_id: int,
    if_modified_since: str | None = None,
  ) -> AuctionFetchResult:
    """Download full stackable commodity order book for a house."""
    data, last_mod, not_mod = self._get_json(
      f"/data/wow/ruleset/{ruleset_id}/auctions/{house_id}/commodities",
      if_modified_since=if_modified_since,
    )
    if not_mod:
      return AuctionFetchResult(auctions=[], last_modified=last_mod, not_modified=True)
    auctions = list((data or {}).get("auctions") or [])
    return AuctionFetchResult(auctions=auctions, last_modified=last_mod, not_modified=False)

  def get_item_metadata(self, item_id: int) -> dict[str, Any] | None:
    """Fetch official Blizzard Item & Media metadata (RU/EN names, quality, class, sell_price, icon)."""
    try:
      item, _, _ = self._get_json(
        f"/data/wow/item/{int(item_id)}",
        params={"namespace": self.static_namespace},
        max_retries=2,
      )
    except Exception:
      return None

    icon_url = ""
    try:
      media, _, _ = self._get_json(
        f"/data/wow/media/item/{int(item_id)}",
        params={"namespace": self.static_namespace},
        max_retries=2,
      )
      assets = media.get("assets") if isinstance(media, dict) else None
      if isinstance(assets, list) and assets:
        icon_url = str(assets[0].get("value") or "")
    except Exception:
      icon_url = ""

    raw_name = item.get("name") or {}
    raw_class = (item.get("item_class") or {}).get("name") or {}
    quality = str((item.get("quality") or {}).get("type") or "COMMON").upper()
    sell_price = item.get("sell_price")
    if sell_price is not None:
      sell_price = int(sell_price)

    return {
      "item_id": int(item_id),
      "name_ru": str(raw_name.get("ru_RU") or raw_name.get("en_US") or ""),
      "name_en": str(raw_name.get("en_US") or raw_name.get("en_GB") or raw_name.get("ru_RU") or ""),
      "quality": quality,
      "item_class_ru": str(raw_class.get("ru_RU") or raw_class.get("en_US") or ""),
      "item_class_en": str(raw_class.get("en_US") or raw_class.get("ru_RU") or ""),
      "sell_price": sell_price,
      "icon_url": icon_url,
    }

  def get_auctions(
    self,
    ruleset_id: int,
    house_id: int,
    if_modified_since: str | None = None,
  ) -> AuctionFetchResult:
    """Download individual non-commodity listings for a house."""
    data, last_mod, not_mod = self._get_json(
      f"/data/wow/ruleset/{ruleset_id}/auctions/{house_id}",
      if_modified_since=if_modified_since,
    )
    if not_mod:
      return AuctionFetchResult(auctions=[], last_modified=last_mod, not_modified=True)
    auctions = list((data or {}).get("auctions") or [])
    return AuctionFetchResult(auctions=auctions, last_modified=last_mod, not_modified=False)

  def get_item_metadata(self, item_id: int) -> dict[str, Any] | None:
    """Fetch official Blizzard Item & Media metadata (RU/EN names, quality, class, sell_price, icon)."""
    try:
      item, _, _ = self._get_json(
        f"/data/wow/item/{int(item_id)}",
        params={"namespace": self.static_namespace},
        max_retries=2,
      )
    except Exception:
      return None

    icon_url = ""
    try:
      media, _, _ = self._get_json(
        f"/data/wow/media/item/{int(item_id)}",
        params={"namespace": self.static_namespace},
        max_retries=2,
      )
      assets = media.get("assets") if isinstance(media, dict) else None
      if isinstance(assets, list) and assets:
        icon_url = str(assets[0].get("value") or "")
    except Exception:
      icon_url = ""

    raw_name = item.get("name") or {}
    raw_class = (item.get("item_class") or {}).get("name") or {}
    quality = str((item.get("quality") or {}).get("type") or "COMMON").upper()
    sell_price = item.get("sell_price")
    if sell_price is not None:
      sell_price = int(sell_price)

    return {
      "item_id": int(item_id),
      "name_ru": str(raw_name.get("ru_RU") or raw_name.get("en_US") or ""),
      "name_en": str(raw_name.get("en_US") or raw_name.get("en_GB") or raw_name.get("ru_RU") or ""),
      "quality": quality,
      "item_class_ru": str(raw_class.get("ru_RU") or raw_class.get("en_US") or ""),
      "item_class_en": str(raw_class.get("en_US") or raw_class.get("ru_RU") or ""),
      "sell_price": sell_price,
      "icon_url": icon_url,
    }


  def search_items_by_name(
    self,
    query: str,
    lang: str = "ru",
    limit: int = 12,
  ) -> list[dict[str, Any]]:
    """Search official Blizzard Static Item Search API by RU or EN name."""
    q = (query or "").strip()
    if len(q) < 2:
      return []
    locale_key = "ru_RU" if lang == "ru" else "en_US"
    try:
      payload, _, _ = self._get_json(
        "/data/wow/search/item",
        params={
          "namespace": self.static_namespace,
          f"name.{locale_key}": q,
          "orderby": "id",
          "_pageSize": str(max(1, min(25, int(limit)))),
        },
        max_retries=2,
      )
    except Exception:
      return []

    results = (payload or {}).get("results") or []
    out: list[dict[str, Any]] = []
    for entry in results:
      data = entry.get("data") if isinstance(entry, dict) else None
      if not isinstance(data, dict):
        continue
      iid = int(data.get("id") or 0)
      if iid <= 0:
        continue
      raw_name = data.get("name") or {}
      raw_class = (data.get("item_class") or {}).get("name") or {}
      quality = str((data.get("quality") or {}).get("type") or "COMMON").upper()
      sell_price = data.get("sell_price")
      if sell_price is not None:
        sell_price = int(sell_price)
      out.append(
        {
          "item_id": iid,
          "name_ru": str(raw_name.get("ru_RU") or raw_name.get("en_US") or ""),
          "name_en": str(raw_name.get("en_US") or raw_name.get("en_GB") or raw_name.get("ru_RU") or ""),
          "quality": quality,
          "item_class_ru": str(raw_class.get("ru_RU") or raw_class.get("en_US") or ""),
          "item_class_en": str(raw_class.get("en_US") or raw_class.get("ru_RU") or ""),
          "sell_price": sell_price,
          "icon_url": "",
        }
      )
    return out
