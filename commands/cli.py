from __future__ import annotations

import asyncio

from utils.branding import CYAN_DIM, GREY, RESET, WHITE, error, info, prompt as styled_prompt
from utils.parse import parse_command_line, resolve_alias
from utils.tg import display_name

from .handler import CommandHandler
from .helptext import print_help


class CLI:
    def __init__(self, client, handler: CommandHandler):
        self.client = client
        self.handler = handler

    async def _ainput(self, prompt: str) -> str:
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, lambda: input(prompt))

    async def run(self):
        info("Type help for commands.\n")
        while True:
            try:
                line = await self._ainput(styled_prompt())
            except (EOFError, KeyboardInterrupt):
                print()
                await self.client.disconnect()
                return
            line = line.strip()
            if not line:
                continue
            cmd, args = parse_command_line(line)
            if not cmd:
                continue
            cmd = resolve_alias(cmd)
            try:
                if cmd == "help":
                    print_help(args[0] if args else None)
                    continue
                await self.handler.process(
                    cmd,
                    args,
                    chat_id=self.handler.current_chat_id,
                    source="cli",
                )
            except ValueError as exc:
                error(str(exc))
            except Exception as exc:
                error(f"{type(exc).__name__}: {exc}")

    def print_watch(self, event) -> None:
        if self.handler.watch_chat_id is None:
            return
        if event.chat_id != self.handler.watch_chat_id:
            return
        sender = getattr(event, "sender", None)
        name = display_name(sender) if sender else str(event.sender_id)
        text = event.raw_text or ""
        print(
            f"\n{CYAN_DIM}[{event.chat_id}]{RESET} "
            f"{WHITE}{name}{RESET}{GREY}:{RESET} {text}"
        )
