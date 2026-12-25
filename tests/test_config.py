from __future__ import annotations

import json

import pytest

from utils.config import ConfigError, load_config


def test_load_example_config(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(
        json.dumps(
            {
                "api_id": 12345,
                "api_hash": "abc123",
                "phone": "+10000000000",
                "session_name": "rhino_tg",
                "prefix": "$",
                "openweather_key": "",
                "bitly_key": "",
                "cuttly_key": "",
            }
        ),
        encoding="utf-8",
    )
    cfg = load_config(path, require_auth=True)
    assert cfg["api_id"] == 12345
    assert cfg["api_hash"] == "abc123"
    assert cfg["prefix"] == "$"
    assert cfg["session_name"] == "rhino_tg"


def test_missing_config_require_auth(tmp_path):
    with pytest.raises(ConfigError):
        load_config(tmp_path / "nope.json", require_auth=True)


def test_placeholder_hash_rejected(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"api_id": 1, "api_hash": "your_api_hash_here"}), encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(path, require_auth=True)


def test_defaults_without_file(tmp_path):
    cfg = load_config(tmp_path / "missing.json", require_auth=False)
    assert cfg["prefix"] == "$"
    assert cfg["session_name"] == "rhino_tg"
    assert cfg["api_id"] == 0
    assert cfg["phone"] == ""


def test_blank_phone_is_stripped(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(
        json.dumps({"api_id": 1, "api_hash": "abc123", "phone": "   "}),
        encoding="utf-8",
    )
    cfg = load_config(path, require_auth=True)
    assert cfg["phone"] == ""


def test_invalid_json(tmp_path):
    path = tmp_path / "config.json"
    path.write_text("{not json", encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(path)
