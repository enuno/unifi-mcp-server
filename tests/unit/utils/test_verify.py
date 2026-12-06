"""Tests for eventual-consistency verification polling."""

from unittest.mock import AsyncMock

import pytest

from src.utils.verify import poll_until


@pytest.mark.asyncio
async def test_poll_until_returns_immediately_when_consistent() -> None:
    check = AsyncMock(return_value=(True, {"state": "new"}))
    sleep = AsyncMock()

    consistent, observed = await poll_until(check, attempts=6, delay=2.5, sleep=sleep)

    assert consistent is True
    assert observed == {"state": "new"}
    check.assert_awaited_once()
    sleep.assert_not_awaited()


@pytest.mark.asyncio
async def test_poll_until_retries_mismatches_with_requested_delay() -> None:
    check = AsyncMock(side_effect=[(False, "old"), (False, "still-old"), (True, "new")])
    sleep = AsyncMock()

    consistent, observed = await poll_until(check, attempts=6, delay=2.5, sleep=sleep)

    assert consistent is True
    assert observed == "new"
    assert check.await_count == 3
    assert sleep.await_args_list[0].args == (2.5,)
    assert sleep.await_count == 2


@pytest.mark.asyncio
async def test_poll_until_returns_last_observation_after_all_attempts() -> None:
    check = AsyncMock(side_effect=[(False, 1), (False, 2), (False, 3)])
    sleep = AsyncMock()

    consistent, observed = await poll_until(check, attempts=3, delay=1.25, sleep=sleep)

    assert consistent is False
    assert observed == 3
    assert check.await_count == 3
    assert sleep.await_count == 2
    assert all(call.args == (1.25,) for call in sleep.await_args_list)


@pytest.mark.asyncio
async def test_poll_until_propagates_read_exceptions_without_retry() -> None:
    check = AsyncMock(side_effect=RuntimeError("read failed"))
    sleep = AsyncMock()

    with pytest.raises(RuntimeError, match="read failed"):
        await poll_until(check, attempts=6, delay=2.5, sleep=sleep)

    check.assert_awaited_once()
    sleep.assert_not_awaited()


@pytest.mark.asyncio
async def test_poll_until_rejects_non_positive_attempts() -> None:
    with pytest.raises(ValueError, match="attempts"):
        await poll_until(AsyncMock(return_value=(True, None)), attempts=0, delay=0)
