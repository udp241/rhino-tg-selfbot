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


@pytest.mark.asyncio
async def test_chats_telegram_list_is_html_and_not_capped():
    from commands.basics import cmd_chats

    dialogs = [
        SimpleNamespace(id=555, name="Tom & <Jerry>", entity=make_group(555)),
        SimpleNamespace(id=-100777, name="super", entity=make_supergroup(777)),
    ] + [SimpleNamespace(id=1000 + i, name=f"user{i}", entity=make_user(1000 + i)) for i in range(48)]

    class DialogClient(FakeClient):
        async def iter_dialogs(self, limit=None):
            for d in dialogs[:limit]:
                yield d

    client = DialogClient()
    sent_kwargs = []
    original = client.send_message

    async def send_message(chat, text, **kwargs):
        sent_kwargs.append(kwargs)
        return await original(chat, text, **kwargs)
    client.send_message = send_message

    await cmd_chats(make_ctx(client, chat_id=555), ["60"])
    text = "".join(t for _, t in client.sent)
    assert sent_kwargs[0]["parse_mode"] == "html"
    assert text.startswith("<b>dialogs</b> (50)")
    assert "<code>555</code> group - <b>Tom &amp; &lt;Jerry&gt;</b>" in text
    assert "<code>-100777</code> supergroup - super" in text
    assert text.count("<code>") == 50
    assert "  [" not in text


@pytest.mark.asyncio
async def test_btc_uses_coingecko_price(monkeypatch):
    from commands import info

    urls = []

    async def fake_get_json(url, **kwargs):
        urls.append(url)
        return {"bitcoin": {"usd": 49229, "eur": 45991.5}}

    monkeypatch.setattr(info, "get_json", fake_get_json)
    client = FakeClient()
    await info.cmd_btc(make_ctx(client, chat_id=555), [])
    assert urls == ["https://api.coingecko.com/api/v3/simple/price?ids=bitcoin&vs_currencies=usd,eur"]
    assert client.sent == [(555, "Bitcoin  USD $49,229.00  •  EUR €45,991.50")]


class InfoClient(FakeClient):
    def __init__(self, entities=None, full=None, error=None):
        super().__init__(entities)
        self.full = full
        self.error = error
        self.requests = []
        self.sent_kwargs = []

    async def __call__(self, request):
        self.requests.append(type(request).__name__)
        if self.error is not None:
            raise self.error
        return self.full

    async def send_message(self, chat, text, **kwargs):
        self.sent_kwargs.append(kwargs)
        return await super().send_message(chat, text, **kwargs)


@pytest.mark.asyncio
async def test_chatinfo_channel_is_html_and_escaped():
    from commands import info

    channel = Channel(id=777, title="Tom & <Jerry>", photo=None, date=None, megagroup=True, username="tomjerry")
    full = SimpleNamespace(full_chat=SimpleNamespace(about="a <b> & c", participants_count=42))
    client = InfoClient({-100777: channel}, full=full)
    await info.cmd_chatinfo(make_ctx(client, chat_id=-100777), [])
    assert client.requests == ["GetFullChannelRequest"]
    assert client.sent_kwargs[0]["parse_mode"] == "html"
    assert client.sent == [(-100777, (
        "<b>chatinfo</b>\n\n"
        "<b>id:</b> <code>-1000000000777</code>\n"
        "<b>name:</b> Tom &amp; &lt;Jerry&gt;\n"
        "<b>type:</b> supergroup\n"
        "<b>username:</b> @tomjerry\n"
        "<b>about:</b> a &lt;b&gt; &amp; c\n"
        "<b>members:</b> 42"
    ))]


@pytest.mark.asyncio
async def test_chatinfo_basic_group_falls_back_to_participants_count():
    from telethon.tl.types import ChatParticipantsForbidden
    from commands import info

    group = make_group(555)
    full = SimpleNamespace(full_chat=SimpleNamespace(
        about=None, participants=ChatParticipantsForbidden(chat_id=555, self_participant=None),
    ))
    client = InfoClient({-555: group}, full=full)
    await info.cmd_chatinfo(make_ctx(client, chat_id=-555), [])
    text = client.sent[0][1]
    assert client.requests == ["GetFullChatRequest"]
    assert "<b>type:</b> group" in text
    assert "<b>about:</b> (none)" in text
    assert "<b>members:</b> 3" in text


@pytest.mark.asyncio
async def test_chatinfo_private_chat_shows_about():
    from commands import info

    user = make_user(123, "Ann <3")
    full = SimpleNamespace(full_user=SimpleNamespace(about="hi & bye"))
    client = InfoClient({123: user}, full=full)
    await info.cmd_chatinfo(make_ctx(client, chat_id=123), [])
    assert client.requests == ["GetFullUserRequest"]
    text = client.sent[0][1]
    assert "<b>id:</b> <code>123</code>" in text
    assert "<b>name:</b> Ann &lt;3" in text
    assert "<b>type:</b> user" in text
    assert "<b>about:</b> hi &amp; bye" in text
    assert "not a group" not in text


@pytest.mark.asyncio
async def test_chatinfo_full_info_error_and_cli_stay_plain(capsys):
    from commands import info

    channel = Channel(id=777, title="super", photo=None, date=None, broadcast=True)
    client = InfoClient({-100777: channel}, error=RuntimeError("CHANNEL_PRIVATE"))
    await info.cmd_chatinfo(make_ctx(client, chat_id=-100777), [])
    text = client.sent[0][1]
    assert "<b>detail:</b> (full info unavailable)" in text
    assert "CHANNEL_PRIVATE" not in text

    client = InfoClient({-100777: channel}, full=SimpleNamespace(full_chat=SimpleNamespace(about="x", participants_count=None)))
    await info.cmd_chatinfo(make_ctx(client, chat_id=-100777, source="cli"), [])
    out = capsys.readouterr().out
    assert client.sent == []
    assert "chatinfo" in out
    assert "  type: channel" in out
    assert "<b>" not in out


@pytest.mark.asyncio
async def test_eth_uses_coingecko_price(monkeypatch):
    from commands import info

    urls = []

    async def fake_get_json(url, **kwargs):
        urls.append(url)
        return {"ethereum": {"usd": 3312.4, "eur": 3095.1}}

    monkeypatch.setattr(info, "get_json", fake_get_json)
    client = FakeClient()
    await info.cmd_eth(make_ctx(client, chat_id=555), [])
    assert urls == ["https://api.coingecko.com/api/v3/simple/price?ids=ethereum&vs_currencies=usd,eur"]
    assert client.sent == [(555, "Ethereum  USD $3,312.40  •  EUR €3,095.10")]


GOOGLE_DNS = {
    "ip": "8.8.8.8", "success": True, "country": "United States", "region": "California",
    "city": "San Jose", "latitude": 37.3393939, "longitude": -121.8949553,
    "connection": {"asn": 15169, "org": "Google LLC", "isp": "Google LLC"},
    "timezone": {"id": "America/Los_Angeles"},
}


@pytest.mark.asyncio
async def test_geoip_telegram_is_html_and_escaped(monkeypatch):
    from commands import info

    urls = []

    async def fake_get_json(url, **kwargs):
        urls.append(url)
        return dict(GOOGLE_DNS, connection={"asn": 15169, "org": "Google & <Co>", "isp": "Google LLC"})

    monkeypatch.setattr(info, "get_json", fake_get_json)
    client = InfoClient()
    await info.cmd_geoip(make_ctx(client, chat_id=555), ["8.8.8.8"])
    assert urls == ["https://ipwho.is/8.8.8.8"]
    assert client.sent_kwargs[0]["parse_mode"] == "html"
    assert client.sent == [(555, (
        "<b>geoip</b>\n\n"
        "<b>ip:</b> <code>8.8.8.8</code>\n"
        "<b>country:</b> United States\n"
        "<b>region:</b> California\n"
        "<b>city:</b> San Jose\n"
        "<b>isp:</b> Google LLC\n"
        "<b>org:</b> Google &amp; &lt;Co&gt;\n"
        "<b>asn:</b> AS15169\n"
        "<b>timezone:</b> America/Los_Angeles\n"
        "<b>coords:</b> 37.3393939, -121.8949553"
    ))]


@pytest.mark.asyncio
async def test_geoip_cli_stays_plain_and_resolves_hostnames(monkeypatch, capsys):
    from commands import info

    urls = []

    async def fake_get_json(url, **kwargs):
        urls.append(url)
        return GOOGLE_DNS

    monkeypatch.setattr(info, "get_json", fake_get_json)
    monkeypatch.setattr(info.socket, "gethostbyname", lambda host: "8.8.8.8")
    client = InfoClient()
    await info.cmd_geoip(make_ctx(client, chat_id=555, source="cli"), ["dns.google"])
    out = capsys.readouterr().out
    assert urls == ["https://ipwho.is/8.8.8.8"]
    assert "parse_mode" not in client.sent_kwargs[0]
    assert "geoip" in out
    assert "  ip: 8.8.8.8" in out
    assert "  asn: AS15169" in out
    assert "<b>" not in out


@pytest.mark.asyncio
async def test_geoip_reports_failed_lookups(monkeypatch):
    from commands import info

    async def fake_get_json(url, **kwargs):
        return {"ip": "999.999.999.999", "success": False, "message": "Invalid IP address"}

    def fail_resolve(host):
        raise OSError("getaddrinfo failed")

    monkeypatch.setattr(info, "get_json", fake_get_json)
    client = InfoClient()
    with pytest.raises(ValueError, match="Invalid IP address"):
        await info.cmd_geoip(make_ctx(client, chat_id=555), ["999.999.999.999"])
    monkeypatch.setattr(info.socket, "gethostbyname", fail_resolve)
    with pytest.raises(ValueError, match="could not resolve nope.invalid"):
        await info.cmd_geoip(make_ctx(client, chat_id=555), ["nope.invalid"])
    with pytest.raises(ValueError, match="usage: geoip"):
        await info.cmd_geoip(make_ctx(client, chat_id=555), [])
    assert client.sent == []


@pytest.mark.asyncio
async def test_mac_telegram_is_html_and_escaped(monkeypatch):
    from commands import info

    urls = []

    async def fake_get_text(url, **kwargs):
        urls.append(url)
        return "Ayecom Technology Co., Ltd. & <Sons>\n"

    monkeypatch.setattr(info, "get_text", fake_get_text)
    client = InfoClient()
    await info.cmd_mac(make_ctx(client, chat_id=555), ["00-1A-2B-3C-4D-5E"])
    assert urls == ["https://api.macvendors.com/00-1A-2B-3C-4D-5E"]
    assert client.sent_kwargs[0]["parse_mode"] == "html"
    assert client.sent == [(555, (
        "<b>mac</b>\n\n"
        "<b>addr:</b> <code>00-1A-2B-3C-4D-5E</code>\n"
        "<b>vendor:</b> Ayecom Technology Co., Ltd. &amp; &lt;Sons&gt;"
    ))]


@pytest.mark.asyncio
async def test_mac_cli_stays_plain_and_accepts_common_formats(monkeypatch, capsys):
    from commands import info

    urls = []

    async def fake_get_text(url, **kwargs):
        urls.append(url)
        return "Cumulus Networks, inc"

    monkeypatch.setattr(info, "get_text", fake_get_text)
    client = InfoClient()
    for addr in ["44:38:39:ff:ef:57", "44-38-39-FF-EF-57", "4438.39FF.EF57", "443839", "443839ffef57", "443839FFEFFF"]:
        await info.cmd_mac(make_ctx(client, chat_id=555, source="cli"), [addr])
    out = capsys.readouterr().out
    assert urls[-1] == "https://api.macvendors.com/443839FFEFFF"
    assert len(urls) == 6
    assert "parse_mode" not in client.sent_kwargs[0]
    assert "mac\n  addr: 44:38:39:ff:ef:57\n  vendor: Cumulus Networks, inc" in out
    assert "<b>" not in out


@pytest.mark.asyncio
async def test_mac_reports_unknown_rate_limited_and_invalid(monkeypatch):
    from commands import info

    status = {"code": 404}

    async def fake_get_text(url, **kwargs):
        raise RuntimeError(f"GET {url} returned {status['code']}")

    monkeypatch.setattr(info, "get_text", fake_get_text)
    client = InfoClient()
    ctx = make_ctx(client, chat_id=555)
    with pytest.raises(ValueError, match="^no vendor found for 02:00:00:00:00:01$"):
        await info.cmd_mac(ctx, ["02:00:00:00:00:01"])
    status["code"] = 429
    with pytest.raises(ValueError, match="^mac lookup rate limited, try again in a second$"):
        await info.cmd_mac(ctx, ["44:38:39:ff:ef:57"])
    status["code"] = 500
    with pytest.raises(RuntimeError, match="returned 500"):
        await info.cmd_mac(ctx, ["44:38:39:ff:ef:57"])
    with pytest.raises(ValueError, match="invalid mac address: hello"):
        await info.cmd_mac(ctx, ["hello"])
    with pytest.raises(ValueError, match="invalid mac address: 44:38:39:ff:zz:57"):
        await info.cmd_mac(ctx, ["44:38:39:ff:zz:57"])
    with pytest.raises(ValueError, match="usage: mac"):
        await info.cmd_mac(ctx, [])
    assert client.sent == []


