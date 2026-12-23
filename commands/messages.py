from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from utils.branding import info, success
from utils.flood import call_with_flood_wait, pace
from utils.paths import ARCHIVES_DIR
from utils.tg import delete_messages, display_name, peer_id_of, send_text

from .context import Ctx
from .registry import Command, register

CLEAR_PACE = 0.35
EDIT_PACE = 1.0


async def cmd_clear(ctx: Ctx, args: list[str]) -> None:
    chat_ref, rest = ctx.take_chat(args)
    entity = await ctx.resolve_chat(chat_ref)
    limit = 50
    if rest:
        try:
            limit = max(1, min(int(rest[0]), 500))
        except ValueError as exc:
            raise ValueError("usage: clear [chat_id] [n]") from exc
    me_id = ctx.me_id
    ids: list[int] = []
    async for msg in ctx.client.iter_messages(entity, limit=limit * 4):
        if getattr(msg, "out", False) or (me_id and msg.sender_id == me_id):
            ids.append(msg.id)
        if len(ids) >= limit:
            break
    if not ids:
        await ctx.out("(no messages of yours to delete)")
        return
    deleted = 0
    for i in range(0, len(ids), 100):
        batch = ids[i:i + 100]
        await delete_messages(ctx.client, entity, batch)
        deleted += len(batch)
        await pace(CLEAR_PACE)
    success(f"deleted {deleted} of your messages in {display_name(entity)}")


async def cmd_archive(ctx: Ctx, args: list[str]) -> None:
    chat_ref, rest = ctx.take_chat(args)
    entity = await ctx.resolve_chat(chat_ref)
    limit = 200
    download_media = False
    i = 0
    while i < len(rest):
        if rest[i] in {"--media", "media"}:
            download_media = True
            i += 1
        elif rest[i].isdigit():
            limit = max(1, min(int(rest[i]), 5000))
            i += 1
        else:
            i += 1
    cid = peer_id_of(entity)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    out_dir = ARCHIVES_DIR / f"{cid}_{stamp}"
    media_dir = out_dir / "media"
    out_dir.mkdir(parents=True, exist_ok=True)
    rows = []
    txt_lines = []
    count = 0
    async for msg in ctx.client.iter_messages(entity, limit=limit):
        count += 1
        sender = None
        try:
            sender = await msg.get_sender()
        except Exception:
            sender = None
        author = display_name(sender) if sender else str(msg.sender_id)
        item = {
            "id": msg.id,
            "date": msg.date.isoformat() if msg.date else None,
            "sender_id": msg.sender_id,
            "author": author,
            "text": msg.message or "",
            "media": bool(msg.media),
        }
        if download_media and msg.media:
            media_dir.mkdir(parents=True, exist_ok=True)
            try:
                path = await call_with_flood_wait(msg.download_media, file=str(media_dir / f"{msg.id}"))
                item["media_path"] = path
            except Exception as exc:
                item["media_error"] = str(exc)
            await pace(0.4)
        rows.append(item)
        txt_lines.append(f"[{item['date']}] {author}: {item['text']}")
        if count % 50 == 0:
            info(f"  archived {count}...")
            await pace(0.5)
    rows.reverse()
    txt_lines.reverse()
    (out_dir / "messages.json").write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")
    (out_dir / "messages.txt").write_text("\n".join(txt_lines) + "\n", encoding="utf-8")
    success(f"archived {len(rows)} messages -> {out_dir}")


async def cmd_qdel(ctx: Ctx, args: list[str]) -> None:
    chat_ref, rest = ctx.take_chat(args)
    entity = await ctx.resolve_chat(chat_ref)
    if not rest:
        raise ValueError("usage: qdel [chat_id] <seconds> <msg...>")
    try:
        delay = int(rest[0])
        text = " ".join(rest[1:])
    except ValueError:
        delay = 5
        text = " ".join(rest)
    if not text:
        raise ValueError("missing message")
    delay = max(1, min(delay, 300))
    msg = await send_text(ctx.client, entity, text)
    await asyncio.sleep(delay)
    try:
        await delete_messages(ctx.client, entity, [msg.id])
    except Exception:
        pass


async def cmd_typing(ctx: Ctx, args: list[str]) -> None:
    chat_ref, rest = ctx.take_chat(args)
    entity = await ctx.resolve_chat(chat_ref)
    seconds = 10
    if rest:
        try:
            seconds = int(rest[0])
        except ValueError:
            pass
    seconds = max(1, min(seconds, 60))
    info(f"typing for {seconds}s in {display_name(entity)}...")
    async with ctx.client.action(entity, "typing"):
        await asyncio.sleep(seconds)
    success("done")


async def cmd_editall(ctx: Ctx, args: list[str]) -> None:
    chat_ref, rest = ctx.take_chat(args)
    entity = await ctx.resolve_chat(chat_ref)
    if not rest:
        raise ValueError("usage: editall [chat_id] <n> <text...>")
    try:
        n = int(rest[0])
        text = " ".join(rest[1:])
    except ValueError as exc:
        raise ValueError("usage: editall [chat_id] <n> <text...>") from exc
    if not text:
        raise ValueError("missing replacement text")
    n = max(1, min(n, 100))
    me_id = ctx.me_id
    edited = 0
    async for msg in ctx.client.iter_messages(entity, limit=n * 5):
        if not (getattr(msg, "out", False) or (me_id and msg.sender_id == me_id)):
            continue
        if not (msg.message or ""):
            continue
        try:
            await call_with_flood_wait(msg.edit, text)
            edited += 1
        except Exception:
            pass
        await pace(EDIT_PACE)
        if edited >= n:
            break
    success(f"edited {edited} messages")


def _reg():
    register(Command("clear", cmd_clear, "message", "clear [chat_id] [n]", "delete YOUR recent messages, paced", needs_chat=True, aliases=("purge",)))
    register(Command("archive", cmd_archive, "message", "archive [chat_id] [limit] [--media]", "export chat history to archives/", needs_chat=True))
    register(Command("qdel", cmd_qdel, "message", "qdel [chat_id] <seconds> <msg>", "send + auto-delete", needs_chat=True))
    register(Command("typing", cmd_typing, "message", "typing [chat_id] [seconds]", "typing indicator", needs_chat=True))
    register(Command("editall", cmd_editall, "message", "editall [chat_id] <n> <text>", "edit your last N messages", needs_chat=True))


_reg()
