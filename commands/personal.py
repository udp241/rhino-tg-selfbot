from __future__ import annotations

import html
import re
import time

from utils.branding import info, success
from utils.db import db
from utils.flood import call_with_flood_wait, pace
from utils.parse import fmt_remaining, parse_duration
from utils.paths import EXPORTS_DIR
from utils.tg import display_name, peer_id_of, resolve_entity, send_text

from .context import Ctx
from .registry import Command, register
from .resolve import resolve_user, user_label

_TAG_RE = re.compile(r"#([\w-]+)")
_TG_LINK = re.compile(
    r"(?:https?://)?t\.me/(?:c/(?P<cid>\d+)|(?P<user>[A-Za-z][\w\d_]{3,}))/(?:\d+/)?(?P<mid>\d+)"
)


def _row_id(token: str, usage: str) -> int:
    t = token.strip().lstrip("#")
    if not t.isdigit():
        raise ValueError(usage)
    return int(t)


async def _show_notes(ctx: Ctx, rows, empty: str) -> None:
    if not rows:
        await ctx.out(empty)
        return
    if ctx.source == "cli":
        lines = []
        for r in rows:
            tag_str = f" [{r['tags']}]" if r["tags"] else ""
            lines.append(f"#{r['id']}{tag_str}  {r['content']}")
        await ctx.out("\n".join(lines))
        return
    e = html.escape
    lines = [f"<b>notes</b> ({len(rows)})", ""]
    for r in rows:
        tag_str = f" [{e(r['tags'])}]" if r["tags"] else ""
        lines.append(f"<code>#{r['id']}</code>{tag_str}  {e(r['content'])}")
    await ctx.out("\n".join(lines), parse_mode="html")


async def cmd_note(ctx: Ctx, args: list[str]) -> None:
    if not args:
        raise ValueError("usage: note <add|list|search|del> ...")
    sub, *rest = args
    sub = sub.lower()
    if sub == "add":
        if not rest:
            raise ValueError("usage: note add <text>")
        text = " ".join(rest)
        tags = ",".join(sorted(set(_TAG_RE.findall(text))))
        conn = db()
        cur = conn.execute(
            "INSERT INTO notes(content, tags, created_at) VALUES (?, ?, ?)",
            (text, tags, int(time.time())),
        )
        conn.commit()
        msg = f"saved note #{cur.lastrowid}" + (f" [{tags}]" if tags else "")
        await ctx.out(msg)
        return
    if sub == "list":
        rows = db().execute("SELECT id, content, tags FROM notes ORDER BY id DESC").fetchall()
        if rest:
            tag = rest[0].lstrip("#").lower()
            rows = [r for r in rows if tag in (r["tags"] or "").lower().split(",")]
        await _show_notes(ctx, rows, "(no notes)")
        return
    if sub == "search":
        if not rest:
            raise ValueError("usage: note search <query>")
        q = " ".join(rest)
        rows = db().execute(
            "SELECT id, content, tags FROM notes WHERE content LIKE ? ORDER BY id DESC",
            (f"%{q}%",),
        ).fetchall()
        await _show_notes(ctx, rows, "(no matches)")
        return
    if sub in {"del", "delete", "rm"}:
        if not rest:
            raise ValueError("usage: note del <id>")
        nid = _row_id(rest[0], "usage: note del <id>")
        conn = db()
        cur = conn.execute("DELETE FROM notes WHERE id=?", (nid,))
        conn.commit()
        if not cur.rowcount:
            raise ValueError(f"no note #{nid}")
        await ctx.out(f"deleted note #{nid}")
        return
    raise ValueError(f"unknown note subcommand: {sub}")


