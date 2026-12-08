"""Helpers for checking writes against eventually consistent controller reads."""

import asyncio
from collections.abc import Awaitable, Callable
from typing import TypeVar

DEFAULT_ATTEMPTS = 6
DEFAULT_DELAY_SECONDS = 2.5

Observed = TypeVar("Observed")


async def poll_until(
    read_and_check: Callable[[], Awaitable[tuple[bool, Observed]]],
    *,
    attempts: int | None = None,
    delay: float | None = None,
    sleep: Callable[[float], Awaitable[None]] | None = None,
) -> tuple[bool, Observed]:
    """Poll a read/check callback until it matches or attempts are exhausted.

    Reads start immediately. Only a reported mismatch is retried; exceptions
    propagate to the caller. The return value contains the match flag and the
    last state observed, including after the final mismatch.
    """
    max_attempts = DEFAULT_ATTEMPTS if attempts is None else attempts
    retry_delay = DEFAULT_DELAY_SECONDS if delay is None else delay
    sleeper = asyncio.sleep if sleep is None else sleep
    if max_attempts < 1:
        raise ValueError("attempts must be at least one")

    observed: Observed
    for attempt in range(max_attempts):
        matches, observed = await read_and_check()
        if matches:
            return True, observed
        if attempt + 1 < max_attempts and retry_delay > 0:
            await sleeper(retry_delay)
    return False, observed
