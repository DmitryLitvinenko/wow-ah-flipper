"""Lightweight .env configuration loader using Python stdlib only."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class BlizzardSettings:
  client_id: str
  client_secret: str
  region: str = "eu"
  ruleset_id: int = 2
  house_id: int = 110


def load_dotenv(env_path: Path) -> dict[str, str]:
  """Parse KEY=VALUE pairs from a .env file without mutating global env."""
  values: dict[str, str] = {}
  if not env_path.exists():
    return values

  for raw_line in env_path.read_text(encoding="utf-8").splitlines():
    line = raw_line.strip()
    if not line or line.startswith("#") or "=" not in line:
      continue
    key, val = line.split("=", 1)
    key = key.strip()
    val = val.strip().strip('"').strip("'")
    if key:
      values[key] = val
  return values


def load_blizzard_settings(base_dir: Path) -> BlizzardSettings:
  """Load Blizzard API settings from OS environment and project .env file."""
  file_env = load_dotenv(base_dir / ".env")

  def _get(name: str, default: str = "") -> str:
    return os.environ.get(name) or file_env.get(name) or default

  client_id = _get("BLIZZARD_CLIENT_ID")
  client_secret = _get("BLIZZARD_CLIENT_SECRET")
  if not client_id or not client_secret or client_id == "your_client_id_here":
    raise RuntimeError(
      "Missing BLIZZARD_CLIENT_ID / BLIZZARD_CLIENT_SECRET. "
      "Copy .env.example to .env and fill in your Battle.net Developer credentials "
      "from https://develop.battle.net/access/clients"
    )

  return BlizzardSettings(
    client_id=client_id,
    client_secret=client_secret,
    region=_get("BLIZZARD_REGION", "eu").lower(),
    ruleset_id=int(_get("BLIZZARD_RULESET_ID", "2")),
    house_id=int(_get("BLIZZARD_HOUSE_ID", "110")),
  )
