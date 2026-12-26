from __future__ import annotations

import re
import shlex
from typing import Optional

_DUR_RE = re.compile(r"(\d+)([smhdw])", re.IGNORECASE)
_CHAT_ID_RE = re.compile(r"^-?\d+$")
_USERNAME_RE = re.compile(r"^@?[A-Za-z][\w\d_]{3,}$")


def split_line(line: str) -> list[str]:
    line = line.strip()
    if not line:
        return []
    try:
        return shlex.split(line)
    except ValueError:
        return line.split()


def parse_command_line(line: str, prefix: str = "") -> tuple[Optional[str], list[str]]:
    text = line.strip()
    if prefix and text.startswith(prefix):
        text = text[len(prefix):].strip()
    parts = split_line(text)
    if not parts:
        return None, []
    return parts[0].lower(), parts[1:]


def parse_duration(s: str) -> int:
    raw = (s or "").strip().lower()
    if raw.isdigit():
        return int(raw)
    matches = _DUR_RE.findall(raw)
    if not matches:
        raise ValueError(f"could not parse duration '{s}' (use 30s/5m/2h/1d combos)")
    rebuilt = "".join(n + u.lower() for n, u in matches)
    if rebuilt != raw.replace(" ", ""):
        raise ValueError(f"could not parse duration '{s}' (use 30s/5m/2h/1d combos)")
    mult = {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}
    total = sum(int(n) * mult[u.lower()] for n, u in matches)
    if total <= 0:
        raise ValueError("duration must be positive")
    return total


def fmt_remaining(secs: int) -> str:
    secs = max(0, int(secs))
    if secs < 60:
        return f"{secs}s"
    if secs < 3600:
        return f"{secs // 60}m{secs % 60}s"
    if secs < 86400:
        h, rem = divmod(secs, 3600)
        return f"{h}h{rem // 60}m"
    d, rem = divmod(secs, 86400)
    return f"{d}d{rem // 3600}h"


def looks_like_chat_id(token: str) -> bool:
    if not token:
        return False
    t = token.strip()
    if t.startswith("@"):
        return bool(_USERNAME_RE.match(t))
    if not _CHAT_ID_RE.match(t):
        return False
    if t.startswith("-"):
        return True
    return len(t) >= 8


def parse_int_id(token: str) -> int:
    t = token.strip()
    if t.startswith("@"):
        raise ValueError(f"expected a numeric id, got {token!r}")
    try:
        return int(t)
    except ValueError as exc:
        raise ValueError(f"expected a numeric id, got {token!r}") from exc


def inject_chat(args: list[str], chat_id: Optional[int], needs_chat: bool) -> list[str]:
    if not needs_chat or chat_id is None:
        return list(args)
    if args and looks_like_chat_id(args[0]):
        return list(args)
    return [str(chat_id)] + list(args)


def take_chat(
    args: list[str],
    current: Optional[int],
    user_target: bool = False,
) -> tuple[Optional[object], list[str]]:
    if args and looks_like_chat_id(args[0]):
        if user_target and current is not None and not args[0].startswith("-"):
            if len(args) < 2 or not looks_like_chat_id(args[1]):
                return current, list(args)
        ref: object
        if args[0].startswith("@"):
            ref = args[0]
        else:
            ref = int(args[0])
        return ref, args[1:]
    return current, list(args)


def strip_confirm(args: list[str]) -> tuple[list[str], bool]:
    confirmed = "--confirm" in args
    return [a for a in args if a != "--confirm"], confirmed


def has_flag(args: list[str], flag: str) -> bool:
    return flag in args


ALIASES: dict[str, str] = {
    "h": "help",
    "?": "help",
    "c": "chats",
    "dialogs": "chats",
    "e": "enter",
    "w": "watch",
    "q": "exit",
    "quit": "exit",
    "p": "profile",
    "ui": "whois",
    "userinfo": "whois",
    "tr": "translate",
    "8b": "8ball",
    "selfpurge": "clear",
    "purge": "clear",
    "tgrab": "tokengrab",
    "ipblacklist": "fakeipban",
    "emptychar": "invis",
    "genname": "mashmembers",
    "address": "fakeaddress",
    "combine": "mashnames",
    "nick": "junknick",
}


def resolve_alias(cmd: str) -> str:
    return ALIASES.get(cmd.lower(), cmd.lower())
