from __future__ import annotations

import json
import time
from datetime import datetime, timedelta, timezone

from telethon.tl.functions.channels import GetParticipantsRequest
from telethon.tl.types import ChannelParticipantsKicked

from utils.branding import info, success, warn
from utils.flood import call_with_flood_wait, pace
from utils.parse import parse_duration, strip_confirm
from utils.paths import BACKUPS_DIR, EXPORTS_DIR
from utils.tg import display_name, entity_kind, is_fatal_bulk_error, peer_id_of

from .context import Ctx
from .registry import Command, register
from .resolve import take_user, user_label

ADMIN_PACE = 1.0


def _need_confirm(args: list[str], warning: str) -> tuple[list[str], bool]:
    cleaned, confirmed = strip_confirm(args)
    if not confirmed:
        warn(warning)
        return cleaned, False
    return cleaned, True


NO_RESTRICT_IN_GROUP = "telegram only supports bans/mutes per user in supergroups and channels, not basic groups"
MUTE_MIN = 30
MUTE_MAX = 366 * 86400


async def _chat_and_user(ctx: Ctx, args: list[str]):
    chat_ref, rest = ctx.take_chat(args)
    entity = await ctx.resolve_chat(chat_ref)
    user, rest = await take_user(ctx, rest, fallback_self=False)
    return entity, user, rest


def _is_basic_group(entity) -> bool:
    return entity_kind(entity) == "group"


async def cmd_kick(ctx: Ctx, args: list[str]) -> None:
    entity, user, _ = await _chat_and_user(ctx, args)
    await call_with_flood_wait(ctx.client.kick_participant, entity, user)
    success(f"kicked {user_label(user)} from {display_name(entity)}")


async def cmd_ban(ctx: Ctx, args: list[str]) -> None:
    entity, user, _ = await _chat_and_user(ctx, args)
    if _is_basic_group(entity):
        await call_with_flood_wait(ctx.client.kick_participant, entity, user)
        success(f"kicked {user_label(user)} from {display_name(entity)} (basic groups can't ban)")
        return
    await call_with_flood_wait(ctx.client.edit_permissions, entity, user, view_messages=False)
    success(f"banned {user_label(user)} from {display_name(entity)}")


async def cmd_unban(ctx: Ctx, args: list[str]) -> None:
    entity, user, _ = await _chat_and_user(ctx, args)
    if _is_basic_group(entity):
        raise ValueError(NO_RESTRICT_IN_GROUP)
    await call_with_flood_wait(ctx.client.edit_permissions, entity, user)
    success(f"unbanned {user_label(user)} in {display_name(entity)}")


async def cmd_mute(ctx: Ctx, args: list[str]) -> None:
    entity, user, rest = await _chat_and_user(ctx, args)
    if _is_basic_group(entity):
        raise ValueError(NO_RESTRICT_IN_GROUP)
    until = None
    if rest:
        seconds = parse_duration(rest[0])
        if seconds < MUTE_MIN or seconds > MUTE_MAX:
            raise ValueError("mute duration must be between 30s and 366d, telegram treats anything outside that as permanent")
        until = datetime.now(timezone.utc) + timedelta(seconds=seconds)
    kwargs = {"send_messages": False}
    if until is not None:
        kwargs["until_date"] = until
    await call_with_flood_wait(ctx.client.edit_permissions, entity, user, **kwargs)
    success(f"muted {user_label(user)}" + (f" until {until.isoformat()}" if until else ""))


async def cmd_unmute(ctx: Ctx, args: list[str]) -> None:
    entity, user, _ = await _chat_and_user(ctx, args)
    if _is_basic_group(entity):
        raise ValueError(NO_RESTRICT_IN_GROUP)
    await call_with_flood_wait(ctx.client.edit_permissions, entity, user, send_messages=True)
    success(f"unmuted {user_label(user)}")


async def cmd_pin(ctx: Ctx, args: list[str]) -> None:
    chat_ref, rest = ctx.take_chat(args)
    entity = await ctx.resolve_chat(chat_ref)
    msg = None
    if rest and rest[0].isdigit():
        got = await ctx.client.get_messages(entity, ids=int(rest[0]))
        msg = got
    else:
        msg = await ctx.reply_message()
    if msg is None:
        raise ValueError("reply to a message or pass a message id")
    await call_with_flood_wait(ctx.client.pin_message, entity, msg, notify=False)
    success(f"pinned message {msg.id}")


async def cmd_unpin(ctx: Ctx, args: list[str]) -> None:
    chat_ref, rest = ctx.take_chat(args)
    entity = await ctx.resolve_chat(chat_ref)
    if rest and rest[0].lower() == "all":
        await call_with_flood_wait(ctx.client.unpin_message, entity, None)
        success("unpinned all")
        return
    msg_id = int(rest[0]) if rest and rest[0].isdigit() else None
    if msg_id is None:
        replied = await ctx.reply_message()
        msg_id = replied.id if replied else None
    if msg_id is None:
        raise ValueError("reply to a message or pass a message id (or `unpin all`)")
    await call_with_flood_wait(ctx.client.unpin_message, entity, msg_id)
    success(f"unpinned message {msg_id}")


