from __future__ import annotations

import asyncio
import html
import io
import random
from urllib.parse import quote

from utils.http import get_json
from utils.tg import display_name, download_profile_bytes

from .context import Ctx
from .registry import Command, register
from .resolve import resolve_user, take_user, user_label

_ACTION_FALLBACK = {
    "hug": "https://nekos.best/api/v2/hug",
    "pat": "https://nekos.best/api/v2/pat",
    "kiss": "https://nekos.best/api/v2/kiss",
    "slap": "https://nekos.best/api/v2/slap",
    "smug": "https://nekos.best/api/v2/smug",
    "tickle": "https://nekos.best/api/v2/tickle",
    "feed": "https://nekos.best/api/v2/feed",
}


async def _chat_user(ctx: Ctx, args: list[str], *, optional_user: bool = False):
    chat_ref, rest = ctx.take_chat(args)
    entity = await ctx.resolve_chat(chat_ref)
    if rest:
        user, rest = await take_user(ctx, rest)
    elif optional_user:
        user = await resolve_user(ctx, None)
    else:
        user, rest = await take_user(ctx, rest)
    return entity, user, rest


async def _send(ctx: Ctx, entity, text: str, *, file=None, literal: bool = False):
    if literal:
        await ctx.send(entity, html.escape(text, quote=False), file=file, parse_mode="html")
    else:
        await ctx.send(entity, text, file=file)
    if ctx.source == "cli":
        print(text)


def tokengrab_text(user, reason: str = "unknown reason") -> str:
    return f"{user_label(user)} has been token grabbed for {reason}  [meme, not real]"


def fakeipban_text(user, reason: str = "---") -> str:
    return f"{user_label(user)} has been IP-blacklisted ({reason})  [meme, not real]"


def fakenitro_text() -> str:
    pool = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
    code = "".join(random.choice(pool) for _ in range(16))
    return f"t.me/giftcode/{code}  [fake premium gift meme, not a real code]"


def swat_text(user, me) -> str:
    return (
        f"{user_label(user)} has been swatted by {display_name(me) if me else 'you'} 🚓\n"
        "[joke text only]"
    )


async def cmd_swat(ctx: Ctx, args: list[str]) -> None:
    entity, user, _ = await _chat_user(ctx, args)
    await _send(ctx, entity, swat_text(user, ctx.me), literal=True)


async def cmd_tokengrab(ctx: Ctx, args: list[str]) -> None:
    entity, user, rest = await _chat_user(ctx, args)
    reason = " ".join(rest) or "unknown reason"
    await _send(ctx, entity, tokengrab_text(user, reason), literal=True)


async def cmd_fakeipban(ctx: Ctx, args: list[str]) -> None:
    entity, user, rest = await _chat_user(ctx, args)
    reason = " ".join(rest) or "---"
    await _send(ctx, entity, fakeipban_text(user, reason), literal=True)


async def cmd_fakenitro(ctx: Ctx, args: list[str]) -> None:
    chat_ref, _ = ctx.take_chat(args)
    entity = await ctx.resolve_chat(chat_ref)
    await _send(ctx, entity, fakenitro_text())


async def cmd_dick(ctx: Ctx, args: list[str]) -> None:
    entity, user, _ = await _chat_user(ctx, args, optional_user=True)
    size = random.randint(1, 15)
    await _send(ctx, entity, f"{display_name(user)}'s size:  8{'=' * size}D", literal=True)


async def cmd_howgay(ctx: Ctx, args: list[str]) -> None:
    chat_ref, rest = ctx.take_chat(args)
    entity = await ctx.resolve_chat(chat_ref)
    if rest:
        try:
            user = await resolve_user(ctx, rest[0] if rest[0].startswith("@") or rest[0].lstrip("-").isdigit() else None)
            target = user_label(user) if (rest[0].startswith("@") or rest[0].lstrip("-").isdigit()) else " ".join(rest)
        except Exception:
            target = " ".join(rest)
    else:
        user = await resolve_user(ctx, None)
        target = user_label(user)
    await _send(ctx, entity, f"{target} is {random.randint(0, 100)}% gay", literal=True)


