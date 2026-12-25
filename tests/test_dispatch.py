from __future__ import annotations

import pytest

from commands.handler import CommandHandler
from commands.helptext import format_help, normalize_category
from commands.registry import all_commands, get_command, load_commands
from utils.parse import inject_chat, resolve_alias


REQUIRED = {
    "chats", "enter", "watch", "unwatch", "qs", "help",
    "whois", "profile", "chatinfo", "weather", "geoip", "mac", "btc", "eth",
    "shorten", "qr", "joke", "advice", "translate",
    "clear", "archive", "qdel", "typing", "snipe", "editsnipe", "editall",
    "note", "bm", "remind", "sched", "mentions", "avatars", "afk",
    "bio", "name", "pfp", "av", "saved",
    "kick", "ban", "unban", "mute", "unmute", "pin", "unpin",
    "fetchmembers", "backup",
    "8ball", "slot", "minesweeper", "cat", "dog", "fox",
    "ascii", "hastebin", "encode", "decode", "leet", "devowel", "reverse",
    "bold", "italic", "code", "spoiler", "mock",
    "spam", "flood", "clearchat", "hidemention", "invis", "junknick",
    "fakeaddress", "mashnames", "everyonelink",
    "copycat", "dmall", "fry", "tweet", "dick", "howgay", "swat",
    "fakeipban", "fakenitro", "tokengrab", "mashmembers",
    "hug", "pat", "kiss", "slap", "smug", "tickle", "feed",
    "massunban", "massban", "masskick", "nuke",
}


def test_all_required_commands_registered():
    load_commands()
    names = {c.name for c in all_commands()}
    missing = REQUIRED - names
    assert not missing, f"missing commands: {sorted(missing)}"


def test_aliases_resolve_to_registered_commands():
    load_commands()
    assert get_command("c").name == "chats"
    assert get_command("tgrab").name == "tokengrab"
    assert get_command(resolve_alias("ui")).name == "whois"


def test_help_categories():
    load_commands()
    text = format_help()
    assert "Basics / navigation" in text
    assert "spam" in text
    section = format_help("admin")
    assert "massunban" in section
    assert normalize_category("msgs") == "message"


@pytest.mark.asyncio
async def test_unknown_command_raises():
    handler = CommandHandler(client=None, config={"prefix": "$"}, start_tasks=False)
    with pytest.raises(ValueError, match="unknown command"):
        await handler.process("definitely-not-a-command", [])


@pytest.mark.asyncio
async def test_cli_only_rejected_from_prefix():
    handler = CommandHandler(client=None, config={"prefix": "$"}, start_tasks=False)
    with pytest.raises(ValueError, match="CLI-only"):
        await handler.process("enter", ["123"], source="prefix", chat_id=1)


@pytest.mark.asyncio
async def test_help_cli_prints(capsys):
    handler = CommandHandler(client=None, config={"prefix": "$"}, start_tasks=False)
    await handler.process("help", ["fun"], source="cli")
    out = capsys.readouterr().out
    assert "8ball" in out or "Fun" in out


def test_prefix_injects_chat_for_spam():
    load_commands()
    spec = get_command("spam")
    assert spec.needs_chat
    args = inject_chat(["3", "hello"], -100555666777, spec.needs_chat)
    assert args[0] == "-100555666777"
    assert args[1:] == ["3", "hello"]


def test_dmall_requires_confirm_in_usage():
    load_commands()
    spec = get_command("dmall")
    assert "--confirm" in spec.usage
    spec = get_command("massunban")
    assert "--confirm" in spec.usage
