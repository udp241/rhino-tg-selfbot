from __future__ import annotations

import datetime
import os
import platform
import sys
import time

from utils.branding import RESET, WHITE, banner, info

from .context import Ctx
from .registry import Command, register

START_TIME = datetime.datetime.now(datetime.timezone.utc)


async def cmd_uptime(ctx: Ctx, args: list[str]) -> None:
    delta = datetime.datetime.now(datetime.timezone.utc) - START_TIME
    s = int(delta.total_seconds())
    d, s = divmod(s, 86400)
    h, s = divmod(s, 3600)
    m, s = divmod(s, 60)
    parts = []
    if d:
        parts.append(f"{d}d")
    if h:
        parts.append(f"{h}h")
    if m:
        parts.append(f"{m}m")
    parts.append(f"{s}s")
    text = f"uptime: {' '.join(parts)}"
    if ctx.source == "cli":
        info(f"uptime: {WHITE}{' '.join(parts)}{RESET}")
    else:
        await ctx.send(ctx.chat_id, text)


async def cmd_ping(ctx: Ctx, args: list[str]) -> None:
    start = time.perf_counter()
    if ctx.client is not None:
        await ctx.client.get_me()
    ms = (time.perf_counter() - start) * 1000
    text = f"latency: {ms:.0f}ms"
    if ctx.source == "cli":
        info(f"latency: {WHITE}{ms:.0f}ms{RESET}")
    else:
        await ctx.send(ctx.chat_id, text)


async def cmd_cls(ctx: Ctx, args: list[str]) -> None:
    if platform.system() == "Windows":
        os.system("cls")
    else:
        sys.stdout.write("\x1b[2J\x1b[H")
        sys.stdout.flush()
    print(banner())


def _reg():
    register(Command("uptime", cmd_uptime, "basics", "uptime", "how long the process has been running"))
    register(Command("ping", cmd_ping, "basics", "ping", "round-trip to Telegram"))
    register(Command("cls", cmd_cls, "basics", "cls", "clear the terminal", cli_only=True))


_reg()
