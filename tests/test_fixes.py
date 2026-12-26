from __future__ import annotations

import asyncio
import time
from types import SimpleNamespace

import pytest
from telethon.errors import FloodWaitError, PeerFloodError
from telethon.tl.types import Channel, Chat, User

from commands.context import Ctx, split_text
from commands.handler import CommandHandler
from commands.registry import get_command, load_commands
from utils.db import db
from utils.parse import take_chat
from utils.tg import peer_id_of


class FakeClient:
    def __init__(self, entities=None):
        self.entities = entities or {}
        self.sent = []
        self.calls = []
        self.send_error = None

    async def get_entity(self, ref):
        if ref in self.entities:
            return self.entities[ref]
        raise ValueError(f"Could not find the input entity for {ref}")

    async def send_message(self, chat, text, **kwargs):
        if self.send_error is not None:
            raise self.send_error
        self.sent.append((chat, text))
        return SimpleNamespace(id=len(self.sent))

    async def kick_participant(self, entity, user):
        self.calls.append(("kick", entity, user))

    async def edit_permissions(self, entity, user=None, **kwargs):
        self.calls.append(("edit", entity, user, kwargs))

    async def unpin_message(self, entity, message):
        self.calls.append(("unpin", entity, message))


def make_user(uid, name="User", bot=False):
    return User(id=uid, first_name=name, bot=bot)


def make_group(gid=555):
    return Chat(
        id=gid, title="basic", photo=None, participants_count=3,
        date=None, version=1,
    )


def make_supergroup(gid=777):
    return Channel(id=gid, title="super", photo=None, date=None, megagroup=True)


def make_ctx(client, chat_id=None, source="prefix", me=None, user_target=False, reply=None):
    ctx = Ctx(
        client=client, config={"prefix": "$"}, chat_id=chat_id, source=source,
        me=me, user_target=user_target,
    )
    if reply is not None:
        async def _reply():
            return reply
        ctx.reply_message = _reply
    return ctx


def test_take_chat_keeps_user_refs_for_user_target():
    assert take_chat(["@someone"], -100111, user_target=True) == (-100111, ["@someone"])
    assert take_chat(["123456789"], -100111, user_target=True) == (-100111, ["123456789"])
    assert take_chat(["-100222", "@someone"], -100111, user_target=True) == (-100222, ["@someone"])
    assert take_chat(["@group", "@someone"], -100111, user_target=True) == ("@group", ["@someone"])
    assert take_chat(["@someone"], None, user_target=True) == ("@someone", [])
    assert take_chat(["@channel"], -100111) == ("@channel", [])


@pytest.mark.asyncio
async def test_prefix_kick_with_username_stays_in_chat(monkeypatch):
    load_commands()
    group = make_supergroup()
    target = make_user(42, "Target")
    me = make_user(1, "Me")
    client = FakeClient({-100777: group, "@someone": target, 123456789: target})
    handler = CommandHandler(client=client, config={"prefix": "$"}, me=me, start_tasks=False)

    await handler.process("kick", ["@someone"], chat_id=-100777, source="prefix")
    await handler.process("kick", ["123456789"], chat_id=-100777, source="prefix")
    assert [c[0] for c in client.calls] == ["kick", "kick"]
    assert all(c[1] is group for c in client.calls)
    assert all(c[2] is target for c in client.calls)


@pytest.mark.asyncio
async def test_cli_kick_with_username_uses_entered_chat():
    group = make_supergroup()
    target = make_user(42, "Target")
    client = FakeClient({-100777: group, "@someone": target})
    handler = CommandHandler(
        client=client, config={"prefix": "$"}, me=make_user(1), current_chat_id=-100777, start_tasks=False,
    )
    await handler.process("kick", ["@someone"], chat_id=-100777, source="cli")
    assert client.calls[0][1] is group
    assert client.calls[0][2] is target


