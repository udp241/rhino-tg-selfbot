from __future__ import annotations

from typing import Any, Optional

from utils.tg import display_name, resolve_entity

from .context import Ctx


def _looks_like_user_ref(token: str) -> bool:
    if not token:
        return False
    if token.startswith("@"):
        return True
    return token.lstrip("-").isdigit()


async def resolve_user(ctx: Ctx, token: Optional[str] = None):
    if ctx.client is None:
        raise RuntimeError("client is not connected")
    if token:
        return await resolve_entity(ctx.client, token)
    replied = await ctx.reply_message()
    if replied is not None:
        sender = await replied.get_sender()
        if sender is not None:
            return sender
        if getattr(replied, "sender_id", None):
            return await resolve_entity(ctx.client, replied.sender_id)
    if ctx.chat_id is not None:
        entity = await resolve_entity(ctx.client, ctx.chat_id)
        if getattr(entity, "first_name", None) is not None or getattr(entity, "bot", None) is not None:
            return entity
    if ctx.me is not None:
        return ctx.me
    raise ValueError("specify a user id / @username, or reply to their message")


async def take_user(ctx: Ctx, args: list[str]) -> tuple[Any, list[str]]:
    if args and _looks_like_user_ref(args[0]):
        user = await resolve_user(ctx, args[0])
        return user, args[1:]
    user = await resolve_user(ctx, None)
    return user, args


def user_label(user: Any) -> str:
    uname = getattr(user, "username", None)
    name = display_name(user)
    if uname:
        return f"{name} (@{uname})"
    return f"{name} ({getattr(user, 'id', '?')})"


def mention_html(user: Any) -> str:
    uid = getattr(user, "id", None)
    name = display_name(user)
    if uid is None:
        return name
    from utils.textfx import html_escape
    return f'<a href="tg://user?id={uid}">{html_escape(name)}</a>'