async def cmd_fetchmembers(ctx: Ctx, args: list[str]) -> None:
    chat_ref, rest = ctx.take_chat(args)
    entity = await ctx.resolve_chat(chat_ref)
    limit = None
    if rest and rest[0].isdigit():
        limit = int(rest[0])
    EXPORTS_DIR.mkdir(parents=True, exist_ok=True)
    cid = peer_id_of(entity)
    rows = []
    count = 0
    async for user in ctx.client.iter_participants(entity, limit=limit):
        rows.append({
            "id": user.id,
            "username": user.username,
            "first_name": user.first_name,
            "last_name": user.last_name,
            "bot": bool(user.bot),
        })
        count += 1
        if count % 100 == 0:
            info(f"  fetched {count}...")
            await pace(0.4)
    path = EXPORTS_DIR / f"members_{cid}.json"
    path.write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")
    success(f"exported {len(rows)} members -> {path}")


async def cmd_backup(ctx: Ctx, args: list[str]) -> None:
    if not args:
        raise ValueError("usage: backup save [chat_id]  |  backup list")
    sub = args[0].lower()
    if sub == "list":
        BACKUPS_DIR.mkdir(parents=True, exist_ok=True)
        files = sorted(BACKUPS_DIR.glob("*.json"))
        if not files:
            await ctx.out("(no backups)")
            return
        await ctx.out("\n".join(f.name for f in files))
        return
    if sub != "save":
        raise ValueError("usage: backup save [chat_id]  |  backup list")
    chat_ref, _ = ctx.take_chat(args[1:])
    entity = await ctx.resolve_chat(chat_ref)
    admins = []
    members_sample = []
    try:
        async for user in ctx.client.iter_participants(entity, filter=None, limit=200):
            members_sample.append({"id": user.id, "username": user.username, "name": display_name(user)})
            await pace(0.05)
    except Exception:
        pass
    try:
        async for user in ctx.client.iter_participants(entity, filter="admin"):
            admins.append({"id": user.id, "username": user.username, "name": display_name(user)})
    except Exception:
        pass
    payload = {
        "id": peer_id_of(entity),
        "name": display_name(entity),
        "type": entity_kind(entity),
        "username": getattr(entity, "username", None),
        "saved_at": int(time.time()),
        "admins": admins,
        "members_sample": members_sample,
    }
    BACKUPS_DIR.mkdir(parents=True, exist_ok=True)
    path = BACKUPS_DIR / f"{peer_id_of(entity)}_{int(time.time())}.json"
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    success(f"saved backup -> {path}")


async def _iter_banned(client, entity):
    offset = 0
    while True:
        result = await call_with_flood_wait(
            client,
            GetParticipantsRequest(
                channel=entity,
                filter=ChannelParticipantsKicked(""),
                offset=offset,
                limit=100,
                hash=0,
            ),
        )
        users = {u.id: u for u in result.users}
        if not result.participants:
            break
        for p in result.participants:
            uid = getattr(p, "user_id", None) or getattr(getattr(p, "peer", None), "user_id", None)
            if uid and uid in users:
                yield users[uid]
        offset += len(result.participants)
        if len(result.participants) < 100:
            break
        await pace(0.5)


async def cmd_massunban(ctx: Ctx, args: list[str]) -> None:
    chat_ref, rest = ctx.take_chat(args)
    rest, ok = _need_confirm(rest, "this will unban EVERYONE in the chat. re-run with --confirm to proceed")
    entity = await ctx.resolve_chat(chat_ref)
    if not ok:
        return
    if _is_basic_group(entity):
        raise ValueError(NO_RESTRICT_IN_GROUP)
    unbanned = 0
    failed = 0
    async for user in _iter_banned(ctx.client, entity):
        try:
            await call_with_flood_wait(ctx.client.edit_permissions, entity, user)
            unbanned += 1
        except Exception as exc:
            if is_fatal_bulk_error(exc):
                warn(f"massunban stopped: {type(exc).__name__}: {exc}")
                break
            failed += 1
        await pace(1.2)
    info(f"unbanned {unbanned}, {failed} failed")


async def cmd_massban(ctx: Ctx, args: list[str]) -> None:
    chat_ref, rest = ctx.take_chat(args)
    rest, ok = _need_confirm(rest, "this will ban ALL members of the chat. re-run with --confirm")
    entity = await ctx.resolve_chat(chat_ref)
    if not ok:
        return
    basic = _is_basic_group(entity)
    if basic:
        warn("basic group, kicking members instead of banning")
    me_id = ctx.me_id
    banned = 0
    skipped = 0
    failed = 0
    async for user in ctx.client.iter_participants(entity):
        if user.id == me_id or getattr(user, "is_self", False):
            skipped += 1
            continue
        try:
            if basic:
                await call_with_flood_wait(ctx.client.kick_participant, entity, user)
            else:
                await call_with_flood_wait(ctx.client.edit_permissions, entity, user, view_messages=False)
            banned += 1
            if banned % 10 == 0:
                info(f"  ... {banned} banned")
        except Exception as exc:
            if is_fatal_bulk_error(exc):
                warn(f"massban stopped: {type(exc).__name__}: {exc}")
                break
            failed += 1
        await pace(1.2)
    info(f"{'kicked' if basic else 'banned'} {banned}, skipped {skipped}, {failed} failed")