@pytest.mark.asyncio
async def test_prefix_hug_and_av_with_user_ref(monkeypatch):
    load_commands()
    seen = {}

    async def fake_hug(ctx, args):
        seen["hug"] = ctx.take_chat(args)

    async def fake_av(ctx, args):
        seen["av"] = ctx.take_chat(args)

    monkeypatch.setattr(get_command("hug"), "func", fake_hug)
    monkeypatch.setattr(get_command("av"), "func", fake_av)
    handler = CommandHandler(client=FakeClient(), config={"prefix": "$"}, start_tasks=False)
    await handler.process("hug", ["@someone"], chat_id=-100777, source="prefix")
    await handler.process("av", ["123456789"], chat_id=5313748017, source="prefix")
    assert seen["hug"] == (-100777, ["@someone"])
    assert seen["av"] == (5313748017, ["123456789"])


@pytest.mark.asyncio
async def test_prefix_sched_and_backup_subcommands(tmp_db):
    load_commands()
    group = make_supergroup()
    client = FakeClient({-100777: group})
    handler = CommandHandler(client=client, config={"prefix": "$"}, me=make_user(1), start_tasks=False)

    await handler.process("sched", ["list"], chat_id=-100777, source="prefix")
    assert client.sent[-1][1] == "(no pending scheduled messages)"

    conn = db()
    conn.execute(
        "INSERT INTO scheduled_messages(chat_id, text, due_at, created_at, fired) VALUES (?, ?, ?, ?, 0)",
        (-100777, "later", int(time.time()) + 600, int(time.time())),
    )
    conn.commit()
    sid = conn.execute("SELECT id FROM scheduled_messages").fetchone()["id"]
    await handler.process("sched", ["del", str(sid)], chat_id=-100777, source="prefix")
    assert client.sent[-1][1] == f"cancelled scheduled #{sid}"

    await handler.process("backup", ["list"], chat_id=-100777, source="prefix")
    assert "backup" in client.sent[-1][1] or "no backups" in client.sent[-1][1]


@pytest.mark.asyncio
async def test_prefix_sched_without_chat_arg_uses_current_chat(tmp_db):
    group = make_supergroup()
    client = FakeClient({-100777: group})
    handler = CommandHandler(client=client, config={"prefix": "$"}, me=make_user(1), start_tasks=False)
    await handler.process("sched", ["5m", "hello"], chat_id=-100777, source="prefix")
    row = db().execute("SELECT chat_id, text FROM scheduled_messages").fetchone()
    assert row["chat_id"] == peer_id_of(group)
    assert row["text"] == "hello"


@pytest.mark.asyncio
async def test_prefix_help_overview_fits_and_long_output_is_chunked():
    client = FakeClient()
    handler = CommandHandler(client=client, config={"prefix": "$"}, start_tasks=False)
    await handler.process("help", [], chat_id=5, source="prefix")
    assert len(client.sent) == 1
    assert len(client.sent[0][1]) < 4096
    assert "$help &lt;category&gt;" in client.sent[0][1]
    assert "<code>enter</code>" not in client.sent[0][1]
    assert "\\n" not in client.sent[0][1]

    client.sent.clear()
    await handler.process("help", ["memes"], chat_id=5, source="prefix")
    assert "hug" in client.sent[0][1]

    ctx = make_ctx(client, chat_id=5)
    client.sent.clear()
    await ctx.out("\n".join(f"line {i} " + "x" * 80 for i in range(200)))
    assert len(client.sent) > 1
    assert all(len(text) <= 4000 for _, text in client.sent)


def test_split_text_hard_splits_long_lines():
    chunks = split_text("y" * 9000)
    assert [len(c) for c in chunks] == [4000, 4000, 1000]


@pytest.mark.asyncio
async def test_admin_does_not_fall_back_to_self():
    from commands.resolve import resolve_user

    group = make_supergroup()
    me = make_user(1, "Me")
    client = FakeClient({-100777: group})
    ctx = make_ctx(client, chat_id=-100777, me=me, user_target=True)
    with pytest.raises(ValueError, match="reply to a user or pass @user/id"):
        await resolve_user(ctx, None, fallback_self=False)
    assert await resolve_user(ctx, None) is me

    handler = CommandHandler(client=client, config={"prefix": "$"}, me=me, start_tasks=False)
    with pytest.raises(ValueError, match="reply to a user"):
        await handler.process("kick", [], chat_id=-100777, source="prefix")
    assert client.calls == []


