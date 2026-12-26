from __future__ import annotations

from telethon.tl.functions.account import UpdateProfileRequest

from utils.branding import info, success
from utils.flood import call_with_flood_wait, pace
from utils.parse import strip_confirm
from utils.textfx import (
    CLEAR_CHAT_BODY,
    EVERYONE_LINK,
    FLOOD_BODY,
    INVISIBLE,
    JUNK_NICK,
    fake_address,
    hide_mention,
    mash_names,
)
from utils.tg import display_name, is_fatal_bulk_error, send_text

from .context import Ctx
from .registry import Command, register

SPAM_PACE = 0.6
FLOOD_PACE = 1.0
DM_PACE = 1.2


async def cmd_spam(ctx: Ctx, args: list[str]) -> None:
    chat_ref, rest = ctx.take_chat(args)
    entity = await ctx.resolve_chat(chat_ref)
    if len(rest) < 2:
        raise ValueError("usage: spam [chat_id] <count> <message...>")
    count = int(rest[0])
    message = " ".join(a for a in rest[1:] if a != "--here")
    if not message:
        raise ValueError("missing message")
    count = max(1, min(count, 100))
    info(f"spamming x{count} in {display_name(entity)}")
    sent = 0
    for i in range(count):
        try:
            await send_text(ctx.client, entity, message)
            sent += 1
        except Exception as exc:
            info(f"send {i + 1}/{count} failed: {exc}")
            await pace(2.0)
        await pace(SPAM_PACE)
    success(f"sent {sent}")


async def cmd_flood(ctx: Ctx, args: list[str]) -> None:
    chat_ref, rest = ctx.take_chat(args)
    entity = await ctx.resolve_chat(chat_ref)
    count = 10
    if rest and rest[0].isdigit():
        count = max(1, min(int(rest[0]), 50))
    info(f"flooding x{count} in {display_name(entity)}")
    sent = 0
    for i in range(count):
        try:
            await send_text(ctx.client, entity, FLOOD_BODY)
            sent += 1
        except Exception as exc:
            info(f"send {i + 1}/{count} failed: {exc}")
            await pace(2.0)
            continue
        await pace(FLOOD_PACE)
    success(f"flooded {sent} message(s)")


async def cmd_clearchat(ctx: Ctx, args: list[str]) -> None:
    chat_ref, _ = ctx.take_chat(args)
    entity = await ctx.resolve_chat(chat_ref)
    await send_text(ctx.client, entity, CLEAR_CHAT_BODY)
    success("clearchat sent")


async def cmd_hidemention(ctx: Ctx, args: list[str]) -> None:
    chat_ref, rest = ctx.take_chat(args)
    entity = await ctx.resolve_chat(chat_ref)
    if not rest:
        raise ValueError("usage: hidemention [chat_id] <visible> | <hidden>")
    raw = " ".join(rest)
    if "|" in raw:
        visible, _, hidden = raw.partition("|")
        visible = visible.strip() or "."
        hidden = hidden.strip()
    else:
        visible = "."
        hidden = raw.strip()
    await send_text(ctx.client, entity, hide_mention(visible, hidden))


async def cmd_invis(ctx: Ctx, args: list[str]) -> None:
    chat_ref, _ = ctx.take_chat(args)
    entity = await ctx.resolve_chat(chat_ref)
    await send_text(ctx.client, entity, INVISIBLE)


async def cmd_junknick(ctx: Ctx, args: list[str]) -> None:
    await call_with_flood_wait(ctx.client, UpdateProfileRequest(first_name=JUNK_NICK[:64], last_name=""))
    success("name set to junk unicode")
    if ctx.source == "prefix":
        await ctx.out("junknick applied")


async def cmd_fakeaddress(ctx: Ctx, args: list[str]) -> None:
    chat_ref, rest = ctx.take_chat(args)
    entity = await ctx.resolve_chat(chat_ref)
    count = 5
    if rest:
        try:
            count = max(1, min(20, int(rest[0])))
        except ValueError:
            pass
    body = "\n".join(fake_address() for _ in range(count))
    await send_text(ctx.client, entity, body)


