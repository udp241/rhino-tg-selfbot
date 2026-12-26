from __future__ import annotations

import asyncio
import time

from utils.db import kv_get, kv_set
from utils.tg import send_text

from .context import Ctx
from .registry import Command, register
from .resolve import resolve_user

_KEY = "copycat_users"
_COOLDOWN_SECONDS = 1.0
_last_reply_at: dict[int, float] = {}
_last_mirrored: dict[int, str] = {}


def _load_targets() -> set[int]:
    raw = kv_get(_KEY, "") or ""
    out = set()
    for part in raw.split(","):
        part = part.strip()
        if part.lstrip("-").isdigit():
            out.add(int(part))
    return out


def _save_targets(targets: set[int]) -> None:
    kv_set(_KEY, ",".join(str(t) for t in sorted(targets)))


async def cmd_copycat(ctx: Ctx, args: list[str]) -> None:
    if not args:
        raise ValueError("usage: copycat <on|off|list> [user]")
    sub = args[0].lower()
    targets = _load_targets()
    if sub == "list":
        if not targets:
            await ctx.out("(copycat targets: none)")
            return
        ids = sorted(targets)
        if ctx.source == "cli":
            await ctx.out("copycat targets: " + ", ".join(str(t) for t in ids))
            return
        listed = ", ".join(f"<code>{t}</code>" for t in ids)
        await ctx.out(f"<b>copycat targets</b> ({len(ids)}): {listed}", parse_mode="html")
        return
    if sub == "on":
        if len(args) < 2 and ctx.event is None:
            raise ValueError("usage: copycat on <user_id>")
        token = args[1] if len(args) > 1 else None
        user = await resolve_user(ctx, token)
        if token is None and ctx.me is not None and int(user.id) == int(ctx.me.id):
            raise ValueError("reply to a user or pass @user/id")
        targets.add(int(user.id))
        _save_targets(targets)
        await ctx.out(f"copying user {user.id}")
        return
    if sub == "off":
        if len(args) < 2:
            _save_targets(set())
            await ctx.out("copycat: stopped copying everyone")
            return
        user = await resolve_user(ctx, args[1])
        uid = int(user.id)
        if uid in targets:
            targets.remove(uid)
            _save_targets(targets)
            await ctx.out(f"stopped copying {uid}")
        else:
            await ctx.out(f"{uid} wasn't in the copycat list")
        return
    raise ValueError(f"unknown copycat subcommand: {sub}")


async def maybe_mirror(client, event, me, prefix: str = "$") -> None:
    if event.out:
        return
    sender_id = event.sender_id
    if sender_id is None or (me and sender_id == me.id):
        return
    targets = _load_targets()
    if not targets or sender_id not in targets:
        return
    chat_id = event.chat_id
    content = event.message.message or ""
    if not content:
        return
    if prefix and content.lstrip().startswith(prefix):
        return
    if _last_mirrored.get(chat_id) == content:
        return
    now = time.time()
    last = _last_reply_at.get(chat_id, 0)
    if now - last < _COOLDOWN_SECONDS:
        return
    _last_reply_at[chat_id] = now
    await asyncio.sleep(0.4)
    try:
        await send_text(client, chat_id, content, parse_mode=None)
        _last_mirrored[chat_id] = content
    except Exception:
        _last_reply_at.pop(chat_id, None)


def _reg():
    register(Command("copycat", cmd_copycat, "personal", "copycat on/off/list [user]", "auto-mirror a user's messages", user_target=True))


_reg()