@pytest.mark.asyncio
async def test_admin_uses_reply_target():
    group = make_supergroup()
    target = make_user(42, "Target")
    reply = SimpleNamespace(sender_id=42, get_sender=None)

    async def get_sender():
        return target
    reply.get_sender = get_sender
    client = FakeClient({-100777: group})
    ctx = make_ctx(client, chat_id=-100777, me=make_user(1), user_target=True, reply=reply)
    from commands.admin import cmd_kick
    await cmd_kick(ctx, [])
    assert client.calls == [("kick", group, target)]


@pytest.mark.asyncio
async def test_mute_rejects_out_of_range_durations():
    from commands.admin import cmd_mute

    group = make_supergroup()
    target = make_user(42)
    client = FakeClient({-100777: group, "@someone": target})
    ctx = make_ctx(client, chat_id=-100777, me=make_user(1), user_target=True)
    for bad in ("10s", "400d"):
        with pytest.raises(ValueError, match="30s and 366d"):
            await cmd_mute(ctx, ["@someone", bad])
    assert client.calls == []
    await cmd_mute(ctx, ["@someone", "5m"])
    assert client.calls[0][0] == "edit"


@pytest.mark.asyncio
async def test_unpin_requires_target_unless_all():
    from commands.admin import cmd_unpin

    group = make_supergroup()
    client = FakeClient({-100777: group})
    ctx = make_ctx(client, chat_id=-100777)
    with pytest.raises(ValueError, match="message id"):
        await cmd_unpin(ctx, [])
    assert client.calls == []
    await cmd_unpin(ctx, ["12"])
    await cmd_unpin(ctx, ["all"])
    assert client.calls == [("unpin", group, 12), ("unpin", group, None)]


@pytest.mark.asyncio
async def test_basic_group_ban_kicks_and_mute_refuses():
    from commands.admin import cmd_ban, cmd_massunban, cmd_mute, cmd_nuke

    group = make_group()
    target = make_user(42)
    client = FakeClient({-555: group, "@someone": target})
    ctx = make_ctx(client, chat_id=-555, me=make_user(1), user_target=True)
    await cmd_ban(ctx, ["@someone"])
    assert client.calls == [("kick", group, target)]
    for fn, args in ((cmd_mute, ["@someone"]), (cmd_nuke, ["--confirm"]), (cmd_massunban, ["--confirm"])):
        with pytest.raises(ValueError, match="basic groups"):
            await fn(ctx, args)


@pytest.mark.asyncio
async def test_massunban_lists_kicked_participants():
    import commands.admin as admin

    seen = []

    async def fake_call(fn, *args, **kwargs):
        req = args[0]
        seen.append(type(req.filter).__name__)
        return SimpleNamespace(participants=[], users=[])

    group = make_supergroup()
    client = FakeClient({-100777: group})
    ctx = make_ctx(client, chat_id=-100777, me=make_user(1))
    orig = admin.call_with_flood_wait
    admin.call_with_flood_wait = fake_call
    try:
        await admin.cmd_massunban(ctx, ["--confirm"])
    finally:
        admin.call_with_flood_wait = orig
    assert seen == ["ChannelParticipantsKicked"]


@pytest.mark.asyncio
async def test_dmall_stops_on_peer_flood(monkeypatch):
    import commands.bulk as bulk

    users = [make_user(i) for i in range(10, 15)]

    async def fake_contacts(client):
        return users

    monkeypatch.setattr(bulk, "_contacts", fake_contacts)

    async def no_pace(*a, **k):
        return None
    monkeypatch.setattr(bulk, "pace", no_pace)

    client = FakeClient()
    attempts = []

    async def send_message(chat, text, **kwargs):
        attempts.append(chat)
        raise PeerFloodError(request=None)

    client.send_message = send_message
    ctx = make_ctx(client, source="cli")
    await bulk.cmd_dmall(ctx, ["--confirm", "hi"])
    assert len(attempts) == 1


