from __future__ import annotations

import html

from utils.http import post_bytes
from utils.textfx import (
    bold_html,
    code_html,
    decode_text,
    devowel,
    encode_text,
    italic_html,
    mock_text,
    reverse_text,
    to_leet,
)

from .context import Ctx
from .registry import Command, register

_SCHEMES = {"base64", "b64", "hex", "base16", "rot13", "rot-13"}


async def _emit(ctx: Ctx, args: list[str], text: str, parse_mode: str | None = None, plain: str | None = None) -> None:
    chat_ref, _rest = ctx.take_chat(args)
    if ctx.source == "cli":
        print(text if plain is None else plain)
    target = chat_ref if chat_ref is not None else ctx.chat_id
    if ctx.client is None or target is None:
        return
    if ctx.source == "prefix" or chat_ref is not None or ctx.chat_id is not None:
        await ctx.send(target, text, parse_mode=parse_mode)


def _payload(ctx: Ctx, args: list[str]) -> tuple[list[str], str]:
    chat_ref, rest = ctx.take_chat(args)
    return rest, " ".join(rest)


async def cmd_ascii(ctx: Ctx, args: list[str]) -> None:
    rest, text = _payload(ctx, args)
    if not text:
        raise ValueError("usage: ascii <text...>")
    try:
        import pyfiglet
    except ImportError as exc:
        raise RuntimeError("install pyfiglet first: pip install pyfiglet") from exc
    art = pyfiglet.figlet_format(text).rstrip()
    if len(art) > 3500:
        art = art[:3500]
    chat_ref, _ = ctx.take_chat(args)
    if ctx.source == "cli":
        print(art)
    target = chat_ref if chat_ref is not None else ctx.chat_id
    if ctx.client is None or target is None:
        return
    if ctx.source == "prefix" or chat_ref is not None or ctx.chat_id is not None:
        await ctx.send(target, f"<pre>{chr(0x200B) if art[:1].isspace() else ""}{html.escape(art, quote=False)}</pre>", parse_mode="html")


async def cmd_hastebin(ctx: Ctx, args: list[str]) -> None:
    rest, text = _payload(ctx, args)
    if not text:
        raise ValueError("usage: hastebin <content...>")
    try:
        result = await post_bytes("https://paste.rs/", text.encode("utf-8"))
    except Exception as exc:
        raise RuntimeError("paste upload failed") from exc
    url = (result if isinstance(result, str) else str(result)).strip()
    if not url.startswith("https://"):
        raise RuntimeError("paste upload failed")
    await _emit(ctx, args, url)


async def cmd_encode(ctx: Ctx, args: list[str]) -> None:
    rest, _ = _payload(ctx, args)
    if not rest:
        raise ValueError("usage: encode [base64|hex|rot13] <text...>")
    scheme = "base64"
    if rest[0].lower() in _SCHEMES:
        scheme = rest[0].lower()
        rest = rest[1:]
    if not rest:
        raise ValueError("missing text")
    out = encode_text(" ".join(rest), scheme)
    await _emit(ctx, args, html.escape(out, quote=False), parse_mode="html", plain=out)


async def cmd_decode(ctx: Ctx, args: list[str]) -> None:
    rest, _ = _payload(ctx, args)
    if not rest:
        raise ValueError("usage: decode [base64|hex|rot13] <text...>")
    scheme = "base64"
    if rest[0].lower() in _SCHEMES:
        scheme = rest[0].lower()
        rest = rest[1:]
    if not rest:
        raise ValueError("missing text")
    out = decode_text(" ".join(rest), scheme)
    await _emit(ctx, args, html.escape(out, quote=False), parse_mode="html", plain=out)


async def cmd_leet(ctx: Ctx, args: list[str]) -> None:
    _, text = _payload(ctx, args)
    if not text:
        raise ValueError("usage: leet <text...>")
    out = to_leet(text)
    await _emit(ctx, args, html.escape(out, quote=False), parse_mode="html", plain=out)


