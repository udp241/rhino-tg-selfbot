from __future__ import annotations

import pytest

from utils.parse import (
    fmt_remaining,
    inject_chat,
    looks_like_chat_id,
    parse_command_line,
    parse_duration,
    resolve_alias,
    strip_confirm,
    take_chat,
)


def test_parse_prefix_line():
    cmd, args = parse_command_line("$whois @rhino", prefix="$")
    assert cmd == "whois"
    assert args == ["@rhino"]


def test_parse_cli_line():
    cmd, args = parse_command_line("qs -1001234567890 hello there")
    assert cmd == "qs"
    assert args[0] == "-1001234567890"
    assert args[1:] == ["hello", "there"]


def test_parse_quoted_args():
    cmd, args = parse_command_line('note add "hello world"')
    assert cmd == "note"
    assert args == ["add", "hello world"]


def test_empty_prefix_only():
    cmd, args = parse_command_line("$", prefix="$")
    assert cmd is None
    assert args == []


def test_aliases():
    assert resolve_alias("c") == "chats"
    assert resolve_alias("tr") == "translate"
    assert resolve_alias("tgrab") == "tokengrab"


def test_duration_combos():
    assert parse_duration("30s") == 30
    assert parse_duration("5m") == 300
    assert parse_duration("1h30m") == 5400
    assert parse_duration("2d") == 172800
    assert parse_duration("90") == 90


def test_duration_invalid():
    with pytest.raises(ValueError):
        parse_duration("soon")


def test_fmt_remaining():
    assert fmt_remaining(9) == "9s"
    assert "m" in fmt_remaining(125)


def test_looks_like_chat_id():
    assert looks_like_chat_id("-1001234567890")
    assert looks_like_chat_id("123456789")
    assert looks_like_chat_id("@channelname")
    assert not looks_like_chat_id("10")
    assert not looks_like_chat_id("hello")


def test_inject_chat_for_prefix_clear():
    assert inject_chat(["10"], -100111, True) == ["-100111", "10"]
    assert inject_chat(["-100222", "10"], -100111, True) == ["-100222", "10"]
    assert inject_chat(["hi"], -100111, False) == ["hi"]


def test_take_chat_falls_back_to_current():
    ref, rest = take_chat(["5", "hello"], 999001)
    assert ref == 999001
    assert rest == ["5", "hello"]
    ref, rest = take_chat(["-1001234567890", "5"], 999001)
    assert ref == -1001234567890
    assert rest == ["5"]


def test_strip_confirm():
    args, ok = strip_confirm(["--confirm", "hello"])
    assert ok is True
    assert args == ["hello"]
    args, ok = strip_confirm(["hello"])
    assert ok is False