@pytest.mark.asyncio
async def test_resolve_entity_warms_dialog_cache_once():
    from utils import tg

    tg._dialogs_loaded.clear()

    class ColdClient:
        def __init__(self):
            self.warm = False
            self.dialog_calls = 0

        async def get_entity(self, ref):
            if self.warm:
                return ("entity", ref)
            raise ValueError("Could not find the input entity for PeerUser")

        async def get_dialogs(self):
            self.dialog_calls += 1
            self.warm = True

    client = ColdClient()
    assert await tg.resolve_entity(client, 123456789) == ("entity", 123456789)
    assert client.dialog_calls == 1

    client.warm = False
    with pytest.raises(ValueError):
        await tg.resolve_entity(client, 5)
    assert client.dialog_calls == 1


def _msg(mid, text, sender_id=9):
    return SimpleNamespace(id=mid, message=text, sender_id=sender_id, sender=None, chat_id=None)


def test_editsnipe_keeps_before_and_after():
    from commands import snipe

    snipe.reset_caches()
    snipe.cache_message(-100777, _msg(5, "before text"))
    snipe.record_edit(-100777, _msg(5, "after text"))
    entry = snipe.get_editsnipe(-100777)
    assert entry["before"] == "before text"
    assert entry["after"] == "after text"
    snipe.record_edit(-100777, _msg(5, "third"))
    assert snipe.get_editsnipe(-100777)["before"] == "after text"


def test_on_edited_does_not_cache_first():
    import inspect
    import main

    src = inspect.getsource(main.amain)
    edited = src.split("async def on_edited", 1)[1].split("@client.on", 1)[0]
    assert "cache_message" not in edited
    assert "record_edit" in edited


def test_snipe_cache_is_per_chat():
    from commands import snipe

    snipe.reset_caches()
    snipe.cache_message(-100111, _msg(7, "from chat a"))
    snipe.cache_message(-100222, _msg(7, "from chat b"))
    snipe.record_delete([7], -100111)
    assert snipe.get_snipe(-100111)["content"] == "from chat a"
    assert snipe.get_snipe(-100222) is None


def test_snipe_delete_without_chat_id_prefers_private_chat():
    from commands import snipe

    snipe.reset_caches()
    snipe.cache_message(-100111, _msg(8, "supergroup"))
    snipe.cache_message(5313748017, _msg(8, "private"))
    snipe.record_delete([8], None)
    assert snipe.get_snipe(5313748017)["content"] == "private"
    assert snipe.get_snipe(-100111) is None


def test_snipe_ignores_deleted_prefix_commands():
    from commands import snipe

    snipe.reset_caches()
    snipe.cache_message(5313748017, _msg(9, "$snipe"))
    snipe.ignore_delete(5313748017, 9)
    snipe.record_delete([9], None)
    snipe.record_delete([9], 5313748017)
    assert snipe.get_snipe(5313748017) is None


_REAL_SLEEP = asyncio.sleep


async def _run_ticker_once(coro_fn, handler, monkeypatch):
    calls = {"n": 0}
    real_sleep = _REAL_SLEEP

    async def fake_sleep(secs):
        calls["n"] += 1
        if calls["n"] > 1:
            raise asyncio.CancelledError
        await real_sleep(0)

    monkeypatch.setattr(asyncio, "sleep", fake_sleep)
    try:
        await coro_fn(handler)
    except asyncio.CancelledError:
        pass