async def cmd_mashnames(ctx: Ctx, args: list[str]) -> None:
    chat_ref, rest = ctx.take_chat(args)
    entity = await ctx.resolve_chat(chat_ref)
    if len(rest) < 2:
        raise ValueError("usage: mashnames [chat_id] <name1> <name2>")
    await send_text(ctx.client, entity, mash_names(rest[0], rest[1]))


async def cmd_everyonelink(ctx: Ctx, args: list[str]) -> None:
    chat_ref, _ = ctx.take_chat(args)
    entity = await ctx.resolve_chat(chat_ref)
    await send_text(ctx.client, entity, EVERYONE_LINK)


async def cmd_dm(ctx: Ctx, args: list[str]) -> None:
    if len(args) < 2:
        raise ValueError("usage: dm <user> <message...>")
    from .resolve import resolve_user
    user = await resolve_user(ctx, args[0])
    await send_text(ctx.client, user, " ".join(args[1:]))
    success(f"dm'd {user.id}")


async def _contacts(client):
    from telethon.tl.functions.contacts import GetContactsRequest
    result = await call_with_flood_wait(client, GetContactsRequest(hash=0))
    users = list(getattr(result, "users", []) or [])
    return [u for u in users if not getattr(u, "bot", False) and not getattr(u, "is_self", False)]


async def cmd_dmall(ctx: Ctx, args: list[str]) -> None:
    rest, confirmed = strip_confirm(args)
    if not confirmed:
        raise ValueError("usage: dmall --confirm <message...>   (contacts only)")
    if not rest:
        raise ValueError("missing message")
    msg = " ".join(rest)
    contacts = await _contacts(ctx.client)
    if not contacts:
        raise RuntimeError("no contacts found")
    info(f"dm'ing {len(contacts)} contacts")
    sent = 0
    failed = 0
    for user in contacts:
        try:
            await send_text(ctx.client, user, msg)
            sent += 1
        except Exception as exc:
            if is_fatal_bulk_error(exc):
                info(f"dmall stopped: {type(exc).__name__}: {exc}")
                break
            failed += 1
        await pace(DM_PACE)
    success(f"sent {sent}, failed {failed}")


def _reg():
    register(Command("spam", cmd_spam, "bulk", "spam [chat] <count> <msg>", "send a message n times, paced", needs_chat=True))
    register(Command("flood", cmd_flood, "bulk", "flood [chat] [count]", "wall of blank lines, paced", needs_chat=True))
    register(Command("clearchat", cmd_clearchat, "bulk", "clearchat [chat]", "push scrollback with newlines", needs_chat=True))
    register(Command("hidemention", cmd_hidemention, "bulk", "hidemention <vis> | <hidden>", "zero-width hidden text", needs_chat=True))
    register(Command("invis", cmd_invis, "bulk", "invis", "send an invisible character", needs_chat=True, aliases=("emptychar",)))
    register(Command("junknick", cmd_junknick, "bulk", "junknick", "set your name to garbled unicode", aliases=("nick",)))
    register(Command("fakeaddress", cmd_fakeaddress, "bulk", "fakeaddress [count]", "fake addresses", needs_chat=True, aliases=("address",)))
    register(Command("mashnames", cmd_mashnames, "bulk", "mashnames <a> <b>", "mash two names", needs_chat=True, aliases=("combine",)))
    register(Command("everyonelink", cmd_everyonelink, "bulk", "everyonelink", "classic everyone-in-URL meme", needs_chat=True))
    register(Command("dm", cmd_dm, "bulk", "dm <user> <msg>", "send a single DM", user_target=True))
    register(Command("dmall", cmd_dmall, "bulk", "dmall --confirm <msg>", "DM your contacts (needs --confirm)"))


_reg()