@pytest.mark.asyncio
async def test_whois_telegram_is_html_and_escaped():
    from datetime import datetime, timezone
    from telethon.tl.types import UserProfilePhoto, UserStatusOffline
    from commands import info

    user = User(
        id=123, first_name="Ann <3", last_name="& Co", premium=True, verified=True,
        photo=UserProfilePhoto(photo_id=1, dc_id=4),
        status=UserStatusOffline(was_online=datetime(2026, 12, 25, 18, 30, tzinfo=timezone.utc)),
    )
    full = SimpleNamespace(full_user=SimpleNamespace(about="hi <b> & bye", common_chats_count=2), users=[user])
    client = InfoClient({"@ann": user}, full=full)
    await info.cmd_whois(make_ctx(client, chat_id=555, user_target=True), ["@ann"])
    assert client.requests == ["GetFullUserRequest"]
    assert client.sent_kwargs[0]["parse_mode"] == "html"
    assert client.sent == [(555, (
        "<b>whois</b>\n\n"
        "<b>id:</b> <code>123</code>\n"
        "<b>name:</b> Ann &lt;3 &amp; Co\n"
        "<b>username:</b> (none)\n"
        "<b>bot:</b> False\n"
        "<b>premium:</b> True\n"
        "<b>scam:</b> False\n"
        "<b>fake:</b> False\n"
        "<b>verified:</b> True\n"
        "<b>status:</b> offline, last seen 2026-12-25 18:30\n"
        "<b>dc:</b> 4\n"
        "<b>common chats:</b> 2\n"
        "<b>bio:</b> hi &lt;b&gt; &amp; bye"
    ))]


@pytest.mark.asyncio
async def test_whois_uses_collectible_username_and_profile_delegates():
    from telethon.tl.types import Username
    from commands import info

    cached = User(id=123, first_name="Ann")
    fresh = User(id=123, first_name="Ann", usernames=[
        Username(username="old", active=False),
        Username(username="ann_nft", active=True),
    ])
    full = SimpleNamespace(full_user=SimpleNamespace(about=None, common_chats_count=0), users=[fresh])
    client = InfoClient({"@ann_nft": cached}, full=full)
    await info.cmd_profile(make_ctx(client, chat_id=555, user_target=True), ["@ann_nft"])
    text = client.sent[0][1]
    assert "<b>username:</b> @ann_nft" in text
    assert "<b>bio:</b> (none)" in text
    assert "<b>common chats:</b> 0" in text


@pytest.mark.asyncio
async def test_whois_full_user_error_falls_back_and_rejects_non_users():
    from commands import info

    user = make_user(123, "Ann")
    client = InfoClient({123: user}, error=RuntimeError("USER_ID_INVALID"))
    await info.cmd_whois(make_ctx(client, chat_id=123, user_target=True), [])
    text = client.sent[0][1]
    assert "<b>id:</b> <code>123</code>" in text
    assert "<b>detail:</b> (full info unavailable)" in text
    assert "USER_ID_INVALID" not in text
    assert "bio" not in text

    client = InfoClient({"@super": make_supergroup(777)})
    with pytest.raises(ValueError, match="^that is not a user$"):
        await info.cmd_whois(make_ctx(client, chat_id=555, user_target=True), ["@super"])
    assert client.sent == []
    assert client.requests == []


@pytest.mark.asyncio
async def test_whois_cli_stays_plain(capsys):
    from telethon.tl.types import UserStatusRecently
    from commands import info

    user = User(id=123, first_name="Ann", username="ann", status=UserStatusRecently())
    full = SimpleNamespace(full_user=SimpleNamespace(about="hello", common_chats_count=1), users=[user])
    client = InfoClient({"@ann": user}, full=full)
    await info.cmd_whois(make_ctx(client, chat_id=555, source="cli", user_target=True), ["@ann"])
    out = capsys.readouterr().out
    assert client.sent == []
    assert "whois\n  id: 123\n  name: Ann\n  username: @ann\n" in out
    assert "  status: last seen recently\n" in out
    assert "  bio: hello" in out
    assert "<b>" not in out
    assert "<code>" not in out


TORONTO_GEO = {
    "results": [{
        "name": "Toronto", "latitude": 43.65333, "longitude": -79.38389,
        "country": "Canada", "admin1": "Ontario",
    }],
}

TORONTO_WEATHER = {
    "current_units": {"temperature_2m": "\u00b0C", "wind_speed_10m": "km/h"},
    "current": {
        "temperature_2m": 2.2, "apparent_temperature": -4.0,
        "relative_humidity_2m": 69, "wind_speed_10m": 25.3, "weather_code": 2,
    },
}


def fake_weather_api(urls, geo=TORONTO_GEO):
    async def fake_get_json(url, **kwargs):
        urls.append(url)
        if "geocoding-api" in url:
            return geo
        return TORONTO_WEATHER
    return fake_get_json


@pytest.mark.asyncio
async def test_weather_telegram_is_html_and_escaped(monkeypatch):
    from commands import info

    urls = []
    geo = {"results": [dict(TORONTO_GEO["results"][0], name="Tom & <Jerry>")]}
    monkeypatch.setattr(info, "get_json", fake_weather_api(urls, geo))
    client = InfoClient()
    await info.cmd_weather(make_ctx(client, chat_id=555), ["New", "York"])
    assert urls == [
        "https://geocoding-api.open-meteo.com/v1/search?name=New%20York&count=1&language=en&format=json",
        "https://api.open-meteo.com/v1/forecast?latitude=43.65333&longitude=-79.38389"
        "&current=temperature_2m,apparent_temperature,relative_humidity_2m,wind_speed_10m,weather_code"
        "&timezone=auto",
    ]
    assert client.sent_kwargs[0]["parse_mode"] == "html"
    assert client.sent == [(555, (
        "<b>weather</b> <code>Tom &amp; &lt;Jerry&gt;, Ontario, Canada</code>\n"
        "\n"
        "<b>sky:</b> partly cloudy\n"
        "<b>temp:</b> 2.2\u00b0C\n"
        "<b>feels like:</b> -4.0\u00b0C\n"
        "<b>humidity:</b> 69%\n"
        "<b>wind:</b> 25.3 km/h"
    ))]


@pytest.mark.asyncio
async def test_weather_cli_stays_plain(monkeypatch, capsys):
    from commands import info

    monkeypatch.setattr(info, "get_json", fake_weather_api([]))
    client = InfoClient()
    await info.cmd_weather(make_ctx(client, chat_id=555, source="cli"), ["Toronto"])
    out = capsys.readouterr().out
    assert "weather: Toronto, Ontario, Canada" in out
    assert "sky: partly cloudy" in out
    assert "feels like: -4.0\u00b0C" in out
    assert "<b>" not in out
    assert "parse_mode" not in client.sent_kwargs[0]


@pytest.mark.asyncio
async def test_weather_unknown_city_and_missing_args(monkeypatch):
    from commands import info

    urls = []
    monkeypatch.setattr(info, "get_json", fake_weather_api(urls, {"generationtime_ms": 0.1}))
    ctx = make_ctx(InfoClient(), chat_id=555)
    with pytest.raises(ValueError, match="no city found for zzzzqqqxx"):
        await info.cmd_weather(ctx, ["zzzzqqqxx"])
    assert len(urls) == 1
    with pytest.raises(ValueError, match="usage: weather"):
        await info.cmd_weather(ctx, [])


@pytest.mark.asyncio
async def test_shorten_tinyurl_and_clean_errors(monkeypatch):
    from commands import info

    async def ok(url):
        return "https://tinyurl.com/abc123\n"

    monkeypatch.setattr(info, "get_text", ok)
    client = InfoClient()
    await info.cmd_shorten(make_ctx(client, chat_id=555), ["https://example.com"])
    assert client.sent == [(555, "https://tinyurl.com/abc123")]

    async def bad(url):
        raise RuntimeError(f"GET {url} returned 400")

    monkeypatch.setattr(info, "get_text", bad)
    with pytest.raises(ValueError, match="could not shorten not"):
        await info.cmd_shorten(make_ctx(InfoClient(), chat_id=555), ["not"])

    async def junk(url):
        return "Error"

    monkeypatch.setattr(info, "get_text", junk)
    with pytest.raises(ValueError, match="could not shorten"):
        await info.cmd_shorten(make_ctx(InfoClient(), chat_id=555), ["https://example.com"])


@pytest.mark.asyncio
async def test_translate_result_and_bad_language(monkeypatch):
    from commands import info

    urls = []

    async def ok(url, **kwargs):
        urls.append(url)
        return {"responseData": {"translatedText": "Salut &amp; bonjour"}, "responseStatus": 200}

    monkeypatch.setattr(info, "get_json", ok)
    client = InfoClient()
    await info.cmd_translate(make_ctx(client, chat_id=555), ["fr", "hello", "world"])
    assert urls == ["https://api.mymemory.translated.net/get?q=hello%20world&langpair=en|fr"]
    assert client.sent == [(555, "[en -> fr] Salut & bonjour")]

    async def bad(url, **kwargs):
        return {
            "responseData": {"translatedText": "'ZZ' IS AN INVALID TARGET LANGUAGE"},
            "responseDetails": "'ZZ' IS AN INVALID TARGET LANGUAGE",
            "responseStatus": "403",
        }

    monkeypatch.setattr(info, "get_json", bad)
    with pytest.raises(ValueError, match="could not translate from en to zz"):
        await info.cmd_translate(make_ctx(InfoClient(), chat_id=555), ["zz", "hello"])


@pytest.mark.asyncio
async def test_editsnipe_telegram_is_html_and_escaped():
    from commands import snipe

    snipe.reset_caches()
    snipe.cache_message(555, _msg(8, "a <b> & **c**"))
    snipe.record_edit(555, _msg(8, "see [x](https://e.com)"))
    client = InfoClient({555: SimpleNamespace(id=555)})
    await snipe.cmd_editsnipe(make_ctx(client, chat_id=555), [])
    assert client.sent_kwargs[0]["parse_mode"] == "html"
    chat, text = client.sent[0]
    assert chat == 555
    assert text.startswith("<b>editsnipe</b> 9 (")
    assert "<b>before:</b> a &lt;b&gt; &amp; **c**" in text
    assert "<b>after:</b> see [x](https://e.com)" in text


@pytest.mark.asyncio
async def test_editsnipe_cli_stays_plain(capsys):
    from commands import snipe

    snipe.reset_caches()
    snipe.cache_message(555, _msg(8, "before text"))
    snipe.record_edit(555, _msg(8, "after text"))
    client = InfoClient({555: SimpleNamespace(id=555)})
    await snipe.cmd_editsnipe(make_ctx(client, chat_id=555, source="cli"), [])
    out = capsys.readouterr().out
    assert "before: before text" in out
    assert "after:  after text" in out
    assert "<b>" not in out
    assert client.sent == []


@pytest.mark.asyncio
async def test_snipe_telegram_is_html_and_escaped():
    from commands import snipe

    snipe.reset_caches()
    snipe.cache_message(555, _msg(7, "deleted <b> & [x](https://e.com)"))
    snipe.record_delete([7], 555)
    client = InfoClient({555: SimpleNamespace(id=555)})
    await snipe.cmd_snipe(make_ctx(client, chat_id=555), [])
    assert client.sent_kwargs[0]["parse_mode"] == "html"
    chat, text = client.sent[0]
    assert chat == 555
    assert text.startswith("<b>snipe</b> 9 (")
    assert text.endswith("\ndeleted &lt;b&gt; &amp; [x](https://e.com)")


@pytest.mark.asyncio
async def test_snipe_cli_stays_plain(capsys):
    from commands import snipe

    snipe.reset_caches()
    snipe.cache_message(555, _msg(7, "deleted text"))
    snipe.record_delete([7], 555)
    client = InfoClient({555: SimpleNamespace(id=555)})
    await snipe.cmd_snipe(make_ctx(client, chat_id=555, source="cli"), [])
    out = capsys.readouterr().out
    assert "sniped:" in out
    assert "deleted text" in out
    assert "<b>" not in out
    assert client.sent == []


@pytest.mark.asyncio
async def test_note_tag_filter_delete_and_bad_id(tmp_db):
    from commands import personal

    client = InfoClient()
    ctx = make_ctx(client, chat_id=555)
    await personal.cmd_note(ctx, ["add", "alpha", "#work"])
    await personal.cmd_note(ctx, ["add", "beta", "#homework"])
    client.sent.clear()
    await personal.cmd_note(ctx, ["list", "work"])
    text = client.sent[-1][1]
    assert "alpha" in text
    assert "beta" not in text

    with pytest.raises(ValueError, match="^usage: note del <id>$"):
        await personal.cmd_note(ctx, ["del", "abc"])
    with pytest.raises(ValueError, match="^no note #999$"):
        await personal.cmd_note(ctx, ["del", "999"])
    await personal.cmd_note(ctx, ["del", "#1"])
    assert client.sent[-1][1] == "deleted note #1"
    assert db().execute("SELECT COUNT(*) FROM notes").fetchone()[0] == 1


