from __future__ import annotations

import html

from utils.branding import CYAN_DIM, GREEN, GREY, RESET, WHITE, info, success
from utils.tg import display_name, entity_kind, peer_id_of, resolve_entity, send_text

from .context import Ctx
from .helptext import format_help, format_help_overview, print_help
from .registry import Command, register


async def cmd_help(ctx: Ctx, args: list[str]) -> None:
    category = args[0] if args else None
    if ctx.source == "cli":
        print_help(category)
        return
    prefix = ctx.config.get("prefix", "$")
    if category:
        text = format_help(category, prefix=prefix)
    else:
        text = format_help_overview(prefix)
    await ctx.send(ctx.chat_id, text, parse_mode="html")


async def cmd_chats(ctx: Ctx, args: list[str]) -> None:
    if ctx.client is None:
        raise RuntimeError("client is not connected")
    limit = 50
    if args and args[0].isdigit():
        limit = max(1, min(int(args[0]), 200))
    rows = []
    async for dialog in ctx.client.iter_dialogs(limit=limit):
        kind = entity_kind(dialog.entity)
        current = bool(ctx.chat_id and dialog.id == ctx.chat_id)
        if ctx.source == "cli":
            star = f"{GREEN}*{RESET}" if current else " "
            print(f"  {star} {GREY}{dialog.id}{RESET}  {CYAN_DIM}[{kind}]{RESET}  {dialog.name}")
            rows.append(dialog)
        else:
            name = html.escape(dialog.name or "")
            if current:
                name = f"<b>{name}</b>"
            rows.append(f"<code>{dialog.id}</code> {kind} - {name}")
    if ctx.source == "cli":
        info(f"{len(rows)} dialog(s)")
    else:
        body = f"<b>dialogs</b> ({len(rows)})"
        if rows:
            body += "\n\n" + "\n".join(rows)
        await ctx.send(ctx.chat_id, body, parse_mode="html")


async def cmd_enter(ctx: Ctx, args: list[str]) -> None:
    if not args:
        raise ValueError("usage: enter <chat_id>")
    ref = args[0]
    entity = await resolve_entity(ctx.client, int(ref) if ref.lstrip("-").isdigit() else ref)
    cid = peer_id_of(entity)
    ctx.handler.current_chat_id = cid
    ctx.handler.current_chat_name = display_name(entity)
    ctx.chat_id = cid
    success(f"entered: {WHITE}{display_name(entity)}{RESET} {GREY}({cid}){RESET}")


async def cmd_leave(ctx: Ctx, args: list[str]) -> None:
    ctx.handler.current_chat_id = None
    ctx.handler.current_chat_name = None
    info("cleared current chat")


async def cmd_watch(ctx: Ctx, args: list[str]) -> None:
    ref, _ = ctx.take_chat(args)
    if ref is None:
        raise ValueError("usage: watch <chat_id>")
    entity = await resolve_entity(ctx.client, ref)
    cid = peer_id_of(entity)
    ctx.handler.watch_chat_id = cid
    success(f"watching {display_name(entity)} ({cid})")


async def cmd_unwatch(ctx: Ctx, args: list[str]) -> None:
    ctx.handler.watch_chat_id = None
    info("stopped watching")


async def cmd_qs(ctx: Ctx, args: list[str]) -> None:
    chat_ref, rest = ctx.take_chat(args)
    if chat_ref is None or not rest:
        raise ValueError("usage: qs <chat_id> <msg...>")
    text = " ".join(rest)
    entity = await resolve_entity(ctx.client, chat_ref)
    await send_text(ctx.client, entity, text)
    success(f"sent to {display_name(entity)}")


async def cmd_exit(ctx: Ctx, args: list[str]) -> None:
    info("shutting down...")
    if ctx.client is not None:
        await ctx.client.disconnect()


def _reg():
    register(Command("help", cmd_help, "basics", "help [category]", "command list", aliases=("h", "?")))
    register(Command("chats", cmd_chats, "basics", "chats [limit]", "list dialogs with ids/types", aliases=("c",), cli_only=False))
    register(Command("enter", cmd_enter, "basics", "enter <chat_id>", "select a current chat", aliases=("e",), cli_only=True))
    register(Command("leave", cmd_leave, "basics", "leave", "clear selected chat", cli_only=True))
    register(Command("watch", cmd_watch, "basics", "watch <chat_id>", "live-print incoming messages", aliases=("w",), needs_chat=True, cli_only=True))
    register(Command("unwatch", cmd_unwatch, "basics", "unwatch", "stop watching", cli_only=True))
    register(Command("qs", cmd_qs, "basics", "qs <chat_id> <msg...>", "quick-send to a chat", needs_chat=True))
    register(Command("exit", cmd_exit, "basics", "exit", "quit", aliases=("quit", "q"), cli_only=True))


_reg()
