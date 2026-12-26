from __future__ import annotations

import base64
import codecs
import html
import random
import re

_LEET = str.maketrans({
    "a": "4", "A": "4", "e": "3", "E": "3",
    "i": "1", "I": "1", "o": "0", "O": "0",
    "s": "5", "S": "5", "t": "7", "T": "7",
})

_VOWELS = set("aeiouAEIOU")


def to_leet(text: str) -> str:
    return text.translate(_LEET)


def devowel(text: str) -> str:
    return "".join(c for c in text if c not in _VOWELS)


def reverse_text(text: str) -> str:
    return text[::-1]


def mock_text(text: str) -> str:
    out = []
    upper = False
    for ch in text:
        if ch.isalpha():
            out.append(ch.upper() if upper else ch.lower())
            upper = not upper
        else:
            out.append(ch)
    return "".join(out)


def encode_text(text: str, scheme: str = "base64") -> str:
    scheme = scheme.lower()
    raw = text.encode("utf-8")
    if scheme in {"base64", "b64"}:
        return base64.b64encode(raw).decode("ascii")
    if scheme in {"hex", "base16"}:
        return raw.hex()
    if scheme in {"rot13", "rot-13"}:
        return codecs.encode(text, "rot_13")
    raise ValueError("scheme must be base64, hex, or rot13")


def decode_text(text: str, scheme: str = "base64") -> str:
    scheme = scheme.lower()
    payload = text.strip()
    if scheme in {"base64", "b64"}:
        payload = re.sub(r"\s+", "", payload)
        payload += "=" * (-len(payload) % 4)
        try:
            return base64.b64decode(payload, validate=True).decode("utf-8", errors="replace")
        except Exception as exc:
            raise ValueError(f"base64 decode failed: {exc}") from exc
    if scheme in {"hex", "base16"}:
        cleaned = re.sub(r"\s+", "", payload)
        try:
            return bytes.fromhex(cleaned).decode("utf-8", errors="replace")
        except Exception as exc:
            raise ValueError(f"hex decode failed: {exc}") from exc
    if scheme in {"rot13", "rot-13"}:
        return codecs.decode(payload, "rot_13")
    raise ValueError("scheme must be base64, hex, or rot13")


def html_escape(text: str) -> str:
    return html.escape(text, quote=False)


def bold_html(text: str) -> str:
    return f"<b>{html_escape(text)}</b>"


def italic_html(text: str) -> str:
    return f"<i>{html_escape(text)}</i>"


def code_html(text: str) -> str:
    return f"<code>{html_escape(text)}</code>"


def spoiler_html(text: str) -> str:
    return f"<tg-spoiler>{html_escape(text)}</tg-spoiler>"


def hide_mention(visible: str, hidden: str) -> str:
    if not hidden:
        raise ValueError("nothing to hide")
    bits: list[str] = []
    for byte in hidden.encode("utf-8"):
        for i in range(7, -1, -1):
            bits.append("\u200b" if (byte >> i) & 1 == 0 else "\u200c")
    payload = "".join(bits)
    chars = list(visible or ".")
    insert_at = max(1, len(chars) // 2)
    chars.insert(insert_at, payload)
    return "".join(chars)


def reveal_hidden(text: str) -> str:
    bits = [c for c in text if c in ("\u200b", "\u200c")]
    if not bits:
        return ""
    raw = bytearray()
    for i in range(0, len(bits) - 7, 8):
        byte = 0
        for bit in bits[i:i + 8]:
            byte = (byte << 1) | (0 if bit == "\u200b" else 1)
        raw.append(byte)
    return raw.decode("utf-8", errors="replace")


def fake_address() -> str:
    streets = ["Maple St", "Oak Ave", "Cedar Ln", "Pine Rd", "Elm Dr",
               "Birch Way", "Willow Ct", "Ash Blvd", "Walnut Pl", "Spruce Cir"]
    cities = ["Springfield", "Riverside", "Franklin", "Greenville", "Bristol",
              "Clinton", "Madison", "Salem", "Georgetown", "Arlington"]
    states = ["NY", "CA", "TX", "FL", "PA", "OH", "GA", "NC", "MI", "IL"]
    return (
        f"{random.randint(100, 9999)} {random.choice(streets)}, "
        f"{random.choice(cities)}, {random.choice(states)} "
        f"{random.randint(10000, 99999)}"
    )


def mash_names(a: str, b: str) -> str:
    if not a or not b:
        raise ValueError("need two names")
    return a[: max(1, len(a) // 2)] + b[len(b) // 2 :]


INVISIBLE = "\u00b7"
EVERYONE_LINK = "https://@everyone@google.com"
CLEAR_CHAT_BODY = "\u00b7\n" + ("\u2800\n" * 78) + "\u00b7"
FLOOD_BODY = "\u00b7\n" + ("\u2800\n" * 38) + "\u00b7"
JUNK_NICK = ("\u0d6f\u200b" * 12)[:64]
