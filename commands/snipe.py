from __future__ import annotations

import time
from typing import Any, Optional

from utils.branding import GREY, RESET, WHITE, YELLOW, info

from .context import Ctx
from .registry import Command, register

_by_msg: dict[int, dict] = {}
_sniped: dict[int, dict] = {}
_edited: dict[int, dict] = {}
_MAX_CACHE = 4000


def cache_message(chat_id: Optional[int], message: Any) -> None:
    if message is None:
        return
    mid = getattr(message, "id", None)
    if mid is None:
        return
    sender = getattr(message, "sender", None)
    payload = {
        "chat_id": chat_id if chat_id is not None else getattr(message, "chat_id", None),
        "message_id": mid,
        "sender_id": getattr(message, "sender_id", None),
        "author": str(getattr(sender, "username", None) or getattr(message, "sender_id", "?")),
        "content": getattr(message, "message", None) or getattr(message, "text", "") or "",
        "ts": int(time.time()),
    }
    _by_msg[mid] = payload
    if len(_by_msg) > _MAX_CACHE:
        for key in list(_by_msg.keys())[: len(_by_msg) - _MAX_CACHE]:
            _by_msg.pop(key, None)


def record_delete(deleted_ids: list[int], chat_id: Optional[int] = None) -> None:
    for mid in deleted_ids:
        cached = _by_msg.get(mid)
        if not cached:
            continue
        cid = chat_id if chat_id is not None else cached.get("chat_id")
        if cid is None:
            continue
        entry = dict(cached)
        entry["ts"] = int(time.time())
        _sniped[int(cid)] = entry


def record_edit(chat_id: Optional[int], message: Any) -> None:
    if message is None:
        return
    mid = getattr(message, "id", None)
    old = _by_msg.get(mid) if mid is not None else None
    new_text = getattr(message, "message", None) or getattr(message, "text", "") or ""
    cid = chat_id if chat_id is not None else getattr(message, "chat_id", None)
    if cid is None:
        return
    _edited[int(cid)] = {
        "chat_id": cid,
        "message_id": mid,
        "author": (old or {}).get("author", str(getattr(message, "sender_id", "?"))),
        "before": (old or {}).get("content", ""),
        "after": new_text,
        "ts": int(time.time()),
    }
    cache_message(cid, message)


def get_snipe(chat_id: int) -> Optional[dict]:
    return _sniped.get(int(chat_id))


def get_editsnipe(chat_id: int) -> Optional[dict]:
    return _edited.get(int(chat_id))


def reset_caches() -> None:
    _by_msg.clear()
    _sniped.clear()
    _edited.clear()


async def cmd_snipe(ctx: Ctx, args: list[str]) -> None:
    chat_ref, _ = ctx.take_chat(args)
    if chat_ref is None:
        raise ValueError("usage: snipe [chat_id]")
    from utils.tg import peer_id_of, resolve_entity
    entity = await resolve_entity(ctx.client, chat_ref) if ctx.client else None
    cid = peer_id_of(entity) if entity is not None else int(chat_ref)
    entry = get_snipe(cid)
    if not entry:
        await ctx.out("(nothing sniped)")
        return
    age = int(time.time()) - entry["ts"]
    text = (
        f"sniped: {entry['author']} ({age}s ago)\n"
        f"{entry.get('content') or '(no text)'}"
    )
    if ctx.source == "cli":
        print(f"  {YELLOW}sniped:{RESET} {WHITE}{entry['author']}{RESET}  {GREY}({age}s ago){RESET}")
        print(f"  {entry.get('content') or ''}")
    else:
        await ctx.send(ctx.chat_id or cid, text)


async def cmd_editsnipe(ctx: Ctx, args: list[str]) -> None:
    chat_ref, _ = ctx.take_chat(args)
    if chat_ref is None:
        raise ValueError("usage: editsnipe [chat_id]")
    from utils.tg import peer_id_of, resolve_entity
    entity = await resolve_entity(ctx.client, chat_ref) if ctx.client else None
    cid = peer_id_of(entity) if entity is not None else int(chat_ref)
    entry = get_editsnipe(cid)
    if not entry:
        await ctx.out("(nothing edit-sniped)")
        return
    age = int(time.time()) - entry["ts"]
    text = (
        f"edit snipe: {entry['author']} ({age}s ago)\n"
        f"before: {entry.get('before') or '(empty)'}\n"
        f"after:  {entry.get('after') or '(empty)'}"
    )
    if ctx.source == "cli":
        info(text)
    else:
        await ctx.send(ctx.chat_id or cid, text)


def _reg():
    register(Command("snipe", cmd_snipe, "message", "snipe [chat_id]", "last deleted message in chat", needs_chat=True))
    register(Command("editsnipe", cmd_editsnipe, "message", "editsnipe [chat_id]", "last edited message in chat", needs_chat=True))


_reg()
