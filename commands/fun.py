from __future__ import annotations

import html
import random

from utils.http import get_json

from .context import Ctx
from .registry import Command, register

_EIGHTBALL = [
    "definitely yes", "definitely not", "ask again later",
    "signs point to yes", "very doubtful", "without a doubt",
    "outlook good", "outlook not so good", "as I see it, yes",
    "reply hazy, try again",
]


async def _post(ctx: Ctx, args: list[str], text: str, file_url: str | None = None) -> None:
    chat_ref, _ = ctx.take_chat(args)
    if ctx.source == "cli":
        print(text if not file_url else f"{text}\n{file_url}")
    target = chat_ref if chat_ref is not None else ctx.chat_id
    if ctx.client is None or target is None:
        return
    if ctx.source == "cli" and chat_ref is None and ctx.chat_id is None:
        return
    if file_url:
        await ctx.send(target, text, file=file_url)
    else:
        await ctx.send(target, text)


async def cmd_8ball(ctx: Ctx, args: list[str]) -> None:
    chat_ref, rest = ctx.take_chat(args)
    if not rest:
        raise ValueError("usage: 8ball [chat_id] <question...>")
    text = f"🎱 Q: {' '.join(rest)}\nA: {random.choice(_EIGHTBALL)}"
    if ctx.source == "cli":
        print(text)
    target = chat_ref if chat_ref is not None else ctx.chat_id
    if ctx.client is None or target is None:
        return
    if ctx.source == "cli" and chat_ref is None and ctx.chat_id is None:
        return
    await ctx.send(target, html.escape(text, quote=False), parse_mode="html")


async def cmd_slot(ctx: Ctx, args: list[str]) -> None:
    fruits = "🍎🍊🍐🍋🍉🍇🍓🍒"
    a, b, c = random.choice(fruits), random.choice(fruits), random.choice(fruits)
    line = f"[ {a} {b} {c} ]"
    if a == b == c:
        result = "JACKPOT"
    elif a == b or b == c or a == c:
        result = "two of a kind"
    else:
        result = "no match"
    await _post(ctx, args, f"{line} — {result}")


async def cmd_minesweeper(ctx: Ctx, args: list[str]) -> None:
    chat_ref, rest = ctx.take_chat(args)
    size = 5
    if rest:
        try:
            size = max(2, min(8, int(rest[0])))
        except ValueError:
            pass
    bombs = {(random.randint(0, size - 1), random.randint(0, size - 1)) for _ in range(size - 1)}
    nums = ["1️⃣", "2️⃣", "3️⃣", "4️⃣", "5️⃣", "6️⃣", "7️⃣", "8️⃣"]
    rows = []
    cells = []
    for y in range(size):
        row = []
        line = []
        for x in range(size):
            if (x, y) in bombs:
                cell = "💣"
            else:
                count = sum(
                    (x + dx, y + dy) in bombs
                    for dx in (-1, 0, 1) for dy in (-1, 0, 1)
                    if (dx, dy) != (0, 0)
                )
                cell = nums[count - 1] if count else "⬜"
            row.append(f"||{cell}||")
            line.append(cell)
        rows.append("".join(row))
        cells.append(line)
    plain = "Click to play:\n" + "\n".join(rows)
    if ctx.source == "cli":
        print(plain)
    target = chat_ref if chat_ref is not None else ctx.chat_id
    if ctx.client is None or target is None:
        return
    if ctx.source == "prefix" or chat_ref is not None or ctx.chat_id is not None:
        from telethon.tl.types import MessageEntitySpoiler

        from utils.tg import send_text

        header = "Click to play:\n"
        offset = len(header.encode("utf-16-le")) // 2
        entities = []
        for line in cells:
            for cell in line:
                length = len(cell.encode("utf-16-le")) // 2
                entities.append(MessageEntitySpoiler(offset, length))
                offset += length
            offset += 1
        body = header + "\n".join("".join(line) for line in cells)
        await send_text(ctx.client, target, body, formatting_entities=entities)


async def cmd_cat(ctx: Ctx, args: list[str]) -> None:
    data = await get_json("https://api.thecatapi.com/v1/images/search")
    url = data[0]["url"]
    await _post(ctx, args, "cat", file_url=url)


async def cmd_dog(ctx: Ctx, args: list[str]) -> None:
    data = await get_json("https://dog.ceo/api/breeds/image/random")
    await _post(ctx, args, "dog", file_url=data["message"])


async def cmd_fox(ctx: Ctx, args: list[str]) -> None:
    data = await get_json("https://randomfox.ca/floof/")
    await _post(ctx, args, "fox", file_url=data["image"])


def _reg():
    register(Command("8ball", cmd_8ball, "fun", "8ball <question>", "magic 8-ball", needs_chat=True))
    register(Command("slot", cmd_slot, "fun", "slot", "slot machine", needs_chat=True))
    register(Command("minesweeper", cmd_minesweeper, "fun", "minesweeper [size]", "spoiler minesweeper board", needs_chat=True))
    register(Command("cat", cmd_cat, "fun", "cat", "random cat pic", needs_chat=True))
    register(Command("dog", cmd_dog, "fun", "dog", "random dog pic", needs_chat=True))
    register(Command("fox", cmd_fox, "fun", "fox", "random fox pic", needs_chat=True))


_reg()
