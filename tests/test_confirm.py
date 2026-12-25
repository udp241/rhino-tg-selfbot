from __future__ import annotations

import pytest

from commands.bulk import cmd_dmall
from commands.context import Ctx
from commands.registry import get_command, load_commands
from utils.parse import strip_confirm


def test_confirm_must_be_on_the_same_line():
    args, ok = strip_confirm(["hello", "world"])
    assert ok is False
    args, ok = strip_confirm(["hello", "--confirm"])
    assert ok is True
    assert args == ["hello"]


@pytest.mark.asyncio
async def test_dmall_without_confirm_raises():
    ctx = Ctx(client=None, config={}, source="cli")
    with pytest.raises(ValueError, match="--confirm"):
        await cmd_dmall(ctx, ["hello", "contacts"])


def test_bulk_admin_usage_requires_confirm():
    load_commands()
    for name in ("massunban", "massban", "masskick", "nuke", "dmguild", "dmall"):
        assert "--confirm" in get_command(name).usage
