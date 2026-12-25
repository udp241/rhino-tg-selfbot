from __future__ import annotations

import pytest

from commands.memes import fakeipban_text, fakenitro_text, swat_text, tokengrab_text
from utils.textfx import (
    decode_text,
    devowel,
    encode_text,
    hide_mention,
    mash_names,
    mock_text,
    reverse_text,
    reveal_hidden,
    to_leet,
)


def test_leet_devowel_reverse_mock():
    assert to_leet("elite") == "3l173"
    assert devowel("hello") == "hll"
    assert reverse_text("abc") == "cba"
    assert mock_text("Mock") == "mOcK"


def test_encode_decode_roundtrip():
    for scheme in ("base64", "hex", "rot13"):
        encoded = encode_text("Rhino TG!", scheme)
        assert decode_text(encoded, scheme) == "Rhino TG!"


def test_decode_invalid_scheme():
    with pytest.raises(ValueError):
        encode_text("x", "rot47")


def test_hidemention_roundtrip():
    packed = hide_mention("visible", "secret")
    assert "secret" not in packed
    assert reveal_hidden(packed) == "secret"


def test_mash_names():
    assert mash_names("Trevor", "Rhino") == "Treino"


class _U:
    def __init__(self):
        self.id = 42
        self.username = "demo"
        self.first_name = "Demo"
        self.last_name = ""


def test_tokengrab_is_joke_text_only():
    text = tokengrab_text(_U(), "testing")
    assert "meme" in text.lower()
    assert "not real" in text.lower()
    lowered = text.lower()
    assert "paste your token" not in lowered
    assert "enter your password" not in lowered
    assert "api_hash" not in lowered


def test_other_joke_memes_are_labeled():
    user = _U()
    assert "joke" in swat_text(user, user).lower()
    assert "not real" in fakeipban_text(user).lower()
    assert "fake" in fakenitro_text().lower()
