from __future__ import annotations

import html
import io
from pathlib import Path

from telethon.errors import AboutTooLongError, FirstNameInvalidError
from telethon.tl.functions.account import UpdateProfileRequest
from telethon.tl.functions.photos import DeletePhotosRequest, UploadProfilePhotoRequest

from utils.branding import success
from utils.flood import call_with_flood_wait
from utils.http import get_bytes
from utils.paths import EXPORTS_DIR
from utils.tg import download_profile_bytes

from .context import Ctx
from .registry import Command, register
from .resolve import resolve_user, user_label


async def cmd_bio(ctx: Ctx, args: list[str]) -> None:
    if not args:
        raise ValueError("usage: bio <text...>")
    text = " ".join(args)
    try:
        await call_with_flood_wait(ctx.client, UpdateProfileRequest(about=text))
    except AboutTooLongError:
        raise ValueError("bio is too long, telegram allows 70 chars (140 with premium)")
    success(f"bio set: {text[:80]}")
    if ctx.source == "prefix":
        await ctx.out("bio updated")


async def cmd_name(ctx: Ctx, args: list[str]) -> None:
    if not args:
        raise ValueError("usage: name <first> [last]")
    first = args[0]
    last = " ".join(args[1:]) if len(args) > 1 else ""
    try:
        await call_with_flood_wait(ctx.client, UpdateProfileRequest(first_name=first, last_name=last))
    except FirstNameInvalidError:
        raise ValueError("telegram rejected that name, keep first and last under 64 chars")
    success(f"name set: {first} {last}".strip())
    if ctx.source == "prefix":
        await ctx.out("name updated")


async def cmd_pfp(ctx: Ctx, args: list[str]) -> None:
    path = None
    data = None
    if args and args[0].lower() == "clear":
        photos = await ctx.client.get_profile_photos("me", limit=1)
        if photos:
            await call_with_flood_wait(ctx.client, DeletePhotosRequest(id=list(photos)))
        success("profile photo cleared")
        if ctx.source == "prefix":
            await ctx.out("pfp cleared" if photos else "no profile photo to clear")
        return
    if args:
        candidate = Path(args[0]).expanduser()
        if candidate.exists():
            path = str(candidate)
        elif args[0].startswith("http://") or args[0].startswith("https://"):
            try:
                data = await get_bytes(args[0])
            except Exception:
                raise ValueError("could not download that image")
            if not data:
                raise ValueError("could not download that image")
        else:
            raise ValueError("usage: pfp <path_or_url>  or reply to a photo")
    else:
        replied = await ctx.reply_message()
        if replied is None or not replied.media:
            raise ValueError("usage: pfp <path_or_reply>")
        buf = io.BytesIO()
        await call_with_flood_wait(replied.download_media, file=buf)
        data = buf.getvalue()
        if not data:
            raise ValueError("could not download the replied media")
    if data is not None:
        buf = io.BytesIO(data)
        buf.name = "pfp.jpg"
        uploaded = await call_with_flood_wait(ctx.client.upload_file, buf)
    else:
        uploaded = await call_with_flood_wait(ctx.client.upload_file, path)
    await call_with_flood_wait(ctx.client, UploadProfilePhotoRequest(file=uploaded))
    success("profile photo updated")
    if ctx.source == "prefix":
        await ctx.out("pfp updated")


async def cmd_av(ctx: Ctx, args: list[str]) -> None:
    chat_ref, rest = ctx.take_chat(args)
    token = rest[0] if rest else None
    user = await resolve_user(ctx, token)
    data = await download_profile_bytes(ctx.client, user)
    if not data:
        raise ValueError(f"{user_label(user)} has no profile photo")
    target = chat_ref if chat_ref is not None else ctx.chat_id
    buf = io.BytesIO(data)
    buf.name = f"av_{user.id}.jpg"
    if target is not None:
        await ctx.send(target, file=buf, text=html.escape(user_label(user)), parse_mode="html")
        if ctx.source == "cli":
            print(f"sent avatar of {user_label(user)}")
    else:
        EXPORTS_DIR.mkdir(parents=True, exist_ok=True)
        out = EXPORTS_DIR / f"av_{user.id}.jpg"
        out.write_bytes(data)
        print(f"saved {out}")


def _reg():
    register(Command("bio", cmd_bio, "selfedit", "bio <text>", "set your bio"))
    register(Command("name", cmd_name, "selfedit", "name <first> [last]", "set your name"))
    register(Command("pfp", cmd_pfp, "selfedit", "pfp <path|url|clear> or reply to a photo", "set or clear profile photo"))
    register(Command("av", cmd_av, "selfedit", "av [user]", "fetch a user's profile photo", needs_chat=True, user_target=True))


_reg()
