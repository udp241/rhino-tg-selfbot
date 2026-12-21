from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from .paths import CONFIG_PATH

DEFAULTS: dict[str, Any] = {
    "api_id": 0,
    "api_hash": "",
    "phone": "",
    "session_name": "rhino_tg",
    "prefix": "$",
    "openweather_key": "",
    "bitly_key": "",
    "cuttly_key": "",
}

PLACEHOLDER_HASHES = {"", "your_api_hash_here"}


class ConfigError(ValueError):
    pass


def _coerce_api_id(value: Any) -> int:
    if value in (None, ""):
        return 0
    try:
        return int(value)
    except (TypeError, ValueError) as exc:
        raise ConfigError(f"api_id must be an integer, got {value!r}") from exc


def load_config(path: Path | str | None = None, *, require_auth: bool = False) -> dict[str, Any]:
    cfg_path = Path(path) if path is not None else CONFIG_PATH
    data: dict[str, Any] = dict(DEFAULTS)

    if cfg_path.exists():
        try:
            raw = json.loads(cfg_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ConfigError(f"invalid JSON in {cfg_path}: {exc}") from exc
        if not isinstance(raw, dict):
            raise ConfigError(f"{cfg_path} must contain a JSON object")
        data.update(raw)
    elif require_auth:
        raise ConfigError(
            f"missing {cfg_path}. Copy config.example.json to config.json and fill in api_id / api_hash."
        )

    env_id = os.environ.get("TG_API_ID", "").strip()
    env_hash = os.environ.get("TG_API_HASH", "").strip()
    env_phone = os.environ.get("TG_PHONE", "").strip()
    env_prefix = os.environ.get("TG_PREFIX", "").strip()
    if env_id:
        data["api_id"] = env_id
    if env_hash:
        data["api_hash"] = env_hash
    if env_phone:
        data["phone"] = env_phone
    if env_prefix:
        data["prefix"] = env_prefix

    data["api_id"] = _coerce_api_id(data.get("api_id"))
    data["api_hash"] = str(data.get("api_hash") or "").strip()
    data["phone"] = str(data.get("phone") or "").strip()
    data["session_name"] = str(data.get("session_name") or "rhino_tg").strip() or "rhino_tg"
    prefix = str(data.get("prefix") or "$")
    data["prefix"] = prefix if prefix else "$"
    for key in ("openweather_key", "bitly_key", "cuttly_key"):
        data[key] = str(data.get(key) or "").strip()

    if require_auth:
        if data["api_id"] <= 0:
            raise ConfigError("api_id is missing. Get it from https://my.telegram.org")
        if data["api_hash"] in PLACEHOLDER_HASHES:
            raise ConfigError("api_hash is missing. Get it from https://my.telegram.org")

    return data
