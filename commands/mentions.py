from __future__ import annotations

import time

from utils.db import db, kv_get, kv_set
from utils.tg import display_name, send_text

from .context import Ctx
from .registry import Command, register

_NOTIFY_KEY = "mention_notify_enabled"


def notify_enabled() -> bool:
    return kv_get(_NOTIFY_KEY, "0") == "1"


async def cmd_mentions(ctx: Ctx, args: list[str]) -> None:
    if not args:
        args = ["list"]
    sub, *rest = args
    if sub == "notify":
        if not rest or rest[0] == "status":
            await ctx.out(f"mention notify: {'ON' if notify_enabled() else 'OFF'}")
            return
        action = rest[0].lower()
        if action == "on":
            kv_set(_NOTIFY_KEY, "1")
            await ctx.out("mention notify ON — @mentions go to Saved Messages")
            return
        if action == "off":
            kv_set(_NOTIFY_KEY, "0")
            await ctx.out("mention notify OFF")
            return
        raise ValueError("usage: mentions notify <on|off|status>")
    if sub == "list":
        limit = 25
        if rest and rest[0].isdigit():
            limit = max(1, min(int(rest[0]), 100))
        rows = db().execute(
            "SELECT id, chat_name, sender_name, content, created_at FROM mentions "
            "WHERE dismissed=0 ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
        if not rows:
            await ctx.out("(no mentions logged)")
            return
        lines = [f"#{r['id']}  [{r['chat_name']}] {r['sender_name']}: {(r['content'] or '')[:80]}" for r in rows]
        await ctx.out("\n".join(lines))
        return
    if sub == "clear":
        conn = db()
        conn.execute("UPDATE mentions SET dismissed=1 WHERE dismissed=0")
        conn.commit()
        await ctx.out("cleared mention log")
        return
    if sub == "dismiss":
        if not rest:
            raise ValueError("usage: mentions dismiss <id>")
        conn = db()
        conn.execute("UPDATE mentions SET dismissed=1 WHERE id=?", (int(rest[0]),))
        conn.commit()
        await ctx.out(f"dismissed mention #{rest[0]}")
        return
    raise ValueError("usage: mentions <list|clear|dismiss|notify>")


async def maybe_log_mention(client, event, me) -> None:
    if event.out:
        return
    msg = event.message
    mentioned = bool(getattr(msg, "mentioned", False))
    text = msg.message or ""
    uname = getattr(me, "username", None) if me else None
    if uname and f"@{uname.lower()}" in text.lower():
        mentioned = True
    if not mentioned:
        return
    chat = await event.get_chat()
    sender = await event.get_sender()
    conn = db()
    conn.execute(
        "INSERT INTO mentions(chat_id, message_id, sender_id, sender_name, chat_name, content, created_at, dismissed) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, 0)",
        (
            event.chat_id,
            msg.id,
            event.sender_id,
            display_name(sender) if sender else str(event.sender_id),
            display_name(chat) if chat else str(event.chat_id),
            text,
            int(time.time()),
        ),
    )
    conn.commit()
    if notify_enabled():
        note = (
            f"@mention in {display_name(chat) if chat else event.chat_id}\n"
            f"{display_name(sender) if sender else event.sender_id}: {text}"
        )
        try:
            await send_text(client, "me", note)
        except Exception:
            pass


def _reg():
    register(Command("mentions", cmd_mentions, "personal", "mentions [list|clear|notify]", "log & optional notify of @mentions"))


_reg()
