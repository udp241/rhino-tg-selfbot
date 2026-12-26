from __future__ import annotations

import html
import time
from dataclasses import dataclass, field

from utils.db import db, kv_get, kv_set
from utils.tg import send_text

from .context import Ctx
from .registry import Command, register

DEFAULT_MSG = "I'm currently AFK. I'll respond when I'm back."
DEFAULT_COOLDOWN = 600


@dataclass
class AFKState:
    enabled: bool = False
    message: str = DEFAULT_MSG
    cooldown: int = DEFAULT_COOLDOWN
    last_reply: dict[int, float] = field(default_factory=dict)


_state = AFKState()


def _save() -> None:
    kv_set("afk_enabled", "1" if _state.enabled else "0")
    kv_set("afk_message", _state.message)
    kv_set("afk_cooldown", str(_state.cooldown))


def load_on_startup() -> None:
    _state.enabled = kv_get("afk_enabled", "0") == "1"
    msg = kv_get("afk_message")
    if msg:
        _state.message = msg
    try:
        _state.cooldown = int(kv_get("afk_cooldown", str(DEFAULT_COOLDOWN)) or DEFAULT_COOLDOWN)
    except ValueError:
        _state.cooldown = DEFAULT_COOLDOWN
    rows = db().execute("SELECT user_id, last_reply FROM afk_cooldowns").fetchall()
    _state.last_reply = {int(r["user_id"]): float(r["last_reply"]) for r in rows}


def _remember(user_id: int, ts: float) -> None:
    _state.last_reply[user_id] = ts
    conn = db()
    conn.execute(
        "INSERT INTO afk_cooldowns(user_id, last_reply) VALUES(?, ?) "
        "ON CONFLICT(user_id) DO UPDATE SET last_reply=excluded.last_reply",
        (user_id, int(ts)),
    )
    conn.commit()


def is_afk() -> bool:
    return _state.enabled


async def cmd_afk(ctx: Ctx, args: list[str]) -> None:
    if args and args[0].lower() in {"off", "disable"}:
        _state.enabled = False
        _save()
        await ctx.out("AFK off")
        return
    if args and args[0].lower() == "status":
        if ctx.source == "cli":
            await ctx.out(f"AFK {'on' if _state.enabled else 'off'}  cooldown={_state.cooldown}s  msg={_state.message!r}")
            return
        e = html.escape
        await ctx.out(
            f"<b>AFK</b> {'on' if _state.enabled else 'off'}\n"
            f"<b>cooldown:</b> {_state.cooldown}s\n"
            f"<b>message:</b> {e(_state.message)}",
            parse_mode="html",
        )
        return
    if args and args[0].lower() == "cooldown":
        if len(args) < 2:
            raise ValueError("usage: afk cooldown <seconds>")
        try:
            secs = int(args[1])
        except ValueError:
            raise ValueError("usage: afk cooldown <seconds>")
        _state.cooldown = max(30, secs)
        _save()
        await ctx.out(f"AFK cooldown {_state.cooldown}s")
        return
    reason = " ".join(args).strip()
    _state.enabled = True
    if reason and reason.lower() not in {"on", "enable"}:
        _state.message = reason
    _save()
    if ctx.source == "cli":
        await ctx.out(f"AFK on. message: {_state.message!r}")
        return
    await ctx.out(f"<b>AFK on</b>\n<b>message:</b> {html.escape(_state.message)}", parse_mode="html")


def _mentioned(event, me) -> bool:
    msg = event.message
    if getattr(msg, "mentioned", False):
        return True
    text = msg.message or ""
    uname = getattr(me, "username", None)
    if uname and f"@{uname.lower()}" in text.lower():
        return True
    return False


async def maybe_auto_reply(client, event, me) -> None:
    if not _state.enabled:
        return
    if event.out:
        return
    sender_id = event.sender_id
    if sender_id is None or (me and sender_id == me.id):
        return
    if sender_id == 777000:
        return
    sender = getattr(event, "sender", None)
    if sender is None:
        try:
            sender = await event.get_sender()
        except Exception:
            sender = None
    if getattr(sender, "bot", False):
        return
    is_private = bool(event.is_private)
    if not is_private and not _mentioned(event, me):
        return
    now = time.time()
    last = _state.last_reply.get(sender_id, 0)
    if now - last < _state.cooldown:
        return
    _remember(sender_id, now)
    try:
        await send_text(client, event.chat_id, _state.message, parse_mode=None)
    except Exception:
        _state.last_reply.pop(sender_id, None)


def _reg():
    register(Command("afk", cmd_afk, "personal", "afk [reason|off|status|cooldown <seconds>]", "auto-reply on DM/mention with cooldown"))


_reg()