async def cmd_howfemboy(ctx: Ctx, args: list[str]) -> None:
    chat_ref, rest = ctx.take_chat(args)
    entity = await ctx.resolve_chat(chat_ref)
    if rest and (rest[0].startswith("@") or rest[0].lstrip("-").isdigit()):
        try:
            target = user_label(await resolve_user(ctx, rest[0]))
        except Exception:
            target = " ".join(rest)
    elif rest:
        target = " ".join(rest)
    else:
        target = user_label(await resolve_user(ctx, None))
    await _send(ctx, entity, f"{target} is {random.randint(0, 100)}% femboy", literal=True)


def _tweet_font(size: int, bold: bool = False):
    from PIL import ImageFont

    names = ["segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"] if bold else ["segoeui.ttf", "arial.ttf", "DejaVuSans.ttf"]
    for name in names:
        for path in (name, f"C:/Windows/Fonts/{name}", f"/usr/share/fonts/truetype/dejavu/{name}"):
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                continue
    return ImageFont.load_default()


def _wrap_text(draw, text: str, font, width: int) -> list[str]:
    lines = []
    for para in text.splitlines() or [""]:
        current = ""
        for word in para.split(" "):
            trial = word if not current else f"{current} {word}"
            if draw.textlength(trial, font=font) <= width:
                current = trial
                continue
            if current:
                lines.append(current)
            while draw.textlength(word, font=font) > width:
                cut = len(word)
                while cut > 1 and draw.textlength(word[:cut], font=font) > width:
                    cut -= 1
                lines.append(word[:cut])
                word = word[cut:]
            current = word
        lines.append(current)
    return lines


def _tweet_image(username: str, text: str) -> bytes:
    from PIL import Image, ImageDraw

    width, pad = 960, 48
    name_font = _tweet_font(34, bold=True)
    handle_font = _tweet_font(28)
    body_font = _tweet_font(46)
    small_font = _tweet_font(26)
    bold_small = _tweet_font(26, bold=True)
    draw = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    lines = _wrap_text(draw, text, body_font, width - pad * 2)
    line_h = 60
    top = 150
    height = top + line_h * len(lines) + 206
    img = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(img)
    draw.ellipse((pad, 36, pad + 84, 120), fill=(207, 217, 222))
    draw.ellipse((pad + 30, 52, pad + 54, 76), fill=(139, 152, 165))
    draw.pieslice((pad + 16, 80, pad + 68, 132), 180, 360, fill=(139, 152, 165))
    draw.text((pad + 104, 38), username, font=name_font, fill=(15, 20, 25))
    draw.text((pad + 104, 82), f"@{username}", font=handle_font, fill=(83, 100, 113))
    y = top
    for line in lines:
        draw.text((pad, y), line, font=body_font, fill=(15, 20, 25))
        y += line_h
    y += 24
    draw.text((pad, y), "3:44 PM - 22 Apr 2018", font=small_font, fill=(83, 100, 113))
    y += 52
    draw.line((pad, y, width - pad, y), fill=(239, 243, 244), width=2)
    y += 22
    x = pad
    for value, label in (("61,106", "Retweets"), ("172,318", "Likes")):
        draw.text((x, y), value, font=bold_small, fill=(15, 20, 25))
        x += draw.textlength(value, font=bold_small) + 8
        draw.text((x, y), label, font=small_font, fill=(83, 100, 113))
        x += draw.textlength(label, font=small_font) + 28
    out = io.BytesIO()
    img.save(out, format="PNG")
    return out.getvalue()


