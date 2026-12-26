from __future__ import annotations

import io
from typing import Any, Optional

from telethon.tl.types import Channel, Chat, User
from telethon.utils import get_display_name, get_peer_id

from .flood import call_with_flood_wait


def peer_id_of(entity: Any) -> int:
    try:
        return int(get_peer_id(entity))
    except Exception:
        return int(getattr(entity, "id", 0))


def entity_kind(entity: Any) -> str:
    if isinstance(entity, User):
        return "bot" if getattr(entity, "bot", False) else "user"
    if isinstance(entity, Chat):
        return "group"
    if isinstance(entity, Channel):
        if getattr(entity, "megagroup", False):
            return "supergroup"
        if getattr(entity, "broadcast", False):
            return "channel"
        return "channel"
    return type(entity).__name__.lower()


def display_name(entity: Any) -> str:
    try:
        name = get_display_name(entity)
        if name:
            return name
    except Exception:
        pass
    return str(getattr(entity, "title", None) or getattr(entity, "username", None) or getattr(entity, "id", "?"))


_dialogs_loaded: set[int] = set()


async def resolve_entity(client, ref: Any):
    if ref is None:
        raise ValueError("missing chat or user target")
    if isinstance(ref, str):
        token = ref.strip()
        if token.lstrip("-").isdigit():
            ref = int(token)
        else:
            ref = token
    try:
        return await call_with_flood_wait(client.get_entity, ref)
    except ValueError as exc:
        # raw ids fail until the session knows their access_hash
        if "input entity" not in str(exc).lower() or id(client) in _dialogs_loaded:
            raise
        _dialogs_loaded.add(id(client))
        await client.get_dialogs()
        return await call_with_flood_wait(client.get_entity, ref)


def is_fatal_bulk_error(exc: BaseException) -> bool:
    from telethon.errors import (
        ChatAdminRequiredError,
        ChatWriteForbiddenError,
        PeerFloodError,
        UserBannedInChannelError,
    )

    return isinstance(
        exc,
        (PeerFloodError, ChatWriteForbiddenError, UserBannedInChannelError, ChatAdminRequiredError),
    )


async def send_text(client, chat, text: str, **kwargs):
    async def _do():
        return await client.send_message(chat, text, **kwargs)

    return await call_with_flood_wait(_do)


async def send_file(client, chat, file, **kwargs):
    async def _do():
        return await client.send_file(chat, file, **kwargs)

    return await call_with_flood_wait(_do)


async def edit_text(message, text: str, **kwargs):
    async def _do():
        return await message.edit(text, **kwargs)

    return await call_with_flood_wait(_do)


async def delete_messages(client, chat, ids):
    async def _do():
        return await client.delete_messages(chat, ids)

    return await call_with_flood_wait(_do)


def bytes_file(data: bytes, name: str) -> io.BytesIO:
    buf = io.BytesIO(data)
    buf.name = name
    buf.seek(0)
    return buf


async def download_profile_bytes(client, entity) -> Optional[bytes]:
    buf = io.BytesIO()
    path = await call_with_flood_wait(client.download_profile_photo, entity, file=buf)
    if not path and buf.tell() == 0:
        return None
    return buf.getvalue() or None
