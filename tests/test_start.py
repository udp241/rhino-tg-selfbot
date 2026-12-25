from __future__ import annotations

import pytest

from main import configured_phone, start_client


class FakeClient:
    def __init__(self):
        self.calls = []

    async def start(self, phone=None, **kwargs):
        if phone is None and "phone" not in kwargs:
            self.calls.append(("interactive", None))
            return self
        if not phone:
            raise ValueError("No phone number or bot token provided.")
        self.calls.append(("phone", phone))
        return self


def test_configured_phone_strips_blank():
    assert configured_phone({"phone": ""}) == ""
    assert configured_phone({"phone": "   "}) == ""
    assert configured_phone({}) == ""
    assert configured_phone({"phone": " +15551212 "}) == "+15551212"


@pytest.mark.asyncio
async def test_blank_phone_calls_start_without_phone():
    client = FakeClient()
    await start_client(client, "")
    await start_client(client, "   ")
    assert client.calls == [("interactive", None), ("interactive", None)]


@pytest.mark.asyncio
async def test_set_phone_is_passed_through():
    client = FakeClient()
    await start_client(client, "+15551212")
    assert client.calls == [("phone", "+15551212")]


@pytest.mark.asyncio
async def test_passing_empty_phone_would_fail_like_telethon():
    client = FakeClient()
    with pytest.raises(ValueError, match="No phone number"):
        await client.start(phone="")