async def cmd_bm(ctx: Ctx, args: list[str]) -> None:
    if not args:
        raise ValueError("usage: bm <add|list|del> ...")
    sub, *rest = args
    sub = sub.lower()
    if sub == "add":
        msg = None
        jump = ""
        if rest:
            m = _TG_LINK.search(rest[0])
            if not m:
                raise ValueError("pass a t.me message link, or reply to a message and run bm add")
            mid = int(m.group("mid"))
            if m.group("cid"):
                chat_ref = int(f"-100{m.group('cid')}")
            else:
                chat_ref = m.group("user")
            entity = await resolve_entity(ctx.client, chat_ref)
            got = await ctx.client.get_messages(entity, ids=mid)
            msg = got
            jump = rest[0]
        else:
            msg = await ctx.reply_message()
            if msg is None:
                raise ValueError("reply to a message or pass a t.me link")
            chat = await msg.get_chat()
            uname = getattr(chat, "username", None)
            if uname:
                jump = f"https://t.me/{uname}/{msg.id}"
            else:
                jump = f"chat:{peer_id_of(chat)}/{msg.id}"
        if msg is None:
            raise ValueError("could not fetch that message")
        chat = await msg.get_chat()
        sender = await msg.get_sender()
        conn = db()
        cur = conn.execute(
            "INSERT INTO bookmarks(jump_url, content, author, chat_name, chat_id, message_id, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                jump,
                msg.message or "",
                display_name(sender) if sender else str(msg.sender_id),
                display_name(chat) if chat else "",
                peer_id_of(chat) if chat else None,
                msg.id,
                int(time.time()),
            ),
        )
        conn.commit()
        await ctx.out(f"bookmark #{cur.lastrowid}")
        return
    if sub == "list":
        rows = db().execute(
            "SELECT id, jump_url, content, author, chat_name FROM bookmarks ORDER BY id DESC"
        ).fetchall()
        if not rows:
            await ctx.out("(no bookmarks)")
            return
        lines = []
        if ctx.source == "cli":
            for r in rows:
                preview = (r["content"] or "")[:80]
                lines.append(f"#{r['id']}  [{r['chat_name']}] {r['author']}: {preview}")
                lines.append(f"      {r['jump_url']}")
            await ctx.out("\n".join(lines))
            return
        e = html.escape
        lines = [f"<b>bookmarks</b> ({len(rows)})", ""]
        for r in rows:
            preview = (r["content"] or "")[:80]
            jump = r["jump_url"] or ""
            if jump.startswith(("https://t.me/", "http://t.me/", "t.me/")):
                href = jump if jump.startswith("http") else f"https://{jump}"
                jump = f'<a href="{e(href, quote=True)}">{e(jump)}</a>'
            else:
                jump = f"<code>{e(jump)}</code>"
            lines.append(
                f"<code>#{r['id']}</code> <b>[{e(r['chat_name'] or '')}]</b> {e(r['author'] or '')}: {e(preview)}"
            )
            lines.append(f"      {jump}")
        await ctx.out("\n".join(lines), parse_mode="html")
        return
    if sub in {"del", "delete", "rm"}:
        if not rest:
            raise ValueError("usage: bm del <id>")
        bid = _row_id(rest[0], "usage: bm del <id>")
        conn = db()
        cur = conn.execute("DELETE FROM bookmarks WHERE id=?", (bid,))
        conn.commit()
        if not cur.rowcount:
            raise ValueError(f"no bookmark #{bid}")
        await ctx.out(f"deleted bookmark #{bid}")
        return
    raise ValueError(f"unknown bm subcommand: {sub}")


async def cmd_remind(ctx: Ctx, args: list[str]) -> None:
    if not args:
        raise ValueError("usage: remind <duration> <text>  |  remind list  |  remind del <id>")
    sub = args[0].lower()
    if sub in {"list", "ls"}:
        await cmd_reminders(ctx, [])
        return
    if sub in {"del", "delete", "rm"}:
        if len(args) < 2:
            raise ValueError("usage: remind del <id>")
        rid = _row_id(args[1], "usage: remind del <id>")
        conn = db()
        cur = conn.execute("DELETE FROM reminders WHERE id=? AND fired=0", (rid,))
        conn.commit()
        if not cur.rowcount:
            raise ValueError(f"no pending reminder #{rid}")
        await ctx.out(f"deleted reminder #{rid}")
        return
    duration_s = parse_duration(args[0])
    if duration_s <= 0:
        raise ValueError("duration must be positive")
    text = " ".join(args[1:])
    if not text:
        raise ValueError("usage: remind <duration> <text>")
    due = int(time.time()) + duration_s
    conn = db()
    cur = conn.execute(
        "INSERT INTO reminders(text, due_at, chat_id, created_at, fired) VALUES (?, ?, ?, ?, 0)",
        (text, due, ctx.chat_id, int(time.time())),
    )
    conn.commit()
    await ctx.out(f"reminder #{cur.lastrowid} set for {fmt_remaining(duration_s)} from now")