@pytest.mark.asyncio
async def test_note_list_telegram_is_html_and_escaped(tmp_db):
    from commands import personal

    client = InfoClient()
    ctx = make_ctx(client, chat_id=555)
    await personal.cmd_note(ctx, ["add", "buy", "__milk__", "<b>", "&", "#shop"])
    client.sent.clear()
    await personal.cmd_note(ctx, ["LIST"])
    assert client.sent_kwargs[-1]["parse_mode"] == "html"
    assert client.sent[-1][1] == (
        "<b>notes</b> (1)\n\n"
        "<code>#1</code> [shop]  buy __milk__ &lt;b&gt; &amp; #shop"
    )
    client.sent.clear()
    await personal.cmd_note(ctx, ["search", "milk"])
    assert "<code>#1</code> [shop]  buy __milk__" in client.sent[-1][1]
    client.sent.clear()
    await personal.cmd_note(ctx, ["search", "zzz"])
    assert client.sent[-1][1] == "(no matches)"


@pytest.mark.asyncio
async def test_note_list_cli_stays_plain(tmp_db, capsys):
    from commands import personal

    client = InfoClient()
    ctx = make_ctx(client, chat_id=555, source="cli")
    await personal.cmd_note(ctx, ["add", "plain <note>"])
    await personal.cmd_note(ctx, ["list"])
    out = capsys.readouterr().out
    assert "#1  plain <note>" in out
    assert "<b>" not in out
    assert client.sent == []


class BookmarkClient(InfoClient):
    def __init__(self, entities=None, message=None):
        super().__init__(entities)
        self.message = message
        self.fetched = []

    async def get_messages(self, entity, ids=None):
        self.fetched.append((entity, ids))
        return self.message


def _bm_message(mid, text):
    async def get_chat():
        return SimpleNamespace(id=777, title="grp <x>", username=None)

    async def get_sender():
        return SimpleNamespace(id=9, first_name="Bob_X")

    return SimpleNamespace(id=mid, message=text, sender_id=9, get_chat=get_chat, get_sender=get_sender)


@pytest.mark.asyncio
async def test_bm_topic_links_use_message_id(tmp_db):
    from commands import personal

    group = make_supergroup(1234567890)
    client = BookmarkClient({-1001234567890: group, "somechannel": group}, _bm_message(55, "hi"))
    ctx = make_ctx(client, chat_id=555)
    await personal.cmd_bm(ctx, ["add", "https://t.me/c/1234567890/7/55"])
    await personal.cmd_bm(ctx, ["add", "https://t.me/somechannel/7/55"])
    await personal.cmd_bm(ctx, ["add", "https://t.me/somechannel/55"])
    assert [ids for _, ids in client.fetched] == [55, 55, 55]
    assert client.sent[-1][1] == "bookmark #3"

    client.message = None
    with pytest.raises(ValueError, match="^could not fetch that message$"):
        await personal.cmd_bm(ctx, ["add", "https://t.me/somechannel/56"])


@pytest.mark.asyncio
async def test_bm_list_telegram_is_html_and_delete_checks_id(tmp_db):
    from commands import personal

    conn = db()
    conn.execute(
        "INSERT INTO bookmarks(jump_url, content, author, chat_name, chat_id, message_id, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        ("https://t.me/somechannel/2", "see __this__ <b> &", "A_b", "chat <1>", 1, 2, 0),
    )
    conn.commit()
    client = InfoClient()
    ctx = make_ctx(client, chat_id=555)
    await personal.cmd_bm(ctx, ["list"])
    assert client.sent_kwargs[-1]["parse_mode"] == "html"
    assert client.sent[-1][1] == (
        "<b>bookmarks</b> (1)\n\n"
        "<code>#1</code> <b>[chat &lt;1&gt;]</b> A_b: see __this__ &lt;b&gt; &amp;\n"
        '      <a href="https://t.me/somechannel/2">https://t.me/somechannel/2</a>'
    )

    with pytest.raises(ValueError, match="^usage: bm del <id>$"):
        await personal.cmd_bm(ctx, ["del", "abc"])
    with pytest.raises(ValueError, match="^no bookmark #42$"):
        await personal.cmd_bm(ctx, ["del", "42"])
    await personal.cmd_bm(ctx, ["del", "1"])
    assert client.sent[-1][1] == "deleted bookmark #1"


@pytest.mark.asyncio
async def test_bm_list_cli_stays_plain(tmp_db, capsys):
    from commands import personal

    conn = db()
    conn.execute(
        "INSERT INTO bookmarks(jump_url, content, author, chat_name, chat_id, message_id, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        ("chat:-777/55", "hello bm", "Bob", "grp", -777, 55, 0),
    )
    conn.commit()
    client = InfoClient()
    await personal.cmd_bm(make_ctx(client, chat_id=555, source="cli"), ["list"])
    out = capsys.readouterr().out
    assert "#1  [grp] Bob: hello bm" in out
    assert "chat:-777/55" in out
    assert "<b>" not in out
    assert client.sent == []


@pytest.mark.asyncio
async def test_remind_delete_checks_id_and_rejects_zero_duration(tmp_db):
    from commands import personal

    client = InfoClient()
    ctx = make_ctx(client, chat_id=555)
    await personal.cmd_remind(ctx, ["10m", "call", "mom"])
    rid = db().execute("SELECT id FROM reminders").fetchone()["id"]

    with pytest.raises(ValueError, match="^usage: remind del <id>$"):
        await personal.cmd_remind(ctx, ["del", "abc"])
    with pytest.raises(ValueError, match="^no pending reminder #999$"):
        await personal.cmd_remind(ctx, ["del", "999"])
    with pytest.raises(ValueError, match="^duration must be positive$"):
        await personal.cmd_remind(ctx, ["0", "now"])
    assert db().execute("SELECT COUNT(*) FROM reminders").fetchone()[0] == 1

    await personal.cmd_remind(ctx, ["DEL", str(rid)])
    assert client.sent[-1][1] == f"deleted reminder #{rid}"
    with pytest.raises(ValueError, match=f"^no pending reminder #{rid}$"):
        await personal.cmd_remind(ctx, ["del", str(rid)])


@pytest.mark.asyncio
async def test_reminders_telegram_is_html_and_escaped(tmp_db):
    from commands import personal

    conn = db()
    conn.execute(
        "INSERT INTO reminders(text, due_at, chat_id, created_at, fired) VALUES (?, ?, ?, ?, 0)",
        ("call __mom__ <b> & dad", int(time.time()) + 3600, None, int(time.time())),
    )
    conn.commit()
    client = InfoClient()
    await personal.cmd_remind(make_ctx(client, chat_id=555), ["list"])
    assert client.sent_kwargs[-1]["parse_mode"] == "html"
    text = client.sent[-1][1]
    assert text.startswith("<b>reminders</b> (1)\n\n<code>#1</code> in ")
    assert text.endswith("  call __mom__ &lt;b&gt; &amp; dad")


@pytest.mark.asyncio
async def test_reminders_cli_stays_plain(tmp_db, capsys):
    from commands import personal

    conn = db()
    conn.execute(
        "INSERT INTO reminders(text, due_at, chat_id, created_at, fired) VALUES (?, ?, ?, ?, 0)",
        ("stretch <now>", int(time.time()) + 600, None, int(time.time())),
    )
    conn.commit()
    client = InfoClient()
    await personal.cmd_reminders(make_ctx(client, chat_id=555, source="cli"), [])
    out = capsys.readouterr().out
    assert "#1  in " in out
    assert "stretch <now>" in out
    assert "<b>" not in out
    assert client.sent == []


@pytest.mark.asyncio
async def test_sched_list_telegram_is_html_and_escaped(tmp_db):
    from commands import personal

    conn = db()
    conn.execute(
        "INSERT INTO scheduled_messages(chat_id, text, due_at, created_at, fired) VALUES (?, ?, ?, ?, 0)",
        (-100777, "post __later__ <b> & co", int(time.time()) + 600, int(time.time())),
    )
    conn.commit()
    client = InfoClient()
    await personal.cmd_sched(make_ctx(client, chat_id=-100777), ["LIST"])
    assert client.sent_kwargs[-1]["parse_mode"] == "html"
    text = client.sent[-1][1]
    assert text.startswith("<b>scheduled</b> (1)\n\n<code>#1</code> in ")
    assert text.endswith("  chat <code>-100777</code>  post __later__ &lt;b&gt; &amp; co")


@pytest.mark.asyncio
async def test_sched_bad_delete_id_and_zero_duration(tmp_db):
    from commands import personal

    group = make_supergroup()
    client = InfoClient({-100777: group})
    ctx = make_ctx(client, chat_id=-100777)
    with pytest.raises(ValueError, match="^usage: sched del <id>$"):
        await personal.cmd_sched(ctx, ["del", "abc"])
    with pytest.raises(ValueError, match="^duration must be positive$"):
        await personal.cmd_sched(ctx, ["0", "hello"])
    assert db().execute("SELECT COUNT(*) FROM scheduled_messages").fetchone()[0] == 0
    await personal.cmd_sched(ctx, ["del", "5"])
    assert client.sent[-1][1] == "no pending scheduled #5"


@pytest.mark.asyncio
async def test_sched_list_cli_stays_plain(tmp_db, capsys):
    from commands import personal

    conn = db()
    conn.execute(
        "INSERT INTO scheduled_messages(chat_id, text, due_at, created_at, fired) VALUES (?, ?, ?, ?, 0)",
        (-100777, "later <x>", int(time.time()) + 600, int(time.time())),
    )
    conn.commit()
    client = InfoClient()
    await personal.cmd_sched(make_ctx(client, chat_id=-100777, source="cli"), ["list"])
    out = capsys.readouterr().out
    assert "chat:-100777  later <x>" in out
    assert "<b>" not in out
    assert client.sent == []


class AvatarClient(InfoClient):
    def __init__(self, entities=None, photos=()):
        super().__init__(entities)
        self.photos = list(photos)

    async def iter_profile_photos(self, user):
        for photo in self.photos:
            yield photo

    async def download_media(self, photo, file=None):
        return file


@pytest.mark.asyncio
async def test_avatars_telegram_hides_local_path(tmp_db, monkeypatch, tmp_path):
    from commands import personal

    monkeypatch.setattr(personal, "EXPORTS_DIR", tmp_path / "exports")

    async def no_pace(*a, **k):
        return None

    monkeypatch.setattr(personal, "pace", no_pace)
    user = User(id=42, first_name="Ann__B", username="ann")
    client = AvatarClient({"@ann": user}, [SimpleNamespace(id=1)])
    await personal.cmd_avatars(make_ctx(client, chat_id=555, user_target=True), ["@ann"])
    assert client.sent_kwargs[-1]["parse_mode"] == "html"
    assert client.sent[-1][1] == (
        "saved <b>1</b> profile photo(s) for Ann__B (@ann) -> <code>exports/avatars/42</code>"
    )
    assert str(tmp_path) not in client.sent[-1][1]


@pytest.mark.asyncio
async def test_avatars_cli_shows_full_path(tmp_db, monkeypatch, tmp_path, capsys):
    from commands import personal

    monkeypatch.setattr(personal, "EXPORTS_DIR", tmp_path / "exports")
    user = User(id=42, first_name="Ann")
    client = AvatarClient({"@ann": user})
    await personal.cmd_avatars(make_ctx(client, chat_id=555, source="cli", user_target=True), ["@ann"])
    out = capsys.readouterr().out
    assert "saved 0 profile photo(s) for Ann (42) -> " in out
    assert str(tmp_path / "exports" / "avatars" / "42") in out
    assert client.sent == []


class SavedClient(InfoClient):
    async def send_message(self, chat, text, **kwargs):
        self.sent_kwargs.append(kwargs)
        return await FakeClient.send_message(self, chat, text, **kwargs)


@pytest.mark.asyncio
async def test_saved_keeps_text_literal(tmp_db):
    from commands import personal

    client = SavedClient()
    await personal.cmd_saved(make_ctx(client, chat_id=555), ["note", "__keep__", "[x](http://a)"])
    assert client.sent[0] == ("me", "note __keep__ [x](http://a)")
    assert "parse_mode" in client.sent_kwargs[0]
    assert client.sent_kwargs[0]["parse_mode"] is None
    assert client.sent[-1] == (555, "saved")


