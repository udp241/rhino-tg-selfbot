from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Optional

from utils.parse import inject_chat, resolve_alias

from .context import Ctx
from .registry import get_command, load_commands


@dataclass
class CommandHandler:
    client: object
    config: dict
    me: object = None
    current_chat_id: Optional[int] = None
    current_chat_name: Optional[str] = None
    watch_chat_id: Optional[int] = None
    start_tasks: bool = True
    _started_tasks: bool = False
    _tasks: list = field(default_factory=list)

    def __post_init__(self):
        load_commands()
        if self.start_tasks and not self._started_tasks:
            from .afk import load_on_startup as afk_load
            from .personal import reminder_ticker, sched_ticker

            afk_load()
            self._tasks.append(asyncio.create_task(reminder_ticker(self)))
            self._tasks.append(asyncio.create_task(sched_ticker(self)))
            self._started_tasks = True

    async def process(
        self,
        cmd: str,
        args: list[str],
        *,
        chat_id: Optional[int] = None,
        event=None,
        source: str = "cli",
    ) -> None:
        load_commands()
        name = resolve_alias(cmd)
        spec = get_command(name)
        if spec is None:
            raise ValueError(f"unknown command: {cmd}")
        if spec.cli_only and source == "prefix":
            raise ValueError(f"{spec.name} is CLI-only — run it from the terminal")

        effective_chat = chat_id if chat_id is not None else self.current_chat_id
        call_args = list(args)
        if source == "prefix":
            call_args = inject_chat(call_args, effective_chat, spec.needs_chat)

        ctx = Ctx(
            client=self.client,
            config=self.config,
            handler=self,
            chat_id=effective_chat,
            event=event,
            source=source,
            me=self.me,
        )
        await spec.func(ctx, call_args)