async def cmd_reminders(ctx: Ctx, args: list[str]) -> None:
    rows = db().execute(
        "SELECT id, text, due_at FROM reminders WHERE fired=0 ORDER BY due_at ASC"
    ).fetchall()
    if not rows:
        await ctx.out("(no pending reminders)")
        return
    now = int(time.time())
    if ctx.source == "cli":
        lines = [f"#{r['id']}  in {fmt_remaining(max(0, r['due_at'] - now))}  {r['text']}" for r in rows]
        await ctx.out("\n".join(lines))
        return
    e = html.escape
    lines = [f"<b>reminders</b> ({len(rows)})", ""]
    for r in rows:
        left = fmt_remaining(max(0, r["due_at"] - now))
        lines.append(f"<code>#{r['id']}</code> in {left}  {e(r['text'])}")
    await ctx.out("\n".join(lines), parse_mode="html")


async def cmd_sched(ctx: Ctx, args: list[str]) -> None:
    if not args:
        raise ValueError("usage: sched <chat_id> <duration> <msg>  |  sched list  |  sched del <id>")
    sub = args[0].lower()
    if sub == "list":
        rows = db().execute(
            "SELECT id, chat_id, text, due_at FROM scheduled_messages WHERE fired=0 ORDER BY due_at ASC"
        ).fetchall()
        if not rows:
            await ctx.out("(no pending scheduled messages)")
            return
        now = int(time.time())
        if ctx.source == "cli":
            lines = [
                f"#{r['id']}  in {fmt_remaining(max(0, r['due_at'] - now))}  chat:{r['chat_id']}  {r['text'][:60]}"
                for r in rows
            ]
            await ctx.out("\n".join(lines))
            return
        e = html.escape
        lines = [f"<b>scheduled</b> ({len(rows)})", ""]
        for r in rows:
            left = fmt_remaining(max(0, r["due_at"] - now))
            lines.append(
                f"<code>#{r['id']}</code> in {left}  chat <code>{r['chat_id']}</code>  {e(r['text'][:60])}"
            )
        await ctx.out("\n".join(lines), parse_mode="html")
        return
    if sub in {"del", "delete", "rm", "cancel"}:
        if len(args) < 2:
            raise ValueError("usage: sched del <id>")
        sid = _row_id(args[1], "usage: sched del <id>")
        conn = db()
        cur = conn.execute("DELETE FROM scheduled_messages WHERE id=? AND fired=0", (sid,))
        conn.commit()
        await ctx.out(f"cancelled scheduled #{sid}" if cur.rowcount else f"no pending scheduled #{sid}")
        return
    chat_ref, rest = ctx.take_chat(args)
    if chat_ref is None or len(rest) < 2:
        raise ValueError("usage: sched <chat_id> <duration> <msg>")
    entity = await resolve_entity(ctx.client, chat_ref)
    duration_s = parse_duration(rest[0])
    if duration_s <= 0:
        raise ValueError("duration must be positive")
    text = " ".join(rest[1:])
    due = int(time.time()) + duration_s
    conn = db()
    cur = conn.execute(
        "INSERT INTO scheduled_messages(chat_id, text, due_at, created_at, fired) VALUES (?, ?, ?, ?, 0)",
        (peer_id_of(entity), text, due, int(time.time())),
    )
    conn.commit()
    await ctx.out(f"scheduled #{cur.lastrowid} for {fmt_remaining(duration_s)} from now -> {display_name(entity)}")