@pytest.mark.asyncio
async def test_afk_telegram_status_is_html_and_bad_cooldown(tmp_db):
    from commands import afk

    client = SavedClient()
    ctx = make_ctx(client, chat_id=555)
    try:
        await afk.cmd_afk(ctx, ["back", "__soon__", "<b>"])
        assert client.sent_kwargs[-1]["parse_mode"] == "html"
        assert client.sent[-1][1] == "<b>AFK on</b>\n<b>message:</b> back __soon__ &lt;b&gt;"
        await afk.cmd_afk(ctx, ["status"])
        assert client.sent_kwargs[-1]["parse_mode"] == "html"
        assert client.sent[-1][1] == (
            "<b>AFK</b> on\n<b>cooldown:</b> 600s\n<b>message:</b> back __soon__ &lt;b&gt;"
        )
        with pytest.raises(ValueError, match="^usage: afk cooldown <seconds>$"):
            await afk.cmd_afk(ctx, ["cooldown", "abc"])
        await afk.cmd_afk(ctx, ["cooldown", "45"])
        assert client.sent[-1][1] == "AFK cooldown 45s"
    finally:
        afk._state.enabled = False
        afk._state.message = afk.DEFAULT_MSG
        afk._state.cooldown = afk.DEFAULT_COOLDOWN


@pytest.mark.asyncio
async def test_afk_cli_status_stays_plain_and_reply_is_literal(tmp_db, capsys):
    from commands import afk

    client = SavedClient()
    try:
        await afk.cmd_afk(make_ctx(client, chat_id=555, source="cli"), ["busy __now__"])
        await afk.cmd_afk(make_ctx(client, chat_id=555, source="cli"), ["status"])
        out = capsys.readouterr().out
        assert "AFK on. message: 'busy __now__'" in out
        assert "<b>" not in out
        assert client.sent == []

        afk._state.last_reply.clear()
        event = SimpleNamespace(
            out=False, sender_id=51, is_private=True, chat_id=51,
            sender=make_user(51), message=SimpleNamespace(message="hi", mentioned=False),
        )
        await afk.maybe_auto_reply(client, event, make_user(1))
        assert client.sent == [(51, "busy __now__")]
        assert client.sent_kwargs[-1]["parse_mode"] is None
    finally:
        afk._state.enabled = False
        afk._state.message = afk.DEFAULT_MSG
        afk._state.last_reply.clear()


@pytest.mark.asyncio
async def test_copycat_on_without_target_in_group_is_rejected(tmp_db):
    from commands import copycat

    group = make_group(777)
    client = SavedClient({-777: group})
    ctx = make_ctx(client, chat_id=-777, me=make_user(1, "Me"))
    ctx.event = object()
    copycat._save_targets(set())
    with pytest.raises(ValueError, match="^reply to a user or pass @user/id$"):
        await copycat.cmd_copycat(ctx, ["on"])
    assert copycat._load_targets() == set()
    assert client.sent == []

    replied = SimpleNamespace(get_sender=None, sender_id=9)

    async def get_sender():
        return make_user(9, "Bob")

    replied.get_sender = get_sender
    ctx = make_ctx(client, chat_id=-777, me=make_user(1, "Me"), reply=replied)
    ctx.event = object()
    await copycat.cmd_copycat(ctx, ["on"])
    assert copycat._load_targets() == {9}
    assert client.sent[-1][1] == "copying user 9"
    copycat._save_targets(set())


@pytest.mark.asyncio
async def test_copycat_list_telegram_is_html_and_mirror_is_literal(tmp_db, monkeypatch):
    from commands import copycat

    copycat._save_targets({123456, 77})
    client = SavedClient()
    await copycat.cmd_copycat(make_ctx(client, chat_id=555), ["list"])
    assert client.sent_kwargs[-1]["parse_mode"] == "html"
    assert client.sent[-1][1] == "<b>copycat targets</b> (2): <code>77</code>, <code>123456</code>"

    async def no_sleep(*a, **k):
        return None

    monkeypatch.setattr(copycat.asyncio, "sleep", no_sleep)
    copycat._last_reply_at.clear()
    copycat._last_mirrored.clear()
    event = SimpleNamespace(
        out=False, sender_id=77, chat_id=555,
        message=SimpleNamespace(message="look __here__ [x](http://a)"),
    )
    await copycat.maybe_mirror(client, event, make_user(1), "$")
    assert client.sent[-1] == (555, "look __here__ [x](http://a)")
    assert client.sent_kwargs[-1]["parse_mode"] is None
    copycat._save_targets(set())


@pytest.mark.asyncio
async def test_copycat_list_cli_stays_plain(tmp_db, capsys):
    from commands import copycat

    copycat._save_targets({77})
    client = SavedClient()
    await copycat.cmd_copycat(make_ctx(client, chat_id=555, source="cli"), ["list"])
    out = capsys.readouterr().out
    assert "copycat targets: 77" in out
    assert "<code>" not in out
    assert client.sent == []
    copycat._save_targets(set())


def _add_mention(sender, chat, content):
    conn = db()
    conn.execute(
        "INSERT INTO mentions(chat_id, message_id, sender_id, sender_name, chat_name, content, created_at, dismissed) "
        "VALUES (1, 1, 2, ?, ?, ?, 0, 0)",
        (sender, chat, content),
    )
    conn.commit()
    return conn.execute("SELECT MAX(id) FROM mentions").fetchone()[0]


@pytest.mark.asyncio
async def test_mentions_list_telegram_is_html_and_escaped(tmp_db):
    from commands import mentions

    _add_mention("bob_x", "grp <1>", "hey __you__ <3 & **all**")
    client = SavedClient()
    await mentions.cmd_mentions(make_ctx(client, chat_id=555), [])
    assert client.sent_kwargs[-1]["parse_mode"] == "html"
    assert client.sent[-1][1] == (
        "<b>mentions</b> (1)\n\n"
        "<code>#1</code> <b>[grp &lt;1&gt;]</b> bob_x: hey __you__ &lt;3 &amp; **all**"
    )


@pytest.mark.asyncio
async def test_mentions_dismiss_checks_id(tmp_db):
    from commands import mentions

    mid = _add_mention("bob", "grp", "hi")
    client = SavedClient()
    ctx = make_ctx(client, chat_id=555)
    with pytest.raises(ValueError, match="^usage: mentions dismiss <id>$"):
        await mentions.cmd_mentions(ctx, ["dismiss", "abc"])
    with pytest.raises(ValueError, match="^no mention #999$"):
        await mentions.cmd_mentions(ctx, ["dismiss", "999"])
    await mentions.cmd_mentions(ctx, ["dismiss", f"#{mid}"])
    assert client.sent[-1][1] == f"dismissed mention #{mid}"
    with pytest.raises(ValueError, match=f"^no mention #{mid}$"):
        await mentions.cmd_mentions(ctx, ["dismiss", str(mid)])
    await mentions.cmd_mentions(ctx, ["list"])
    assert client.sent[-1][1] == "(no mentions logged)"


@pytest.mark.asyncio
async def test_mentions_cli_list_stays_plain(tmp_db, capsys):
    from commands import mentions

    _add_mention("bob", "grp", "hey <3")
    client = SavedClient()
    await mentions.cmd_mentions(make_ctx(client, chat_id=555, source="cli"), ["list"])
    out = capsys.readouterr().out
    assert "#1  [grp] bob: hey <3" in out
    assert "<b>" not in out
    assert client.sent == []


class PfpClient(SavedClient):
    def __init__(self, photos=None):
        super().__init__()
        self.photos = photos or []
        self.uploads = []

    async def get_profile_photos(self, who, limit=1):
        return self.photos

    async def upload_file(self, f):
        self.uploads.append(f)
        return "uploaded"

    async def __call__(self, req):
        self.calls.append(type(req).__name__)
        return None


@pytest.mark.asyncio
async def test_pfp_clear_confirms_in_telegram():
    from commands import selfedit

    client = PfpClient(photos=["p1"])
    await selfedit.cmd_pfp(make_ctx(client, chat_id=555), ["clear"])
    assert client.calls == ["DeletePhotosRequest"]
    assert client.sent[-1] == (555, "pfp cleared")

    client = PfpClient()
    await selfedit.cmd_pfp(make_ctx(client, chat_id=555), ["clear"])
    assert client.calls == []
    assert client.sent[-1] == (555, "no profile photo to clear")

    client = PfpClient(photos=["p1"])
    await selfedit.cmd_pfp(make_ctx(client, chat_id=555, source="cli"), ["clear"])
    assert client.sent == []


@pytest.mark.asyncio
async def test_pfp_rejects_failed_downloads(monkeypatch):
    from commands import selfedit

    client = PfpClient()
    replied = SimpleNamespace(media=object())

    async def dl(file=None):
        return None

    replied.download_media = dl
    with pytest.raises(ValueError, match="^could not download the replied media$"):
        await selfedit.cmd_pfp(make_ctx(client, chat_id=555, reply=replied), [])
    assert client.uploads == []

    async def bad(url):
        raise RuntimeError("GET failed")

    monkeypatch.setattr(selfedit, "get_bytes", bad)
    with pytest.raises(ValueError, match="^could not download that image$"):
        await selfedit.cmd_pfp(make_ctx(client, chat_id=555), ["https://example.com/a.jpg"])
    assert client.uploads == []

    async def ok(file=None):
        file.write(b"img")

    replied.download_media = ok
    await selfedit.cmd_pfp(make_ctx(client, chat_id=555, reply=replied), [])
    assert client.calls == ["UploadProfilePhotoRequest"]
    assert client.sent[-1] == (555, "pfp updated")


class AvClient(SavedClient):
    def __init__(self, entities=None, data=b"img"):
        super().__init__(entities)
        self.data = data
        self.files = []

    async def download_profile_photo(self, entity, file=None):
        if self.data:
            file.write(self.data)
            return "x"
        return None

    async def send_file(self, chat, file, **kwargs):
        self.files.append((chat, kwargs.get("caption"), kwargs))
        return SimpleNamespace(id=1)


@pytest.mark.asyncio
async def test_av_caption_is_escaped_html():
    from commands import selfedit

    user = User(id=42, first_name="Ann__B", last_name="<C> & D")
    client = AvClient({555: user, "@ann": user})
    await selfedit.cmd_av(make_ctx(client, chat_id=555, user_target=True), [])
    chat, caption, kwargs = client.files[0]
    assert chat == 555
    assert kwargs["parse_mode"] == "html"
    assert caption == "Ann__B &lt;C&gt; &amp; D (42)"

    client = AvClient({555: user}, data=b"")
    with pytest.raises(ValueError, match="has no profile photo$"):
        await selfedit.cmd_av(make_ctx(client, chat_id=555, user_target=True), [])
    assert client.files == []


class NameClient(SavedClient):
    def __init__(self, err=None):
        super().__init__()
        self.err = err
        self.reqs = []

    async def __call__(self, req):
        self.reqs.append((req.first_name, req.last_name))
        if self.err is not None:
            raise self.err
        return None


@pytest.mark.asyncio
async def test_name_invalid_gets_clean_error():
    from telethon.errors import FirstNameInvalidError
    from commands import selfedit

    client = NameClient(FirstNameInvalidError(request=None))
    with pytest.raises(ValueError, match="^telegram rejected that name"):
        await selfedit.cmd_name(make_ctx(client, chat_id=555), ["x" * 100])
    assert client.sent == []

    client = NameClient()
    await selfedit.cmd_name(make_ctx(client, chat_id=555), ["Ann", "B", "C"])
    assert client.reqs == [("Ann", "B C")]
    assert client.sent == [(555, "name updated")]


@pytest.mark.asyncio
async def test_reminder_ticker_keeps_text_literal(tmp_db, monkeypatch):
    import commands.personal as personal

    conn = db()
    conn.execute(
        "INSERT INTO reminders(text, due_at, chat_id, created_at, fired) VALUES (?, ?, ?, ?, 0)",
        ("call __mom__ [x](http://a)", int(time.time()) - 5, None, int(time.time())),
    )
    conn.commit()
    client = SavedClient()
    await _run_ticker_once(personal.reminder_ticker, SimpleNamespace(client=client), monkeypatch)
    assert client.sent == [("me", "⏰ REMINDER #1: call __mom__ [x](http://a)")]
    assert client.sent_kwargs[-1]["parse_mode"] is None


@pytest.mark.asyncio
async def test_sched_ticker_keeps_text_literal(tmp_db, monkeypatch):
    import commands.personal as personal

    conn = db()
    conn.execute(
        "INSERT INTO scheduled_messages(chat_id, text, due_at, created_at, fired) VALUES (?, ?, ?, ?, 0)",
        (-100777, "post __later__ [x](http://a)", int(time.time()) - 5, int(time.time())),
    )
    conn.commit()
    group = make_supergroup()
    client = SavedClient({-100777: group})
    await _run_ticker_once(personal.sched_ticker, SimpleNamespace(client=client), monkeypatch)
    assert client.sent == [(group, "post __later__ [x](http://a)")]
    assert client.sent_kwargs[-1]["parse_mode"] is None


class BackupClient(SavedClient):
    async def iter_participants(self, entity, filter=None, limit=None):
        for user in ():
            yield user


