from __future__ import annotations

import asyncio
import logging
from typing import Any, Awaitable, Callable, Optional, TypeVar

log = logging.getLogger("rhino.flood")

T = TypeVar("T")

DEFAULT_PACE = 0.6
DEFAULT_RETRIES = 6
DEFAULT_EXTRA = 1.0


def flood_seconds(exc: BaseException) -> Optional[float]:
    name = type(exc).__name__
    if name not in {"FloodWaitError", "FloodWait", "SlowModeWaitError", "SlowModeWait"}:
        if not hasattr(exc, "seconds") and not hasattr(exc, "value"):
            return None
        if "flood" not in name.lower() and "slowmode" not in name.lower() and "wait" not in name.lower():
            return None
    seconds = getattr(exc, "seconds", None)
    if seconds is None:
        seconds = getattr(exc, "value", None)
    if seconds is None:
        return None
    try:
        return float(seconds)
    except (TypeError, ValueError):
        return None


def is_flood_error(exc: BaseException) -> bool:
    return flood_seconds(exc) is not None


async def call_with_flood_wait(
    fn: Callable[..., Awaitable[T]],
    *args: Any,
    retries: int = DEFAULT_RETRIES,
    extra_sleep: float = DEFAULT_EXTRA,
    sleeper: Callable[[float], Awaitable[None]] = asyncio.sleep,
    on_wait: Optional[Callable[[float, int], None]] = None,
    **kwargs: Any,
) -> T:
    last: Optional[BaseException] = None
    attempts = max(1, retries)
    for attempt in range(1, attempts + 1):
        try:
            return await fn(*args, **kwargs)
        except Exception as exc:
            wait = flood_seconds(exc)
            if wait is None:
                raise
            last = exc
            delay = max(0.0, wait) + extra_sleep
            log.warning("FloodWait %.1fs (attempt %s/%s)", delay, attempt, attempts)
            if on_wait:
                on_wait(delay, attempt)
            if attempt >= attempts:
                break
            await sleeper(delay)
    assert last is not None
    raise last


async def pace(seconds: float = DEFAULT_PACE,
               sleeper: Callable[[float], Awaitable[None]] = asyncio.sleep) -> None:
    if seconds > 0:
        await sleeper(seconds)


async def paced_map(
    items,
    worker: Callable[[Any], Awaitable[Any]],
    *,
    delay: float = DEFAULT_PACE,
    sleeper: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> list[Any]:
    results = []
    first = True
    for item in items:
        if not first:
            await pace(delay, sleeper=sleeper)
        first = False

        async def _run(current=item):
            return await worker(current)

        results.append(await call_with_flood_wait(_run, sleeper=sleeper))
    return results
