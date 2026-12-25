from __future__ import annotations

import pytest

from utils.flood import call_with_flood_wait, flood_seconds, paced_map


class FakeFloodWait(Exception):
    def __init__(self, seconds: float):
        super().__init__(f"wait {seconds}")
        self.seconds = seconds


FakeFloodWait.__name__ = "FloodWaitError"


@pytest.mark.asyncio
async def test_retries_after_flood_wait():
    sleeps: list[float] = []
    calls = {"n": 0}

    async def sleeper(delay: float):
        sleeps.append(delay)

    async def flaky():
        calls["n"] += 1
        if calls["n"] < 3:
            raise FakeFloodWait(2)
        return "ok"

    result = await call_with_flood_wait(flaky, sleeper=sleeper, extra_sleep=0.5, retries=5)
    assert result == "ok"
    assert calls["n"] == 3
    assert sleeps == [2.5, 2.5]


@pytest.mark.asyncio
async def test_non_flood_errors_propagate():
    async def boom():
        raise RuntimeError("nope")

    with pytest.raises(RuntimeError, match="nope"):
        await call_with_flood_wait(boom, retries=3)


@pytest.mark.asyncio
async def test_gives_up_after_retries():
    async def always():
        raise FakeFloodWait(1)

    async def sleeper(_delay: float):
        return None

    with pytest.raises(FakeFloodWait):
        await call_with_flood_wait(always, sleeper=sleeper, retries=2, extra_sleep=0)


def test_flood_seconds_reads_attribute():
    assert flood_seconds(FakeFloodWait(7)) == 7.0
    assert flood_seconds(RuntimeError("x")) is None


@pytest.mark.asyncio
async def test_paced_map_runs_all_items():
    seen = []

    async def worker(item):
        seen.append(item)
        return item * 2

    async def sleeper(_delay: float):
        return None

    out = await paced_map([1, 2, 3], worker, delay=0.1, sleeper=sleeper)
    assert out == [2, 4, 6]
    assert seen == [1, 2, 3]


@pytest.mark.asyncio
async def test_real_telethon_floodwait_if_available():
    errors = pytest.importorskip("telethon.errors")
    FloodWaitError = errors.FloodWaitError
    sleeps = []

    async def sleeper(delay: float):
        sleeps.append(delay)

    state = {"n": 0}

    async def flaky():
        state["n"] += 1
        if state["n"] == 1:
            raise FloodWaitError(request=None, capture=3)
        return 42

    try:
        result = await call_with_flood_wait(flaky, sleeper=sleeper, extra_sleep=0, retries=3)
    except TypeError:
        pytest.skip("FloodWaitError constructor differs in this Telethon version")
        return
    assert result == 42
    assert sleeps == [3.0]
