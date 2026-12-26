from __future__ import annotations

import html
import time
from typing import Any, Optional

from utils.branding import GREY, RESET, WHITE, YELLOW, info

from .context import Ctx
from .registry import Command, register

_by_msg: dict[tuple[Optional[int], int], dict] = {}
_ignored: set[tuple[Optional[int], int]] = set()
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
    _by_msg[(payload["chat_id"], mid)] = payload
    if len(_by_msg) > _MAX_CACHE:
        for key in list(_by_msg.keys())[: len(_by_msg) - _MAX_CACHE]:
            _by_msg.pop(key, None)


def ignore_delete(chat_id: Optional[int], msg_id: int) -> None:
    _ignored.add((chat_id, msg_id))
    if len(_ignored) > 500:
        for key in list(_ignored)[:250]:
            _ignored.discard(key)


def _was_ignored(chat_id: Optional[int], mid: int) -> bool:
    if (chat_id, mid) in _ignored:
        return True
    return chat_id is None and any(m == mid for _, m in _ignored)


def _find_cached(mid: int, chat_id: Optional[int]) -> Optional[dict]:
    if chat_id is not None:
        return _by_msg.get((chat_id, mid))
    # private and basic group deletes have no chat id, so match on message id
    hits = [v for (_, m), v in _by_msg.items() if m == mid]
    if not hits:
        return None
    if chat_id is None:
        plain = [h for h in hits if not str(h.get("chat_id") or "").startswith("-100")]
        hits = plain or hits
    return max(hits, key=lambda h: h.get("ts", 0))


def record_delete(deleted_ids: list[int], chat_id: Optional[int] = None) -> None:
    for mid in deleted_ids:
        if _was_ignored(chat_id, mid):
            continue
        cached = _find_cached(mid, chat_id)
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
    cid = chat_id if chat_id is not None else getattr(message, "chat_id", None)
    old = _by_msg.get((cid, mid)) if mid is not None else None
    if old is None and mid is not None:
        old = _find_cached(mid, cid)
    new_text = getattr(message, "message", None) or getattr(message, "text", "") or ""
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
    _ignored.clear()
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
        e = html.escape
        await ctx.send(
            ctx.chat_id or cid,
            f"<b>snipe</b> {e(str(entry['author']))} ({age}s ago)\n"
            f"{e(entry.get('content') or '(no text)')}",
            parse_mode="html",
        )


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
        return
    e = html.escape
    await ctx.send(
        ctx.chat_id or cid,
        f"<b>editsnipe</b> {e(str(entry['author']))} ({age}s ago)\n"
        f"<b>before:</b> {e(entry.get('before') or '(empty)')}\n"
        f"<b>after:</b> {e(entry.get('after') or '(empty)')}",
        parse_mode="html",
    )


def _reg():
    register(Command("snipe", cmd_snipe, "message", "snipe [chat_id]", "last deleted message in chat", needs_chat=True))
    register(Command("editsnipe", cmd_editsnipe, "message", "editsnipe [chat_id]", "last edited message in chat", needs_chat=True))


_reg()