async def cmd_masskick(ctx: Ctx, args: list[str]) -> None:
    chat_ref, rest = ctx.take_chat(args)
    rest, ok = _need_confirm(rest, "this will kick ALL members of the chat. re-run with --confirm")
    entity = await ctx.resolve_chat(chat_ref)
    if not ok:
        return
    me_id = ctx.me_id
    kicked = 0
    skipped = 0
    failed = 0
    async for user in ctx.client.iter_participants(entity):
        if user.id == me_id:
            skipped += 1
            continue
        try:
            await call_with_flood_wait(ctx.client.kick_participant, entity, user)
            kicked += 1
            if kicked % 10 == 0:
                info(f"  ... {kicked} kicked")
        except Exception as exc:
            if is_fatal_bulk_error(exc):
                warn(f"masskick stopped: {type(exc).__name__}: {exc}")
                break
            failed += 1
        await pace(1.0)
    info(f"kicked {kicked}, skipped {skipped}, {failed} failed")


async def cmd_dmguild(ctx: Ctx, args: list[str]) -> None:
    chat_ref, rest = ctx.take_chat(args)
    rest, confirmed = strip_confirm(rest)
    if not confirmed:
        warn("this will DM every member of the chat. re-run with --confirm <message>")
        return
    if not rest:
        raise ValueError("usage: dmguild [chat_id] --confirm <message...>")
    entity = await ctx.resolve_chat(chat_ref)
    body = " ".join(rest)
    me_id = ctx.me_id
    sent = 0
    failed = 0
    async for user in ctx.client.iter_participants(entity):
        if user.bot or user.id == me_id:
            continue
        try:
            await call_with_flood_wait(ctx.client.send_message, user, body)
            sent += 1
            if sent % 10 == 0:
                info(f"  ... {sent} sent")
        except Exception as exc:
            if is_fatal_bulk_error(exc):
                warn(f"dmguild stopped: {type(exc).__name__}: {exc}")
                break
            failed += 1
        await pace(3.0)
    info(f"sent {sent}, {failed} failed")


async def cmd_nuke(ctx: Ctx, args: list[str]) -> None:
    chat_ref, rest = ctx.take_chat(args)
    rest, ok = _need_confirm(
        rest,
        "this will ban all members (except you) in the chat. re-run with --confirm",
    )
    entity = await ctx.resolve_chat(chat_ref)
    if not ok:
        return
    if _is_basic_group(entity):
        raise ValueError(NO_RESTRICT_IN_GROUP)
    info(f"== nuking {display_name(entity)} ==")
    await cmd_massban(ctx, [str(peer_id_of(entity)), "--confirm"])
    info(f"== nuke complete: {display_name(entity)} ==")


def _reg():
    register(Command("kick", cmd_kick, "admin", "kick [chat] [user]", "kick a member", needs_chat=True, user_target=True))
    register(Command("ban", cmd_ban, "admin", "ban [chat] [user]", "ban a member", needs_chat=True, user_target=True))
    register(Command("unban", cmd_unban, "admin", "unban [chat] [user]", "unban a user", needs_chat=True, user_target=True))
    register(Command("mute", cmd_mute, "admin", "mute [chat] [user] [duration]", "mute a member", needs_chat=True, user_target=True))
    register(Command("unmute", cmd_unmute, "admin", "unmute [chat] [user]", "unmute a member", needs_chat=True, user_target=True))
    register(Command("pin", cmd_pin, "admin", "pin [chat] [msg_id]", "pin a message", needs_chat=True))
    register(Command("unpin", cmd_unpin, "admin", "unpin [chat] [msg_id|all]", "unpin a message", needs_chat=True))
    register(Command("fetchmembers", cmd_fetchmembers, "admin", "fetchmembers [chat_id] [limit]", "export members to exports/", needs_chat=True))
    register(Command("backup", cmd_backup, "admin", "backup save/list", "save group metadata to backups/", needs_chat=True))
    register(Command("massunban", cmd_massunban, "admin", "massunban [chat] --confirm", "unban everyone (needs --confirm)", needs_chat=True))
    register(Command("massban", cmd_massban, "admin", "massban [chat] --confirm", "ban all members (needs --confirm)", needs_chat=True))
    register(Command("masskick", cmd_masskick, "admin", "masskick [chat] --confirm", "kick all members (needs --confirm)", needs_chat=True))
    register(Command("dmguild", cmd_dmguild, "admin", "dmguild [chat] --confirm <msg>", "DM chat members (needs --confirm)", needs_chat=True, aliases=("dmchat",)))
    register(Command("nuke", cmd_nuke, "admin", "nuke [chat] --confirm", "ban all members (needs --confirm)", needs_chat=True))


_reg()