async def cmd_avatars(ctx: Ctx, args: list[str]) -> None:
    token = args[0] if args else None
    user = await resolve_user(ctx, token)
    out_dir = EXPORTS_DIR / "avatars" / str(user.id)
    out_dir.mkdir(parents=True, exist_ok=True)
    saved = 0
    async for photo in ctx.client.iter_profile_photos(user):
        dest = out_dir / f"{photo.id}.jpg"
        await call_with_flood_wait(ctx.client.download_media, photo, file=str(dest))
        saved += 1
        await pace(0.35)
    where = f"exports/avatars/{user.id}"
    if ctx.source == "cli":
        await ctx.out(f"saved {saved} profile photo(s) for {user_label(user)} -> {out_dir}")
        return
    e = html.escape
    await ctx.out(
        f"saved <b>{saved}</b> profile photo(s) for {e(user_label(user))} -> <code>{e(where)}</code>",
        parse_mode="html",
    )


async def cmd_saved(ctx: Ctx, args: list[str]) -> None:
    if not args:
        raise ValueError("usage: saved <msg...>")
    await send_text(ctx.client, "me", " ".join(args), parse_mode=None)
    success("saved to Saved Messages")
    if ctx.source == "prefix":
        await ctx.out("saved")


def _mark_fired(table: str, row_id: int) -> None:
    conn = db()
    conn.execute(f"UPDATE {table} SET fired=1 WHERE id=?", (row_id,))
    conn.commit()


def _is_transient(exc: BaseException) -> bool:
    import asyncio

    from telethon.errors import FloodWaitError, ServerError, TimedOutError

    if isinstance(exc, (FloodWaitError, ServerError, TimedOutError, ConnectionError, OSError, asyncio.TimeoutError)):
        return True
    return False


async def reminder_ticker(handler) -> None:
    import asyncio
    while True:
        await asyncio.sleep(15)
        try:
            now = int(time.time())
            rows = db().execute(
                "SELECT id, text FROM reminders WHERE fired=0 AND due_at<=?",
                (now,),
            ).fetchall()
            for r in rows:
                msg = f"⏰ REMINDER #{r['id']}: {r['text']}"
                print(f"\n{'=' * 60}\n{msg}\n{'=' * 60}\n> ", end="", flush=True)
                if handler.client is None:
                    continue
                try:
                    await send_text(handler.client, "me", msg, parse_mode=None)
                except Exception as exc:
                    print(f"reminder #{r['id']} send failed: {exc}")
                    if _is_transient(exc):
                        continue
                _mark_fired("reminders", r["id"])
        except Exception as exc:
            print(f"[reminder_ticker] {exc}")


async def sched_ticker(handler) -> None:
    import asyncio
    while True:
        await asyncio.sleep(15)
        try:
            now = int(time.time())
            rows = db().execute(
                "SELECT id, chat_id, text FROM scheduled_messages WHERE fired=0 AND due_at<=?",
                (now,),
            ).fetchall()
            for r in rows:
                if handler.client is None:
                    continue
                try:
                    target = await resolve_entity(handler.client, r["chat_id"])
                    await send_text(handler.client, target, r["text"], parse_mode=None)
                except Exception as exc:
                    print(f"sched #{r['id']} send failed: {exc}")
                    if _is_transient(exc):
                        continue
                    _mark_fired("scheduled_messages", r["id"])
                    continue
                _mark_fired("scheduled_messages", r["id"])
                info(f"posted scheduled #{r['id']} -> chat:{r['chat_id']}")
        except Exception as exc:
            print(f"[sched_ticker] {exc}")


def _reg():
    register(Command("note", cmd_note, "personal", "note add/list/search/del", "local notes"))
    register(Command("bm", cmd_bm, "personal", "bm add/list/del", "bookmark messages"))
    register(Command("remind", cmd_remind, "personal", "remind <duration> <text>", "reminder to Saved Messages"))
    register(Command("reminders", cmd_reminders, "personal", "reminders", "list pending reminders"))
    register(Command("sched", cmd_sched, "personal", "sched <chat_id> <duration> <msg>", "scheduled message", needs_chat=True))
    register(Command("avatars", cmd_avatars, "personal", "avatars [user]", "download profile photos to exports/", user_target=True))
    register(Command("saved", cmd_saved, "personal", "saved <msg>", "quick note to Saved Messages"))


_reg()
