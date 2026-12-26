from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional

from utils.branding import error, info
from utils.parse import take_chat
from utils.tg import resolve_entity, send_file, send_text

# telegram caps messages at 4096 chars, stay a bit under
MAX_TEXT = 4000


def split_text(text: str, limit: int = MAX_TEXT) -> list[str]:
    text = text or ""
    if len(text) <= limit:
        return [text]
    chunks: list[str] = []
    buf = ""
    for line in text.splitlines(keepends=True):
        while len(line) > limit:
            if buf:
                chunks.append(buf)
                buf = ""
            chunks.append(line[:limit])
            line = line[limit:]
        if len(buf) + len(line) > limit:
            chunks.append(buf)
            buf = ""
        buf += line
    if buf:
        chunks.append(buf)
    return [c.rstrip("\n") if c.strip() else c for c in chunks]


@dataclass
class Ctx:
    client: Any
    config: dict
    handler: Any = None
    chat_id: Optional[int] = None
    event: Any = None
    source: str = "cli"
    me: Any = None
    extras: dict = field(default_factory=dict)
    user_target: bool = False

    @property
    def me_id(self) -> Optional[int]:
        if self.me is not None:
            return getattr(self.me, "id", None)
        return None

    def take_chat(self, args: list[str]) -> tuple[Any, list[str]]:
        return take_chat(args, self.chat_id, user_target=self.user_target)

    async def resolve_chat(self, ref: Any = None):
        target = self.chat_id if ref is None else ref
        if target is None:
            raise ValueError("no chat selected — pass a chat id or `enter <chat_id>` first")
        if self.client is None:
            return target
        return await resolve_entity(self.client, target)

    async def reply_message(self):
        if self.event is None:
            return None
        msg = getattr(self.event, "message", None) or self.event
        reply = getattr(msg, "reply_to", None)
        if reply is None:
            getter = getattr(msg, "get_reply_message", None)
            if getter:
                try:
                    return await getter()
                except Exception:
                    return None
            return None
        getter = getattr(msg, "get_reply_message", None)
        if getter:
            try:
                return await getter()
            except Exception:
                return None
        return None

    async def out(self, text: str, *, parse_mode: Optional[str] = None, file=None) -> None:
        if self.source == "cli":
            info(text)
        target = self.chat_id
        if target is None or self.client is None:
            if self.source != "cli":
                info(text)
            return
        if self.source == "cli" and not self.extras.get("cli_post"):
            return
        kwargs = {}
        if parse_mode:
            kwargs["parse_mode"] = parse_mode
        if file is not None:
            await send_file(self.client, target, file, caption=text or None, **kwargs)
        else:
            for chunk in split_text(text):
                await send_text(self.client, target, chunk, **kwargs)

    async def send(self, chat, text: str = "", *, file=None, parse_mode: Optional[str] = None):
        if self.client is None:
            info(text)
            return None
        kwargs = {}
        if parse_mode:
            kwargs["parse_mode"] = parse_mode
        if file is not None:
            return await send_file(self.client, chat, file, caption=text or None, **kwargs)
        sent = None
        for chunk in split_text(text):
            sent = await send_text(self.client, chat, chunk, **kwargs)
        return sent

    async def fail(self, message: str) -> None:
        error(message)
        if self.source == "prefix" and self.chat_id is not None and self.client is not None:
            try:
                await send_text(self.client, self.chat_id, message)
            except Exception:
                pass
