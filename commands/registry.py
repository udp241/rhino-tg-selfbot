from __future__ import annotations

from dataclasses import dataclass
from typing import Awaitable, Callable, Optional

from utils.parse import resolve_alias

from .context import Ctx

Handler = Callable[[Ctx, list[str]], Awaitable[None]]


@dataclass
class Command:
    name: str
    func: Handler
    category: str
    usage: str
    help: str
    aliases: tuple[str, ...] = ()
    needs_chat: bool = False
    cli_only: bool = False
    user_target: bool = False


REGISTRY: dict[str, Command] = {}
_LOADED = False


def register(cmd: Command) -> Command:
    REGISTRY[cmd.name] = cmd
    for alias in cmd.aliases:
        REGISTRY[alias] = cmd
    return cmd


def get_command(name: str) -> Optional[Command]:
    return REGISTRY.get(resolve_alias(name))


def all_commands() -> list[Command]:
    seen: set[str] = set()
    out: list[Command] = []
    for cmd in REGISTRY.values():
        if cmd.name in seen:
            continue
        seen.add(cmd.name)
        out.append(cmd)
    return sorted(out, key=lambda c: (c.category, c.name))


def categories() -> list[str]:
    return sorted({c.category for c in all_commands()})


def load_commands() -> None:
    global _LOADED
    if _LOADED:
        return
    from . import (  # noqa: F401
        admin,
        afk,
        basics,
        bulk,
        copycat,
        fun,
        info,
        memes,
        mentions,
        messages,
        meta,
        personal,
        selfedit,
        snipe,
        textfx_cmds,
    )
    _LOADED = True