@pytest.mark.asyncio
async def test_backup_save_telegram_hides_local_path(monkeypatch, tmp_path):
    from commands import admin

    monkeypatch.setattr(admin, "BACKUPS_DIR", tmp_path / "backups")
    group = Channel(id=777, title="Tom & <Jerry>", photo=None, date=None, megagroup=True)
    client = BackupClient({-100777: group})
    await admin.cmd_backup(make_ctx(client, chat_id=-100777), ["save"])
    saved = list((tmp_path / "backups").glob("*.json"))
    assert len(saved) == 1
    assert client.sent_kwargs[-1]["parse_mode"] == "html"
    assert client.sent[-1][1] == (
        f"saved backup for <b>Tom &amp; &lt;Jerry&gt;</b> -> <code>backups/{saved[0].name}</code>"
    )
    assert str(tmp_path) not in client.sent[-1][1]


@pytest.mark.asyncio
async def test_backup_save_cli_shows_full_path(monkeypatch, tmp_path, capsys):
    from commands import admin

    monkeypatch.setattr(admin, "BACKUPS_DIR", tmp_path / "backups")
    client = BackupClient({-100777: make_supergroup()})
    await admin.cmd_backup(make_ctx(client, chat_id=-100777, source="cli"), ["save"])
    out = capsys.readouterr().out
    assert "saved backup -> " in out
    assert str(tmp_path / "backups") in out
    assert client.sent == []


