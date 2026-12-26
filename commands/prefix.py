from __future__ import annotations

import sys
from typing import TYPE_CHECKING

from utils.parse import parse_command_line, resolve_alias
from utils.tg import delete_messages

from .registry import get_command, load_commands

if TYPE_CHECKING:
    from .handler import CommandHandler

DEFAULT_PREFIX = "$"


async def handle_prefix_message(handler: "CommandHandler", event, prefix: str = DEFAULT_PREFIX) -> bool:
    load_commands()
    content = getattr(event, "raw_text", None) or getattr(getattr(event, "message", None), "message", "") or ""
    if not content.startswith(prefix):
        return False

    cmd, raw_args = parse_command_line(content, prefix=prefix)
    if not cmd:
        return False
    cmd = resolve_alias(cmd)

    chat_id = event.chat_id
    spec = get_command(cmd)

    from .snipe import ignore_delete

    ignore_delete(chat_id, event.id)
    try:
        await delete_messages(handler.client, chat_id, [event.id])
    except Exception:
        try:
            await event.delete()
        except Exception:
            pass

    if spec is not None and spec.cli_only:
        try:
            await handler.client.send_message(chat_id, f"{cmd} is CLI-only — run it from the terminal")
        except Exception:
            pass
        return True

    if cmd == "help":
        try:
            await handler.process("help", raw_args, chat_id=chat_id, event=event, source="prefix")
        except Exception as exc:
            sys.__stdout__.write(f"prefix help: {exc}\n")
        return True

    try:
        await handler.process(cmd, raw_args, chat_id=chat_id, event=event, source="prefix")
    except ValueError as exc:
        sys.__stdout__.write(f"prefix dispatch: {exc}\n")
        try:
            await handler.client.send_message(chat_id, str(exc))
        except Exception:
            pass
    except Exception as exc:
        sys.__stdout__.write(f"prefix dispatch crashed: {type(exc).__name__}: {exc}\n")
        try:
            await handler.client.send_message(chat_id, f"{type(exc).__name__}: {exc}")
        except Exception:
            pass
    return True