async def cmd_devowel(ctx: Ctx, args: list[str]) -> None:
    _, text = _payload(ctx, args)
    if not text:
        raise ValueError("usage: devowel <text...>")
    out = devowel(text)
    await _emit(ctx, args, html.escape(out, quote=False), parse_mode="html", plain=out)


async def cmd_reverse(ctx: Ctx, args: list[str]) -> None:
    _, text = _payload(ctx, args)
    if not text:
        raise ValueError("usage: reverse <text...>")
    out = reverse_text(text)
    await _emit(ctx, args, html.escape(out, quote=False), parse_mode="html", plain=out)


async def cmd_bold(ctx: Ctx, args: list[str]) -> None:
    _, text = _payload(ctx, args)
    if not text:
        raise ValueError("usage: bold <text...>")
    await _emit(ctx, args, bold_html(text), parse_mode="html", plain=text)


async def cmd_italic(ctx: Ctx, args: list[str]) -> None:
    _, text = _payload(ctx, args)
    if not text:
        raise ValueError("usage: italic <text...>")
    await _emit(ctx, args, italic_html(text), parse_mode="html", plain=text)


async def cmd_code(ctx: Ctx, args: list[str]) -> None:
    _, text = _payload(ctx, args)
    if not text:
        raise ValueError("usage: code <text...>")
    await _emit(ctx, args, code_html(text), parse_mode="html", plain=text)


async def cmd_spoiler(ctx: Ctx, args: list[str]) -> None:
    _, text = _payload(ctx, args)
    if not text:
        raise ValueError("usage: spoiler <text...>")
    chat_ref, _ = ctx.take_chat(args)
    if ctx.source == "cli":
        print(text)
    target = chat_ref if chat_ref is not None else ctx.chat_id
    if ctx.client is None or target is None:
        return
    if ctx.source == "prefix" or chat_ref is not None or ctx.chat_id is not None:
        from telethon.tl.types import MessageEntitySpoiler

        from utils.tg import send_text

        length = len(text.encode("utf-16-le")) // 2
        await send_text(ctx.client, target, text, formatting_entities=[MessageEntitySpoiler(0, length)])


async def cmd_mock(ctx: Ctx, args: list[str]) -> None:
    _, text = _payload(ctx, args)
    if not text:
        raise ValueError("usage: mock <text...>")
    out = mock_text(text)
    await _emit(ctx, args, html.escape(out, quote=False), parse_mode="html", plain=out)


def _reg():
    register(Command("ascii", cmd_ascii, "fun", "ascii <text>", "figlet ASCII art", needs_chat=True))
    register(Command("hastebin", cmd_hastebin, "fun", "hastebin <text>", "paste text and return a URL", needs_chat=True))
    register(Command("encode", cmd_encode, "fun", "encode [base64|hex|rot13] <text>", "encode text", needs_chat=True))
    register(Command("decode", cmd_decode, "fun", "decode [base64|hex|rot13] <text>", "decode text", needs_chat=True))
    register(Command("leet", cmd_leet, "fun", "leet <text>", "1337-speak", needs_chat=True))
    register(Command("devowel", cmd_devowel, "fun", "devowel <text>", "strip vowels", needs_chat=True))
    register(Command("reverse", cmd_reverse, "fun", "reverse <text>", "reverse text", needs_chat=True))
    register(Command("bold", cmd_bold, "fun", "bold <text>", "bold text", needs_chat=True))
    register(Command("italic", cmd_italic, "fun", "italic <text>", "italic text", needs_chat=True))
    register(Command("code", cmd_code, "fun", "code <text>", "monospace text", needs_chat=True))
    register(Command("spoiler", cmd_spoiler, "fun", "spoiler <text>", "spoiler text", needs_chat=True))
    register(Command("mock", cmd_mock, "fun", "mock <text>", "aLtErNaTiNg case", needs_chat=True))


_reg()