@pytest.mark.asyncio
async def test_backup_list_telegram_is_html(monkeypatch, tmp_path):
    from commands import admin

    backups = tmp_path / "backups"
    backups.mkdir()
    (backups / "-100777_1700000000.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(admin, "BACKUPS_DIR", backups)
    client = BackupClient({-100777: make_supergroup()})
    await admin.cmd_backup(make_ctx(client, chat_id=-100777), ["list"])
    assert client.sent_kwargs[-1]["parse_mode"] == "html"
    assert client.sent[-1][1] == "<b>backups</b> (1)\n\n<code>-100777_1700000000.json</code>"

    before = len(client.sent)
    await admin.cmd_backup(make_ctx(client, chat_id=-100777, source="cli"), ["list"])
    assert len(client.sent) == before


class AdminClient(SavedClient):
    def __init__(self, entities=None, error=None):
        super().__init__(entities)
        self.admin_error = error

    async def kick_participant(self, entity, user):
        if self.admin_error is not None:
            raise self.admin_error
        self.calls.append(("kick", entity, user))

    async def edit_permissions(self, entity, user=None, **kwargs):
        if self.admin_error is not None:
            raise self.admin_error
        self.calls.append(("edit", entity, user, kwargs))


@pytest.mark.asyncio
async def test_ban_telegram_reply_is_html_and_escaped():
    from commands.admin import cmd_ban

    group = Channel(id=777, title="Tom & <Jerry>", photo=None, date=None, megagroup=True)
    target = make_user(42, "Ann__B")
    client = AdminClient({-100777: group, "@ann": target})
    await cmd_ban(make_ctx(client, chat_id=-100777, user_target=True), ["@ann"])
    assert client.calls[0][0] == "edit"
    assert client.sent_kwargs[-1]["parse_mode"] == "html"
    assert client.sent[-1][1] == "banned <b>Ann__B (42)</b> from <b>Tom &amp; &lt;Jerry&gt;</b>"


@pytest.mark.asyncio
async def test_ban_cli_stays_plain(capsys):
    from commands.admin import cmd_ban

    target = make_user(42, "Ann")
    client = AdminClient({-100777: make_supergroup(), "@ann": target})
    await cmd_ban(make_ctx(client, chat_id=-100777, source="cli", user_target=True), ["@ann"])
    out = capsys.readouterr().out
    assert "banned Ann (42) from super" in out
    assert client.sent == []


@pytest.mark.asyncio
async def test_ban_in_private_chat_and_admin_errors():
    from telethon.errors import ChatAdminRequiredError, UserAdminInvalidError

    from commands.admin import cmd_ban

    bob = User(id=555, first_name="Bob")
    client = AdminClient({555: bob})
    with pytest.raises(ValueError, match="only works in groups and channels"):
        await cmd_ban(make_ctx(client, chat_id=555, user_target=True), [])
    assert client.calls == []

    target = make_user(42, "Ann")
    for err, msg in (
        (ChatAdminRequiredError(request=None), "you need admin rights in this chat"),
        (UserAdminInvalidError(request=None), "you can't do that to this admin"),
    ):
        client = AdminClient({-100777: make_supergroup(), "@ann": target}, error=err)
        with pytest.raises(ValueError, match=msg):
            await cmd_ban(make_ctx(client, chat_id=-100777, user_target=True), ["@ann"])


class MembersClient(AdminClient):
    async def __call__(self, request):
        return SimpleNamespace(participants=[], users=[])

    def __init__(self, entities=None, members=()):
        super().__init__(entities)
        self.members = list(members)
        self.dms = []

    async def iter_participants(self, entity, limit=None):
        for user in self.members[:limit] if limit else self.members:
            yield user

    async def send_message(self, chat, text, **kwargs):
        if not isinstance(chat, (int, str)):
            self.dms.append((chat.id, text, kwargs))
            return SimpleNamespace(id=1)
        return await super().send_message(chat, text, **kwargs)


async def _no_pace(*a, **k):
    return None


@pytest.mark.asyncio
async def test_dmguild_without_confirm_tells_telegram(monkeypatch):
    from commands import admin

    client = MembersClient({-100777: make_supergroup()}, [make_user(42)])
    with pytest.raises(ValueError, match="--confirm"):
        await admin.cmd_dmguild(make_ctx(client, chat_id=-100777), ["hello"])
    assert client.dms == []


@pytest.mark.asyncio
async def test_dmguild_keeps_message_literal_and_reports(monkeypatch):
    from commands import admin

    monkeypatch.setattr(admin, "pace", _no_pace)
    members = [make_user(1, "Me"), make_user(42, "Ann"), make_user(43, "Bot", bot=True)]
    client = MembersClient({-100777: make_supergroup()}, members)
    ctx = make_ctx(client, chat_id=-100777, me=make_user(1, "Me"))
    await admin.cmd_dmguild(ctx, ["--confirm", "hi", "__all__", "[x](http://a)"])
    assert client.dms == [(42, "hi __all__ [x](http://a)", {"parse_mode": None})]
    assert client.sent[-1][1] == "dmguild done: sent <b>1</b>, <b>0</b> failed"
    assert client.sent_kwargs[-1]["parse_mode"] == "html"


@pytest.mark.asyncio
async def test_dmguild_cli_without_confirm_only_warns(capsys):
    from commands import admin

    client = MembersClient({-100777: make_supergroup()}, [make_user(42)])
    await admin.cmd_dmguild(make_ctx(client, chat_id=-100777, source="cli"), ["hello"])
    assert "--confirm" in capsys.readouterr().out
    assert client.dms == []
    assert client.sent == []


@pytest.mark.asyncio
async def test_fetchmembers_telegram_hides_local_path(monkeypatch, tmp_path):
    from commands import admin

    monkeypatch.setattr(admin, "EXPORTS_DIR", tmp_path / "exports")
    members = [make_user(42, "Ann"), make_user(43, "Bob"), make_user(44, "Cy")]
    client = MembersClient({-100777: make_supergroup()}, members)
    ctx = make_ctx(client, chat_id=-100777)
    await admin.cmd_fetchmembers(ctx, ["2"])
    assert client.sent_kwargs[-1]["parse_mode"] == "html"
    assert client.sent[-1][1] == "exported <b>2</b> members -> <code>exports/members_-1000000000777.json</code>"
    assert str(tmp_path) not in client.sent[-1][1]
    for bad in ("0", "abc"):
        with pytest.raises(ValueError, match="^usage: fetchmembers"):
            await admin.cmd_fetchmembers(ctx, [bad])


@pytest.mark.asyncio
async def test_fetchmembers_cli_shows_full_path(monkeypatch, tmp_path, capsys):
    from commands import admin

    monkeypatch.setattr(admin, "EXPORTS_DIR", tmp_path / "exports")
    client = MembersClient({-100777: make_supergroup()}, [make_user(42, "Ann")])
    await admin.cmd_fetchmembers(make_ctx(client, chat_id=-100777, source="cli"), [])
    out = capsys.readouterr().out
    assert "exported 1 members -> " in out
    assert str(tmp_path / "exports" / "members_-1000000000777.json") in out
    assert client.sent == []


@pytest.mark.asyncio
async def test_kick_telegram_reply_is_html_and_escaped():
    from commands.admin import cmd_kick

    group = Channel(id=777, title="Tom & <Jerry>", photo=None, date=None, megagroup=True)
    client = AdminClient({-100777: group, "@ann": make_user(42, "Ann__B")})
    await cmd_kick(make_ctx(client, chat_id=-100777, user_target=True), ["@ann"])
    assert client.calls[0][0] == "kick"
    assert client.sent_kwargs[-1]["parse_mode"] == "html"
    assert client.sent[-1][1] == "kicked <b>Ann__B (42)</b> from <b>Tom &amp; &lt;Jerry&gt;</b>"


@pytest.mark.asyncio
async def test_kick_private_chat_and_admin_error(capsys):
    from telethon.errors import ChatAdminRequiredError

    from commands.admin import cmd_kick

    client = AdminClient({555: User(id=555, first_name="Bob")})
    with pytest.raises(ValueError, match="only works in groups and channels"):
        await cmd_kick(make_ctx(client, chat_id=555, user_target=True), [])
    assert client.calls == []

    client = AdminClient({-100777: make_supergroup(), "@ann": make_user(42, "Ann")}, error=ChatAdminRequiredError(request=None))
    with pytest.raises(ValueError, match="you need admin rights in this chat"):
        await cmd_kick(make_ctx(client, chat_id=-100777, user_target=True), ["@ann"])

    client = AdminClient({-100777: make_supergroup(), "@ann": make_user(42, "Ann")})
    await cmd_kick(make_ctx(client, chat_id=-100777, source="cli", user_target=True), ["@ann"])
    assert "kicked Ann (42) from super" in capsys.readouterr().out
    assert client.sent == []


@pytest.mark.asyncio
async def test_massban_without_confirm_tells_telegram():
    from commands import admin

    client = MembersClient({-100777: make_supergroup()}, [make_user(42)])
    with pytest.raises(ValueError, match="--confirm"):
        await admin.cmd_massban(make_ctx(client, chat_id=-100777), [])
    assert client.calls == []


@pytest.mark.asyncio
async def test_massban_reports_to_telegram_and_refuses_private_chat(monkeypatch):
    from commands import admin

    monkeypatch.setattr(admin, "pace", _no_pace)
    members = [make_user(1, "Me"), make_user(42, "Ann"), make_user(43, "Bob")]
    client = MembersClient({-100777: make_supergroup()}, members)
    await admin.cmd_massban(make_ctx(client, chat_id=-100777, me=make_user(1, "Me")), ["--confirm"])
    assert [c[2].id for c in client.calls] == [42, 43]
    assert client.sent[-1][1] == "massban done: banned <b>2</b>, skipped <b>1</b>, <b>0</b> failed"
    assert client.sent_kwargs[-1]["parse_mode"] == "html"

    client = MembersClient({555: User(id=555, first_name="Bob")}, [make_user(555, "Bob")])
    with pytest.raises(ValueError, match="only works in groups and channels"):
        await admin.cmd_massban(make_ctx(client, chat_id=555), ["--confirm"])
    assert client.calls == []


@pytest.mark.asyncio
async def test_masskick_confirm_prompt_and_telegram_summary(monkeypatch):
    from commands import admin

    monkeypatch.setattr(admin, "pace", _no_pace)
    me = make_user(1, "Me")
    members = [me, make_user(42, "Ann"), make_user(43, "Bob")]
    client = MembersClient({-100777: make_supergroup()}, members)
    with pytest.raises(ValueError, match="--confirm"):
        await admin.cmd_masskick(make_ctx(client, chat_id=-100777, me=me), [])
    assert client.calls == []

    await admin.cmd_masskick(make_ctx(client, chat_id=-100777, me=me), ["--confirm"])
    assert [(c[0], c[2].id) for c in client.calls] == [("kick", 42), ("kick", 43)]
    assert client.sent[-1][1] == "masskick done: kicked <b>2</b>, skipped <b>1</b>, <b>0</b> failed"
    assert client.sent_kwargs[-1]["parse_mode"] == "html"

    client = MembersClient({555: User(id=555, first_name="Bob")}, [make_user(555, "Bob")])
    with pytest.raises(ValueError, match="only works in groups and channels"):
        await admin.cmd_masskick(make_ctx(client, chat_id=555), ["--confirm"])
    assert client.calls == []


@pytest.mark.asyncio
async def test_massunban_confirm_prompt_and_telegram_summary():
    from commands import admin

    client = MembersClient({-100777: make_supergroup()})
    with pytest.raises(ValueError, match="--confirm"):
        await admin.cmd_massunban(make_ctx(client, chat_id=-100777), [])

    await admin.cmd_massunban(make_ctx(client, chat_id=-100777), ["--confirm"])
    assert client.sent[-1][1] == "massunban done: unbanned <b>0</b>, <b>0</b> failed"
    assert client.sent_kwargs[-1]["parse_mode"] == "html"

    client = MembersClient({555: User(id=555, first_name="Bob")})
    with pytest.raises(ValueError, match="only works in groups and channels"):
        await admin.cmd_massunban(make_ctx(client, chat_id=555), ["--confirm"])


@pytest.mark.asyncio
async def test_mute_telegram_reply_and_private_chat(capsys):
    from telethon.errors import RightForbiddenError

    from commands.admin import cmd_mute

    client = AdminClient({-100777: make_supergroup(), "@ann": make_user(42, "Ann__B")})
    await cmd_mute(make_ctx(client, chat_id=-100777, user_target=True), ["@ann", "5m"])
    assert client.calls[0][3]["send_messages"] is False
    assert "until_date" in client.calls[0][3]
    assert client.sent_kwargs[-1]["parse_mode"] == "html"
    assert client.sent[-1][1] == "muted <b>Ann__B (42)</b> for <b>5m</b>"

    await cmd_mute(make_ctx(client, chat_id=-100777, user_target=True), ["@ann"])
    assert client.sent[-1][1] == "muted <b>Ann__B (42)</b>"

    client = AdminClient({555: User(id=555, first_name="Bob")})
    with pytest.raises(ValueError, match="only works in groups and channels"):
        await cmd_mute(make_ctx(client, chat_id=555, user_target=True), [])
    assert client.calls == []

    client = AdminClient({-100777: make_supergroup(), "@ann": make_user(42, "Ann")}, error=RightForbiddenError(request=None))
    with pytest.raises(ValueError, match="your admin rights don't allow that"):
        await cmd_mute(make_ctx(client, chat_id=-100777, user_target=True), ["@ann"])

    client = AdminClient({-100777: make_supergroup(), "@ann": make_user(42, "Ann")})
    await cmd_mute(make_ctx(client, chat_id=-100777, source="cli", user_target=True), ["@ann"])
    assert "muted Ann (42)" in capsys.readouterr().out
    assert client.sent == []


@pytest.mark.asyncio
async def test_nuke_without_confirm_tells_telegram(monkeypatch, capsys):
    from commands import admin

    monkeypatch.setattr(admin, "pace", _no_pace)
    me = make_user(1, "Me")
    client = MembersClient({-100777: make_supergroup(), -1000000000777: make_supergroup()}, [me, make_user(42, "Ann")])
    with pytest.raises(ValueError, match="--confirm"):
        await admin.cmd_nuke(make_ctx(client, chat_id=-100777, me=me), [])
    assert client.calls == []

    await admin.cmd_nuke(make_ctx(client, chat_id=-100777, source="cli", me=me), [])
    assert "--confirm" in capsys.readouterr().out
    assert client.calls == []

    await admin.cmd_nuke(make_ctx(client, chat_id=-100777, me=me), ["--confirm"])
    assert [(c[0], c[2].id) for c in client.calls] == [("edit", 42)]
    assert client.sent[-1][1] == "massban done: banned <b>1</b>, skipped <b>1</b>, <b>0</b> failed"


class PinClient(AdminClient):
    def __init__(self, entities=None, messages=(), error=None):
        super().__init__(entities, error)
        self.messages = set(messages)

    async def get_messages(self, entity, ids=None):
        return SimpleNamespace(id=ids) if ids in self.messages else None

    async def pin_message(self, entity, message, notify=False):
        if self.admin_error is not None:
            raise self.admin_error
        self.calls.append(("pin", message.id))

    async def unpin_message(self, entity, message):
        if self.admin_error is not None:
            raise self.admin_error
        self.calls.append(("unpin", entity, message))


@pytest.mark.asyncio
async def test_pin_reply_and_ids():
    from telethon.errors import ChatAdminRequiredError

    from commands.admin import cmd_pin

    client = PinClient({-100777: make_supergroup()}, messages=[12])
    ctx = make_ctx(client, chat_id=-100777, reply=SimpleNamespace(id=7))
    await cmd_pin(ctx, [])
    assert client.calls == [("pin", 7)]
    assert client.sent[-1][1] == "pinned message <code>7</code>"
    assert client.sent_kwargs[-1]["parse_mode"] == "html"

    await cmd_pin(make_ctx(client, chat_id=-100777), ["12"])
    assert client.calls[-1] == ("pin", 12)

    with pytest.raises(ValueError, match="^no message with id 99$"):
        await cmd_pin(make_ctx(client, chat_id=-100777), ["99"])
    with pytest.raises(ValueError, match="message id"):
        await cmd_pin(make_ctx(client, chat_id=-100777, reply=SimpleNamespace(id=7)), ["abc"])
    with pytest.raises(ValueError, match="message id"):
        await cmd_pin(make_ctx(client, chat_id=-100777), ["0"])
    assert client.calls == [("pin", 7), ("pin", 12)]

    client = PinClient({-100777: make_supergroup()}, messages=[12], error=ChatAdminRequiredError(request=None))
    with pytest.raises(ValueError, match="you need admin rights in this chat"):
        await cmd_pin(make_ctx(client, chat_id=-100777), ["12"])


@pytest.mark.asyncio
async def test_unban_telegram_reply_and_errors(capsys):
    from telethon.errors import ChatAdminRequiredError

    from commands.admin import cmd_unban

    group = Channel(id=777, title="Tom & <Jerry>", photo=None, date=None, megagroup=True)
    client = AdminClient({-100777: group, "@ann": make_user(42, "Ann__B")})
    await cmd_unban(make_ctx(client, chat_id=-100777, user_target=True), ["@ann"])
    assert client.calls[0][0] == "edit"
    assert client.sent_kwargs[-1]["parse_mode"] == "html"
    assert client.sent[-1][1] == "unbanned <b>Ann__B (42)</b> in <b>Tom &amp; &lt;Jerry&gt;</b>"

    client = AdminClient({555: User(id=555, first_name="Bob")})
    with pytest.raises(ValueError, match="only works in groups and channels"):
        await cmd_unban(make_ctx(client, chat_id=555, user_target=True), [])

    client = AdminClient({-100777: make_supergroup(), "@ann": make_user(42, "Ann")}, error=ChatAdminRequiredError(request=None))
    with pytest.raises(ValueError, match="you need admin rights in this chat"):
        await cmd_unban(make_ctx(client, chat_id=-100777, user_target=True), ["@ann"])

    client = AdminClient({-100777: make_supergroup(), "@ann": make_user(42, "Ann")})
    await cmd_unban(make_ctx(client, chat_id=-100777, source="cli", user_target=True), ["@ann"])
    assert "unbanned Ann (42) in super" in capsys.readouterr().out
    assert client.sent == []


@pytest.mark.asyncio
async def test_unmute_telegram_reply_and_errors(capsys):
    from telethon.errors import UserAdminInvalidError

    from commands.admin import cmd_unmute

    client = AdminClient({-100777: make_supergroup(), "@ann": make_user(42, "Ann__B")})
    await cmd_unmute(make_ctx(client, chat_id=-100777, user_target=True), ["@ann"])
    assert client.calls[0][3] == {"send_messages": True}
    assert client.sent_kwargs[-1]["parse_mode"] == "html"
    assert client.sent[-1][1] == "unmuted <b>Ann__B (42)</b>"

    client = AdminClient({555: User(id=555, first_name="Bob")})
    with pytest.raises(ValueError, match="only works in groups and channels"):
        await cmd_unmute(make_ctx(client, chat_id=555, user_target=True), [])

    client = AdminClient({-100777: make_supergroup(), "@ann": make_user(42, "Ann")}, error=UserAdminInvalidError(request=None))
    with pytest.raises(ValueError, match="you can't do that to this admin"):
        await cmd_unmute(make_ctx(client, chat_id=-100777, user_target=True), ["@ann"])

    client = AdminClient({-100777: make_supergroup(), "@ann": make_user(42, "Ann")})
    await cmd_unmute(make_ctx(client, chat_id=-100777, source="cli", user_target=True), ["@ann"])
    assert "unmuted Ann (42)" in capsys.readouterr().out
    assert client.sent == []


@pytest.mark.asyncio
async def test_unpin_rejects_zero_and_reports_to_telegram(capsys):
    from telethon.errors import ChatAdminRequiredError

    from commands.admin import cmd_unpin

    client = PinClient({-100777: make_supergroup()})
    ctx = make_ctx(client, chat_id=-100777, reply=SimpleNamespace(id=7))
    for bad in ("0", "abc"):
        with pytest.raises(ValueError, match="message id"):
            await cmd_unpin(ctx, [bad])
    assert client.calls == []

    await cmd_unpin(ctx, [])
    assert [c[2] for c in client.calls] == [7]
    assert client.sent[-1][1] == "unpinned message <code>7</code>"
    assert client.sent_kwargs[-1]["parse_mode"] == "html"

    await cmd_unpin(make_ctx(client, chat_id=-100777), ["all"])
    assert client.calls[-1][2] is None
    assert client.sent[-1][1] == "<b>unpinned all</b> pinned messages"

    await cmd_unpin(make_ctx(client, chat_id=-100777, source="cli"), ["12"])
    assert "unpinned message 12" in capsys.readouterr().out
    assert len(client.sent) == 2

    client = PinClient({-100777: make_supergroup()}, error=ChatAdminRequiredError(request=None))
    with pytest.raises(ValueError, match="you need admin rights in this chat"):
        await cmd_unpin(make_ctx(client, chat_id=-100777), ["12"])


@pytest.mark.asyncio
async def test_8ball_telegram_escapes_question_and_cli_stays_plain(capsys):
    from commands.fun import cmd_8ball

    client = SavedClient()
    await cmd_8ball(make_ctx(client, chat_id=-100777), ["will", "a_b", "<b>", "*win*?"])
    chat, text = client.sent[-1]
    assert chat == -100777
    assert client.sent_kwargs[-1]["parse_mode"] == "html"
    assert text.startswith("\U0001F3B1 Q: will a_b &lt;b&gt; *win*?\nA: ")

    await cmd_8ball(make_ctx(client, chat_id=-100777, source="cli"), ["ok_then"])
    out = capsys.readouterr().out
    assert "Q: ok_then" in out
    assert "&lt;" not in out
    assert len(client.sent) == 2

    with pytest.raises(ValueError, match="usage: 8ball"):
        await cmd_8ball(make_ctx(client, chat_id=-100777), [])


@pytest.mark.asyncio
async def test_ascii_telegram_pre_is_escaped_and_cli_stays_plain(capsys):
    import pyfiglet
    from telethon.extensions import html as tg_html
    from commands.textfx_cmds import cmd_ascii

    art = pyfiglet.figlet_format("x>y").rstrip()
    assert ">" in art
    client = SavedClient()
    await cmd_ascii(make_ctx(client, chat_id=-100777), ["x>y"])
    sent = client.sent[-1][1]
    assert sent.startswith("<pre>") and sent.endswith("</pre>")
    assert "&gt;" in sent and ">" not in sent[5:-6]
    assert client.sent_kwargs[-1]["parse_mode"] == "html"
    plain, entities = tg_html.parse(sent)
    assert plain.lstrip(chr(0x200B)) == art
    assert [type(e).__name__ for e in entities] == ["MessageEntityPre"]

    await cmd_ascii(make_ctx(client, chat_id=-100777, source="cli"), ["x>y"])
    out = capsys.readouterr().out
    assert "<pre>" not in out and "&gt;" not in out
    assert art in out
    assert len(client.sent) == 2


@pytest.mark.asyncio
async def test_bold_cli_stays_plain_and_telegram_is_escaped(capsys):
    from commands.textfx_cmds import cmd_bold

    client = SavedClient()
    await cmd_bold(make_ctx(client, chat_id=-100777), ["a_b", "<c>", "*d*"])
    assert client.sent[-1][1] == "<b>a_b &lt;c&gt; *d*</b>"
    assert client.sent_kwargs[-1]["parse_mode"] == "html"

    await cmd_bold(make_ctx(client, chat_id=-100777, source="cli"), ["a_b", "<c>"])
    out = capsys.readouterr().out
    assert "a_b <c>" in out
    assert "<b>" not in out and "&lt;" not in out
    assert len(client.sent) == 2


@pytest.mark.asyncio
async def test_italic_cli_stays_plain_and_telegram_is_escaped(capsys):
    from commands.textfx_cmds import cmd_italic

    client = SavedClient()
    await cmd_italic(make_ctx(client, chat_id=-100777), ["a_b", "<c>"])
    assert client.sent[-1][1] == "<i>a_b &lt;c&gt;</i>"
    assert client.sent_kwargs[-1]["parse_mode"] == "html"

    await cmd_italic(make_ctx(client, chat_id=-100777, source="cli"), ["a_b", "<c>"])
    out = capsys.readouterr().out
    assert "a_b <c>" in out
    assert "<i>" not in out and "&lt;" not in out
    assert len(client.sent) == 2


@pytest.mark.asyncio
async def test_code_cli_stays_plain_and_telegram_is_escaped(capsys):
    from commands.textfx_cmds import cmd_code

    client = SavedClient()
    await cmd_code(make_ctx(client, chat_id=-100777), ["a_b", "<c>"])
    assert client.sent[-1][1] == "<code>a_b &lt;c&gt;</code>"
    assert client.sent_kwargs[-1]["parse_mode"] == "html"

    await cmd_code(make_ctx(client, chat_id=-100777, source="cli"), ["a_b", "<c>"])
    out = capsys.readouterr().out
    assert "a_b <c>" in out
    assert "<code>" not in out and "&lt;" not in out
    assert len(client.sent) == 2


@pytest.mark.asyncio
async def test_spoiler_uses_spoiler_entity_and_cli_stays_plain(capsys):
    from telethon.tl.types import MessageEntitySpoiler
    from commands.textfx_cmds import cmd_spoiler

    client = SavedClient()
    await cmd_spoiler(make_ctx(client, chat_id=-100777), ["a_b", "<c>", "\U0001F600"])
    text = "a_b <c> \U0001F600"
    assert client.sent[-1] == (-100777, text)
    entities = client.sent_kwargs[-1]["formatting_entities"]
    assert len(entities) == 1 and isinstance(entities[0], MessageEntitySpoiler)
    assert entities[0].offset == 0
    assert entities[0].length == len(text.encode("utf-16-le")) // 2 == len(text) + 1

    await cmd_spoiler(make_ctx(client, chat_id=-100777, source="cli"), ["hidden_text"])
    out = capsys.readouterr().out
    assert "hidden_text" in out and "tg-spoiler" not in out
    assert len(client.sent) == 2


@pytest.mark.asyncio
async def test_minesweeper_telegram_cells_are_spoilers(capsys):
    from telethon.tl.types import MessageEntitySpoiler
    from commands.fun import cmd_minesweeper

    client = SavedClient()
    await cmd_minesweeper(make_ctx(client, chat_id=-100777), ["4"])
    body = client.sent[-1][1]
    assert body.startswith("Click to play:\n")
    assert "tg-spoiler" not in body and "||" not in body
    entities = client.sent_kwargs[-1]["formatting_entities"]
    assert len(entities) == 16
    raw = body.encode("utf-16-le")
    covered = []
    for e in entities:
        assert isinstance(e, MessageEntitySpoiler)
        covered.append(raw[e.offset * 2:(e.offset + e.length) * 2].decode("utf-16-le"))
    grid = "".join(body.split("\n")[1:])
    assert "".join(covered) == grid
    assert all(c in {"\U0001F4A3", "\u2b1c"} or c[0].isdigit() for c in covered)

    await cmd_minesweeper(make_ctx(client, chat_id=-100777, source="cli"), ["3"])
    out = capsys.readouterr().out
    assert "||" in out and "tg-spoiler" not in out
    assert len(client.sent) == 2


@pytest.mark.asyncio
async def test_hastebin_uses_paste_rs_and_reports_failures(monkeypatch):
    from commands import textfx_cmds

    calls = []

    async def fake_post(url, body, **kwargs):
        calls.append((url, body))
        return "https://paste.rs/abc123\n"

    monkeypatch.setattr(textfx_cmds, "post_bytes", fake_post)
    client = SavedClient()
    await textfx_cmds.cmd_hastebin(make_ctx(client, chat_id=-100777), ["hello", "world"])
    assert calls == [("https://paste.rs/", b"hello world")]
    assert client.sent[-1][1] == "https://paste.rs/abc123"

    async def bad_post(url, body, **kwargs):
        raise RuntimeError("POST returned 500")

    monkeypatch.setattr(textfx_cmds, "post_bytes", bad_post)
    with pytest.raises(RuntimeError, match="^paste upload failed$"):
        await textfx_cmds.cmd_hastebin(make_ctx(client, chat_id=-100777), ["hello"])

    async def junk_post(url, body, **kwargs):
        return "<html>nope</html>"

    monkeypatch.setattr(textfx_cmds, "post_bytes", junk_post)
    with pytest.raises(RuntimeError, match="^paste upload failed$"):
        await textfx_cmds.cmd_hastebin(make_ctx(client, chat_id=-100777), ["hello"])


@pytest.mark.asyncio
async def test_encode_telegram_keeps_output_literal(capsys):
    from commands.textfx_cmds import cmd_encode

    client = SavedClient()
    await cmd_encode(make_ctx(client, chat_id=-100777), ["rot13", "a_b", "<c>", "*d*"])
    assert client.sent[-1][1] == "n_o &lt;p&gt; *q*"
    assert client.sent_kwargs[-1]["parse_mode"] == "html"

    await cmd_encode(make_ctx(client, chat_id=-100777, source="cli"), ["rot13", "a_b", "<c>"])
    out = capsys.readouterr().out
    assert "n_o <p>" in out and "&lt;" not in out
    assert len(client.sent) == 2


@pytest.mark.asyncio
async def test_decode_telegram_literal_and_rejects_bad_base64(capsys):
    from commands.textfx_cmds import cmd_decode

    client = SavedClient()
    await cmd_decode(make_ctx(client, chat_id=-100777), ["rot13", "n_b", "<p>"])
    assert client.sent[-1][1] == "a_o &lt;c&gt;"
    assert client.sent_kwargs[-1]["parse_mode"] == "html"

    await cmd_decode(make_ctx(client, chat_id=-100777), ["aGVsbG8"])
    assert client.sent[-1][1] == "hello"

    with pytest.raises(ValueError, match="base64 decode failed"):
        await cmd_decode(make_ctx(client, chat_id=-100777), ["!!!"])
    assert len(client.sent) == 2

    await cmd_decode(make_ctx(client, chat_id=-100777, source="cli"), ["rot13", "n_b"])
    out = capsys.readouterr().out
    assert "a_o" in out


@pytest.mark.asyncio
async def test_leet_telegram_keeps_output_literal():
    from commands.textfx_cmds import cmd_leet

    client = SavedClient()
    await cmd_leet(make_ctx(client, chat_id=-100777), ["hello_world", "<b>"])
    assert client.sent[-1][1] == "h3ll0_w0rld &lt;b&gt;"
    assert client.sent_kwargs[-1]["parse_mode"] == "html"


@pytest.mark.asyncio
async def test_devowel_telegram_keeps_output_literal():
    from commands.textfx_cmds import cmd_devowel

    client = SavedClient()
    await cmd_devowel(make_ctx(client, chat_id=-100777), ["hello_world", "<b>", "__x__"])
    assert client.sent[-1][1] == "hll_wrld &lt;b&gt; __x__"
    assert client.sent_kwargs[-1]["parse_mode"] == "html"


@pytest.mark.asyncio
async def test_reverse_telegram_keeps_output_literal():
    from commands.textfx_cmds import cmd_reverse

    client = SavedClient()
    await cmd_reverse(make_ctx(client, chat_id=-100777), ["a_b", "<c>", "*d*"])
    assert client.sent[-1][1] == "*d* &gt;c&lt; b_a"
    assert client.sent_kwargs[-1]["parse_mode"] == "html"


@pytest.mark.asyncio
async def test_mock_telegram_keeps_output_literal():
    from commands.textfx_cmds import cmd_mock

    client = SavedClient()
    await cmd_mock(make_ctx(client, chat_id=-100777), ["hello_world", "<b>"])
    assert client.sent[-1][1] == "hElLo_WoRlD &lt;b&gt;"
    assert client.sent_kwargs[-1]["parse_mode"] == "html"



@pytest.mark.asyncio
async def test_spam_count_validation_and_literal_text(monkeypatch):
    import commands.bulk as bulk

    monkeypatch.setattr(bulk, "pace", _no_pace)
    group = make_supergroup()
    client = SavedClient({-100777: group})
    ctx = make_ctx(client, chat_id=-100777)
    await bulk.cmd_spam(ctx, ["2", "hi", "__all__", "--here"])
    assert client.sent == [(group, "hi __all__ --here")] * 2
    assert all(k["parse_mode"] is None for k in client.sent_kwargs)

    for bad in (["abc", "hi"], ["0", "hi"], ["-100777", "-3", "hi"]):
        with pytest.raises(ValueError):
            await bulk.cmd_spam(make_ctx(client, chat_id=-100777), bad)


@pytest.mark.asyncio
async def test_spam_reports_total_failure(monkeypatch):
    import commands.bulk as bulk

    monkeypatch.setattr(bulk, "pace", _no_pace)
    group = make_supergroup()
    client = SavedClient({-100777: group})

    async def blocked(chat, text, **kwargs):
        raise PeerFloodError(request=None)

    client.send_message = blocked
    with pytest.raises(PeerFloodError):
        await bulk.cmd_spam(make_ctx(client, chat_id=-100777), ["3", "hi"])


@pytest.mark.asyncio
async def test_flood_count_validation(monkeypatch):
    import commands.bulk as bulk
    from utils.textfx import FLOOD_BODY

    monkeypatch.setattr(bulk, "pace", _no_pace)
    group = make_supergroup()
    client = SavedClient({-100777: group})
    await bulk.cmd_flood(make_ctx(client, chat_id=-100777), ["3"])
    assert client.sent == [(group, FLOOD_BODY)] * 3

    for bad in (["abc"], ["0"], ["-100777", "0"]):
        with pytest.raises(ValueError, match="usage: flood"):
            await bulk.cmd_flood(make_ctx(client, chat_id=-100777), bad)


@pytest.mark.asyncio
async def test_flood_reports_total_failure(monkeypatch):
    import commands.bulk as bulk

    monkeypatch.setattr(bulk, "pace", _no_pace)
    client = SavedClient({-100777: make_supergroup()})

    async def blocked(chat, text, **kwargs):
        raise PeerFloodError(request=None)

    client.send_message = blocked
    with pytest.raises(PeerFloodError):
        await bulk.cmd_flood(make_ctx(client, chat_id=-100777), ["3"])


@pytest.mark.asyncio
async def test_hidemention_keeps_text_literal():
    import commands.bulk as bulk
    from utils.textfx import hide_mention

    group = make_supergroup()
    client = SavedClient({-100777: group})
    await bulk.cmd_hidemention(make_ctx(client, chat_id=-100777), ["__see__", "|", "secret"])
    assert client.sent == [(group, hide_mention("__see__", "secret"))]
    assert client.sent_kwargs[-1]["parse_mode"] is None


@pytest.mark.asyncio
async def test_fakeaddress_count_validation():
    import commands.bulk as bulk

    group = make_supergroup()
    client = SavedClient({-100777: group})
    await bulk.cmd_fakeaddress(make_ctx(client, chat_id=-100777), ["3"])
    assert len(client.sent[-1][1].splitlines()) == 3

    for bad in (["abc"], ["0"]):
        with pytest.raises(ValueError, match="usage: fakeaddress"):
            await bulk.cmd_fakeaddress(make_ctx(client, chat_id=-100777), bad)


@pytest.mark.asyncio
async def test_mashnames_keeps_text_literal():
    import commands.bulk as bulk
    from utils.textfx import mash_names

    group = make_supergroup()
    client = SavedClient({-100777: group})
    await bulk.cmd_mashnames(make_ctx(client, chat_id=-100777), ["__alpha__", "**rhino**"])
    assert client.sent == [(group, mash_names("__alpha__", "**rhino**"))]
    assert client.sent_kwargs[-1]["parse_mode"] is None


@pytest.mark.asyncio
async def test_dm_literal_text_and_telegram_reply():
    import commands.bulk as bulk

    user = make_user(42, "Ann <3")
    client = SavedClient({-100777: make_supergroup(), "@ann": user})
    await bulk.cmd_dm(make_ctx(client, chat_id=-100777, user_target=True), ["@ann", "hi", "__there__", "[x](http://a)"])
    assert client.sent[0] == (user, "hi __there__ [x](http://a)")
    assert client.sent_kwargs[0]["parse_mode"] is None
    assert client.sent[-1] == (-100777, "dm sent to <b>Ann &lt;3</b>")
    assert client.sent_kwargs[-1]["parse_mode"] == "html"

    cli = SavedClient({"@ann": user})
    await bulk.cmd_dm(make_ctx(cli, source="cli", user_target=True), ["@ann", "hi"])
    assert cli.sent == [(user, "hi")]


@pytest.mark.asyncio
async def test_dmall_literal_text_and_telegram_summary(monkeypatch):
    import commands.bulk as bulk

    users = [make_user(10), make_user(11)]

    async def fake_contacts(client):
        return users

    monkeypatch.setattr(bulk, "_contacts", fake_contacts)
    monkeypatch.setattr(bulk, "pace", _no_pace)
    client = SavedClient()
    await bulk.cmd_dmall(make_ctx(client, chat_id=-100777), ["--confirm", "hi", "__all__"])
    assert client.sent[:2] == [(users[0], "hi __all__"), (users[1], "hi __all__")]
    assert client.sent_kwargs[0]["parse_mode"] is None
    assert client.sent[-1] == (-100777, "dmall done: sent <b>2</b>, <b>0</b> failed")
    assert client.sent_kwargs[-1]["parse_mode"] == "html"


@pytest.mark.asyncio
async def test_dmall_telegram_summary_when_stopped(monkeypatch):
    import commands.bulk as bulk

    async def fake_contacts(client):
        return [make_user(i) for i in range(10, 13)]

    monkeypatch.setattr(bulk, "_contacts", fake_contacts)
    monkeypatch.setattr(bulk, "pace", _no_pace)
    client = SavedClient()

    async def blocked(chat, text, **kwargs):
        if chat == -100777:
            return await SavedClient.send_message(client, chat, text, **kwargs)
        raise PeerFloodError(request=None)

    client.send_message = blocked
    await bulk.cmd_dmall(make_ctx(client, chat_id=-100777), ["--confirm", "hi"])
    assert client.sent[-1] == (-100777, "dmall done: sent <b>0</b>, <b>0</b> failed, stopped early")


@pytest.mark.asyncio
async def test_dick_telegram_escapes_name(capsys):
    import commands.memes as memes

    me = User(id=1, first_name="Ann__B", last_name="<C>")
    client = SavedClient({-100777: make_supergroup()})
    await memes.cmd_dick(make_ctx(client, chat_id=-100777, me=me, user_target=True), [])
    text = client.sent[-1][1]
    assert text.startswith("Ann__B &lt;C&gt;'s size:  8")
    assert text.endswith("D")
    assert client.sent_kwargs[-1]["parse_mode"] == "html"

    cli = SavedClient({-100777: make_supergroup()})
    await memes.cmd_dick(make_ctx(cli, chat_id=-100777, me=me, source="cli", user_target=True), [])
    assert "Ann__B <C>'s size" in capsys.readouterr().out


@pytest.mark.asyncio
async def test_fakeipban_telegram_escapes_name_and_reason():
    import commands.memes as memes

    user = User(id=42, first_name="Ann__B", last_name="<C>", username="ann_b")
    client = SavedClient({-100777: make_supergroup(), "@ann": user})
    await memes.cmd_fakeipban(make_ctx(client, chat_id=-100777, user_target=True), ["@ann", "__spam__", "<x>"])
    assert client.sent[-1][1] == "Ann__B &lt;C&gt; (@ann_b) has been IP-blacklisted (__spam__ &lt;x&gt;)  [meme, not real]"
    assert client.sent_kwargs[-1]["parse_mode"] == "html"


@pytest.mark.asyncio
async def test_action_gif_caption_is_escaped(monkeypatch):
    import commands.memes as memes

    async def fake_url(kind):
        return f"https://cdn.example/{kind}.gif"

    monkeypatch.setattr(memes, "_action_url", fake_url)
    user = User(id=42, first_name="Ann__B", last_name="<C>", username="ann_b")
    me = User(id=1, first_name="Me_&_I")
    client = AvClient({-100777: make_supergroup(), "@ann": user})
    for kind, fn in (
        ("feed", memes.cmd_feed), ("hug", memes.cmd_hug), ("kiss", memes.cmd_kiss),
        ("pat", memes.cmd_pat), ("slap", memes.cmd_slap), ("smug", memes.cmd_smug),
        ("tickle", memes.cmd_tickle),
    ):
        await fn(make_ctx(client, chat_id=-100777, me=me, user_target=True), ["@ann"])
        chat, caption, kwargs = client.files[-1]
        assert caption == f"Ann__B &lt;C&gt; (@ann_b) got a {kind} from Me_&amp;_I"
        assert kwargs["parse_mode"] == "html"


class FryClient(AvClient):
    async def send_file(self, chat, file, **kwargs):
        self.files.append((chat, kwargs.get("caption"), kwargs, file.getvalue()))
        return SimpleNamespace(id=1)


@pytest.mark.asyncio
async def test_fry_caption_escaped_and_bad_photo_error():
    import io as _io

    from PIL import Image

    import commands.memes as memes

    src = _io.BytesIO()
    Image.new("RGB", (64, 64), (200, 40, 40)).save(src, "PNG")
    user = User(id=42, first_name="Ann__B", last_name="<C>", username="ann_b")
    client = FryClient({-100777: make_supergroup(), "@ann": user}, data=src.getvalue())
    await memes.cmd_fry(make_ctx(client, chat_id=-100777, user_target=True), ["@ann"])
    chat, caption, kwargs, data = client.files[0]
    assert caption == "fried Ann__B &lt;C&gt; (@ann_b)"
    assert kwargs["parse_mode"] == "html"
    assert Image.open(_io.BytesIO(data)).format == "JPEG"

    client = FryClient({-100777: make_supergroup(), "@ann": user}, data=b"")
    with pytest.raises(RuntimeError, match="no profile photo to fry"):
        await memes.cmd_fry(make_ctx(client, chat_id=-100777, user_target=True), ["@ann"])

    client = FryClient({-100777: make_supergroup(), "@ann": user}, data=b"not an image")
    with pytest.raises(RuntimeError, match="could not read that profile photo"):
        await memes.cmd_fry(make_ctx(client, chat_id=-100777, user_target=True), ["@ann"])
    assert client.files == []


@pytest.mark.asyncio
async def test_hack_animation_is_escaped_html(monkeypatch):
    import commands.memes as memes

    async def no_sleep(_):
        return None

    monkeypatch.setattr(memes.asyncio, "sleep", no_sleep)
    edits = []

    class HackMsg:
        async def edit(self, text, **kwargs):
            edits.append((text, kwargs))

    user = User(id=42, first_name="Ann__B", last_name="<C>", username="ann_b")
    client = SavedClient({-100777: make_supergroup(), "@ann": user})

    async def send_message(chat, text, **kwargs):
        client.sent.append((chat, text))
        client.sent_kwargs.append(kwargs)
        return HackMsg()

    client.send_message = send_message
    await memes.cmd_hack(make_ctx(client, chat_id=-100777, user_target=True), ["@ann"])
    assert client.sent[-1][1] == "--- hacking Ann__B &lt;C&gt; (@ann_b) ---"
    assert client.sent_kwargs[-1]["parse_mode"] == "html"
    assert len(edits) == 4
    assert edits[-1][0] == "got Ann__B &lt;C&gt; (@ann_b)'s account. ez  [joke]"
    assert all(kw["parse_mode"] == "html" for _, kw in edits)


@pytest.mark.asyncio
async def test_howfemboy_user_target_stays_in_chat_and_escapes():
    import commands.memes as memes

    load_commands()
    assert get_command("howfemboy").user_target is True
    group = make_supergroup()
    user = User(id=123456789, first_name="Bobby__B", last_name="<X>", username="bobby")
    client = SavedClient({-100777: group, "@bobby": user, 123456789: user})
    for ref in ("@bobby", "123456789"):
        ctx = make_ctx(client, chat_id=-100777, me=make_user(1, "Me"), user_target=True)
        await memes.cmd_howfemboy(ctx, [ref])
        assert client.sent[-1][0] == group
        assert client.sent[-1][1].startswith("Bobby__B &lt;X&gt; (@bobby) is ")
        assert client.sent[-1][1].endswith("% femboy")
        assert client.sent_kwargs[-1]["parse_mode"] == "html"

    await memes.cmd_howfemboy(make_ctx(client, chat_id=-100777, user_target=True), ["some", "__name__"])
    assert client.sent[-1][1].startswith("some __name__ is ")


@pytest.mark.asyncio
async def test_howgay_user_target_stays_in_chat_and_escapes():
    import commands.memes as memes

    load_commands()
    assert get_command("howgay").user_target is True
    group = make_supergroup()
    user = User(id=123456789, first_name="Bobby__B", last_name="<X>", username="bobby")
    client = SavedClient({-100777: group, "@bobby": user, 123456789: user})
    for ref in ("@bobby", "123456789"):
        ctx = make_ctx(client, chat_id=-100777, me=make_user(1, "Me"), user_target=True)
        await memes.cmd_howgay(ctx, [ref])
        assert client.sent[-1][0] == group
        assert client.sent[-1][1].startswith("Bobby__B &lt;X&gt; (@bobby) is ")
        assert client.sent[-1][1].endswith("% gay")
        assert client.sent_kwargs[-1]["parse_mode"] == "html"

    await memes.cmd_howgay(make_ctx(client, chat_id=-100777, user_target=True), ["some", "__name__"])
    assert client.sent[-1][0] == group
    assert client.sent[-1][1].startswith("some __name__ is ")


class MashClient(SavedClient):
    def __init__(self, entities=None, members=()):
        super().__init__(entities)
        self.members = list(members)

    async def iter_participants(self, entity, limit=None):
        for user in self.members:
            yield user


@pytest.mark.asyncio
async def test_mashmembers_telegram_escapes_names():
    import commands.memes as memes

    members = [User(id=1, first_name="__Alpha__"), User(id=2, first_name="<Beta>")]
    group = make_supergroup()
    client = MashClient({-100777: group}, members)
    await memes.cmd_mashmembers(make_ctx(client, chat_id=-100777), [])
    assert client.sent[-1][0] == group
    assert client.sent[-1][1] in ("__Alta&gt;", "&lt;Bepha__")
    assert client.sent_kwargs[-1]["parse_mode"] == "html"

    client = MashClient({-100777: group}, members[:1])
    with pytest.raises(RuntimeError, match="need at least 2 members"):
        await memes.cmd_mashmembers(make_ctx(client, chat_id=-100777), [])


@pytest.mark.asyncio
async def test_swat_telegram_escapes_names():
    import commands.memes as memes

    user = User(id=42, first_name="Ann__B", last_name="<C>", username="ann_b")
    me = User(id=1, first_name="Me__&")
    group = make_supergroup()
    client = SavedClient({-100777: group, "@ann": user})
    await memes.cmd_swat(make_ctx(client, chat_id=-100777, me=me, user_target=True), ["@ann"])
    assert client.sent[-1] == (group, "Ann__B &lt;C&gt; (@ann_b) has been swatted by Me__&amp; 🚓\n[joke text only]")
    assert client.sent_kwargs[-1]["parse_mode"] == "html"


@pytest.mark.asyncio
async def test_tokengrab_telegram_escapes_name_and_reason():
    import commands.memes as memes

    user = User(id=42, first_name="Ann__B", last_name="<C>", username="ann_b")
    group = make_supergroup()
    client = SavedClient({-100777: group, "@ann": user})
    await memes.cmd_tokengrab(make_ctx(client, chat_id=-100777, user_target=True), ["@ann", "__why__", "<x>"])
    assert client.sent[-1] == (group, "Ann__B &lt;C&gt; (@ann_b) has been token grabbed for __why__ &lt;x&gt;  [meme, not real]")
    assert client.sent_kwargs[-1]["parse_mode"] == "html"


class TweetClient(AvClient):
    async def send_file(self, chat, file, **kwargs):
        data = file.getvalue() if hasattr(file, "getvalue") else file
        self.files.append((chat, kwargs.get("caption"), kwargs, data))
        return SimpleNamespace(id=1)


@pytest.mark.asyncio
async def test_tweet_at_username_stays_in_chat_and_renders_locally():
    import io as _io

    from PIL import Image

    import commands.memes as memes

    load_commands()
    assert get_command("tweet").user_target is True
    group = make_supergroup()
    bobby = User(id=123456789, first_name="Bobby", username="bobby")
    client = TweetClient({-100777: group, "@bobby": bobby})
    await memes.cmd_tweet(make_ctx(client, chat_id=-100777, user_target=True), ["@bobby", "hello", "__world__"])
    chat, caption, kwargs, data = client.files[0]
    assert chat == group
    assert caption is None
    img = Image.open(_io.BytesIO(data))
    assert img.format == "PNG"
    assert img.size == (960, 416)

    long_client = TweetClient({-100777: group})
    await memes.cmd_tweet(make_ctx(long_client, chat_id=-100777, user_target=True), ["bob", "word " * 60])
    tall = Image.open(_io.BytesIO(long_client.files[0][3]))
    assert tall.height > img.height

    with pytest.raises(ValueError, match="usage: tweet"):
        await memes.cmd_tweet(make_ctx(client, chat_id=-100777, user_target=True), ["@bobby"])
    with pytest.raises(ValueError, match="usage: tweet"):
        await memes.cmd_tweet(make_ctx(client, chat_id=-100777, user_target=True), ["@", "hi"])


@pytest.mark.asyncio
async def test_tweet_falls_back_to_escaped_text(monkeypatch):
    import commands.memes as memes

    def broken(username, text):
        raise OSError("no font")

    async def no_api(url):
        raise RuntimeError("down")

    monkeypatch.setattr(memes, "_tweet_image", broken)
    monkeypatch.setattr(memes, "get_json", no_api)
    group = make_supergroup()
    client = TweetClient({-100777: group})
    await memes.cmd_tweet(make_ctx(client, chat_id=-100777, user_target=True), ["@bob", "hi", "__there__", "<b>"])
    assert client.files == []
    assert client.sent[-1] == (group, "@bob: hi __there__ &lt;b&gt;")
    assert client.sent_kwargs[-1]["parse_mode"] == "html"