async def cmd_tweet(ctx: Ctx, args: list[str]) -> None:
    chat_ref, rest = ctx.take_chat(args)
    entity = await ctx.resolve_chat(chat_ref)
    if len(rest) < 2:
        raise ValueError("usage: tweet [chat] <username> <text...>")
    username = rest[0].lstrip("@")
    text = " ".join(rest[1:])
    if not username:
        raise ValueError("usage: tweet [chat] <username> <text...>")
    try:
        buf = io.BytesIO(_tweet_image(username, text))
        buf.name = "tweet.png"
        await ctx.send(entity, file=buf)
        if ctx.source == "cli":
            print(f"tweet @{username}: {text}")
        return
    except Exception:
        pass
    api = f"https://nekobot.xyz/api/imagegen?type=tweet&username={quote(username)}&text={quote(text)}"
    try:
        data = await get_json(api)
        url = data.get("message")
        if url:
            await ctx.send(entity, file=url)
            if ctx.source == "cli":
                print(url)
            return
    except Exception:
        pass
    await _send(ctx, entity, f"@{username}: {text}", literal=True)


async def _deepfry_bytes(raw: bytes) -> bytes:
    from PIL import Image, ImageEnhance, ImageFilter, ImageOps

    img = Image.open(io.BytesIO(raw)).convert("RGB")
    img = ImageOps.exif_transpose(img)
    img = ImageEnhance.Contrast(img).enhance(2.4)
    img = ImageEnhance.Color(img).enhance(2.8)
    img = ImageEnhance.Sharpness(img).enhance(3.0)
    img = img.filter(ImageFilter.EDGE_ENHANCE_MORE)
    out = io.BytesIO()
    img.save(out, format="JPEG", quality=12)
    return out.getvalue()


async def cmd_fry(ctx: Ctx, args: list[str]) -> None:
    entity, user, _ = await _chat_user(ctx, args, optional_user=True)
    raw = await download_profile_bytes(ctx.client, user)
    if not raw:
        raise RuntimeError("no profile photo to fry")
    try:
        fried = await _deepfry_bytes(raw)
    except Exception:
        raise RuntimeError("could not read that profile photo")
    buf = io.BytesIO(fried)
    buf.name = "fry.jpg"
    await ctx.send(entity, html.escape(f"fried {user_label(user)}", quote=False), file=buf, parse_mode="html")
    if ctx.source == "cli":
        print(f"fried {user_label(user)}")


async def cmd_mashmembers(ctx: Ctx, args: list[str]) -> None:
    chat_ref, rest = ctx.take_chat(args)
    source = chat_ref
    if rest and (rest[0].startswith("@") or rest[0].lstrip("-").isdigit()):
        source = rest[0]
    entity = await ctx.resolve_chat(chat_ref)
    source_ent = await ctx.resolve_chat(source)
    members = []
    async for user in ctx.client.iter_participants(source_ent, limit=200):
        members.append(user)
        if len(members) >= 200:
            break
    if len(members) < 2:
        raise RuntimeError("need at least 2 members in that chat")
    a, b = random.sample(members, 2)
    n1, n2 = display_name(a), display_name(b)
    from utils.textfx import mash_names
    await _send(ctx, entity, mash_names(n1, n2), literal=True)


async def _action_url(kind: str) -> str:
    try:
        data = await get_json(f"https://nekos.life/api/v2/img/{kind}")
        if data.get("url"):
            return data["url"]
    except Exception:
        pass
    data = await get_json(_ACTION_FALLBACK[kind])
    results = data.get("results") or []
    if results and results[0].get("url"):
        return results[0]["url"]
    raise RuntimeError(f"could not fetch {kind} gif")


async def _action(ctx: Ctx, args: list[str], kind: str) -> None:
    entity, user, _ = await _chat_user(ctx, args)
    url = await _action_url(kind)
    me = display_name(ctx.me) if ctx.me else "you"
    caption = f"{user_label(user)} got a {kind} from {me}"
    await ctx.send(entity, html.escape(caption, quote=False), file=url, parse_mode="html")
    if ctx.source == "cli":
        print(caption)
        print(url)