@pytest.mark.asyncio
async def test_sched_ticker_retries_after_flood_wait(tmp_db, monkeypatch):
    import commands.personal as personal

    conn = db()
    conn.execute(
        "INSERT INTO scheduled_messages(chat_id, text, due_at, created_at, fired) VALUES (?, ?, ?, ?, 0)",
        (-100777, "hello", int(time.time()) - 5, int(time.time())),
    )
    conn.commit()
    group = make_supergroup()
    client = FakeClient({-100777: group})
    client.send_error = FloodWaitError(request=None, capture=3)
    handler = SimpleNamespace(client=client)

    await _run_ticker_once(personal.sched_ticker, handler, monkeypatch)
    assert db().execute("SELECT fired FROM scheduled_messages").fetchone()["fired"] == 0

    client.send_error = None
    await _run_ticker_once(personal.sched_ticker, handler, monkeypatch)
    assert db().execute("SELECT fired FROM scheduled_messages").fetchone()["fired"] == 1
    assert client.sent == [(group, "hello")]


@pytest.mark.asyncio
async def test_reminder_ticker_retries_after_connection_error(tmp_db, monkeypatch):
    import commands.personal as personal

    conn = db()
    conn.execute(
        "INSERT INTO reminders(text, due_at, chat_id, created_at, fired) VALUES (?, ?, ?, ?, 0)",
        ("stretch", int(time.time()) - 5, None, int(time.time())),
    )
    conn.commit()
    client = FakeClient()
    client.send_error = ConnectionError("offline")
    handler = SimpleNamespace(client=client)
    await _run_ticker_once(personal.reminder_ticker, handler, monkeypatch)
    assert db().execute("SELECT fired FROM reminders").fetchone()["fired"] == 0

    client.send_error = None
    await _run_ticker_once(personal.reminder_ticker, handler, monkeypatch)
    assert db().execute("SELECT fired FROM reminders").fetchone()["fired"] == 1
    assert client.sent == [("me", "⏰ REMINDER #1: stretch")]


@pytest.mark.asyncio
async def test_afk_skips_bots_and_telegram_service(tmp_db):
    from commands import afk

    afk._state.enabled = True
    afk._state.last_reply.clear()
    client = FakeClient()

    def event(sender_id, bot=False):
        async def get_sender():
            return make_user(sender_id, bot=bot)
        return SimpleNamespace(
            out=False, sender_id=sender_id, is_private=True, chat_id=sender_id,
            sender=make_user(sender_id, bot=bot), get_sender=get_sender,
            message=SimpleNamespace(message="hi", mentioned=False),
        )

    me = make_user(1)
    await afk.maybe_auto_reply(client, event(777000), me)
    await afk.maybe_auto_reply(client, event(50, bot=True), me)
    assert client.sent == []
    await afk.maybe_auto_reply(client, event(51), me)
    assert len(client.sent) == 1
    afk._state.enabled = False


@pytest.mark.asyncio
async def test_copycat_skips_prefix_and_echo_loops(tmp_db, monkeypatch):
    from commands import copycat

    copycat._save_targets({77})
    copycat._last_reply_at.clear()
    copycat._last_mirrored.clear()

    async def no_sleep(*a, **k):
        return None
    monkeypatch.setattr(copycat.asyncio, "sleep", no_sleep)

    client = FakeClient()
    me = make_user(1)

    def event(text):
        return SimpleNamespace(
            out=False, sender_id=77, chat_id=555,
            message=SimpleNamespace(message=text),
        )

    await copycat.maybe_mirror(client, event("$ping"), me, "$")
    assert client.sent == []

    await copycat.maybe_mirror(client, event("hello"), me, "$")
    assert client.sent == [(555, "hello")]

    copycat._last_reply_at.clear()
    await copycat.maybe_mirror(client, event("hello"), me, "$")
    assert client.sent == [(555, "hello")]
    copycat._save_targets(set())


@pytest.mark.asyncio
async def test_prefix_help_command_and_unknown():
    client = FakeClient()
    handler = CommandHandler(client=client, config={"prefix": "$"}, start_tasks=False)
    await handler.process("help", ["ui"], chat_id=5, source="prefix")
    assert client.sent[-1][1].startswith("<b>$whois</b> (<code>info</code>)")
    assert "<code>userinfo</code>" in client.sent[-1][1]

    await handler.process("help", ["nope"], chat_id=5, source="prefix")
    assert client.sent[-1][1].startswith("unknown category or command <code>nope</code>")