async def cmd_hug(ctx: Ctx, args): await _action(ctx, args, "hug")
async def cmd_pat(ctx: Ctx, args): await _action(ctx, args, "pat")
async def cmd_kiss(ctx: Ctx, args): await _action(ctx, args, "kiss")
async def cmd_slap(ctx: Ctx, args): await _action(ctx, args, "slap")
async def cmd_smug(ctx: Ctx, args): await _action(ctx, args, "smug")
async def cmd_tickle(ctx: Ctx, args): await _action(ctx, args, "tickle")
async def cmd_feed(ctx: Ctx, args): await _action(ctx, args, "feed")


async def cmd_hack(ctx: Ctx, args: list[str]) -> None:
    entity, user, _ = await _chat_user(ctx, args)
    msg = await ctx.send(
        entity, html.escape(f"--- hacking {user_label(user)} ---", quote=False), parse_mode="html"
    )
    steps = [
        "connecting to mainframe...",
        f"found email: {getattr(user, 'username', None) or user.id}@example.com",
        "bypassing 2FA...",
        f"got {user_label(user)}'s account. ez  [joke]",
    ]
    for step in steps:
        await asyncio.sleep(1.5)
        try:
            await msg.edit(html.escape(step, quote=False), parse_mode="html")
        except Exception:
            break


async def cmd_faketoken(ctx: Ctx, args: list[str]) -> None:
    import base64
    entity, user, _ = await _chat_user(ctx, args, optional_user=True)
    encoded = base64.b64encode(str(user.id).encode("utf-8")).decode("ascii")
    fake = encoded + ".XxXxXx." + "".join(random.choices("abcdefghijklmnopqrstuvwxyz0123456789", k=27))
    await _send(ctx, entity, f"{fake}  [fake token meme, not a real credential]")


def _reg():
    register(Command("swat", cmd_swat, "memes", "swat [user]", "joke swat text", needs_chat=True, user_target=True))
    register(Command("tokengrab", cmd_tokengrab, "memes", "tokengrab [user] [reason]", "harmless joke text only", needs_chat=True, user_target=True, aliases=("tgrab",)))
    register(Command("fakeipban", cmd_fakeipban, "memes", "fakeipban [user] [reason]", "joke IP-ban text", needs_chat=True, user_target=True, aliases=("ipblacklist",)))
    register(Command("fakenitro", cmd_fakenitro, "memes", "fakenitro", "fake premium gift meme", needs_chat=True))
    register(Command("fry", cmd_fry, "memes", "fry [user]", "deepfry a profile photo", needs_chat=True, user_target=True))
    register(Command("tweet", cmd_tweet, "memes", "tweet <username> <text>", "fake tweet image", needs_chat=True, user_target=True))
    register(Command("dick", cmd_dick, "memes", "dick [user]", "joke size meter", needs_chat=True, user_target=True))
    register(Command("howgay", cmd_howgay, "memes", "howgay [user|name]", "joke percentage", needs_chat=True, user_target=True))
    register(Command("howfemboy", cmd_howfemboy, "memes", "howfemboy [user|name]", "joke percentage", needs_chat=True, user_target=True))
    register(Command("mashmembers", cmd_mashmembers, "memes", "mashmembers [chat]", "mash two member names", needs_chat=True, aliases=("genname",)))
    register(Command("hack", cmd_hack, "memes", "hack [user]", "joke hacking animation", needs_chat=True, user_target=True))
    register(Command("faketoken", cmd_faketoken, "memes", "faketoken [user]", "fake token-shaped meme string", needs_chat=True, user_target=True))
    for name, fn in (
        ("hug", cmd_hug), ("pat", cmd_pat), ("kiss", cmd_kiss), ("slap", cmd_slap),
        ("smug", cmd_smug), ("tickle", cmd_tickle), ("feed", cmd_feed),
    ):
        register(Command(name, fn, "memes", f"{name} [user]", f"{name} GIF", needs_chat=True, user_target=True))


_reg()
