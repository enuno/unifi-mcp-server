"""Protect list routes take no paging parameters, so the tools page the result.

The published Protect specs give these routes no query parameters and a bare
array response. Forwarding ``limit`` and ``offset`` returned every item on every
page.
"""

import importlib
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

ROUTES = [
    ("protect_alarm", "list_protect_arm_profiles"),
    ("protect_alarm_hubs", "list_protect_alarm_hubs"),
    ("protect_bridges", "list_protect_bridges"),
    ("protect_cameras", "list_protect_cameras"),
    ("protect_fobs", "list_protect_fobs"),
    ("protect_link_stations", "list_protect_link_stations"),
    ("protect_relays", "list_protect_relays"),
    ("protect_sirens", "list_protect_sirens"),
    ("protect_speakers", "list_protect_speakers"),
    ("protect_users", "list_protect_users"),
    ("protect_users", "list_protect_ulp_users"),
]


@pytest.mark.asyncio
@pytest.mark.parametrize(("module_name", "tool"), ROUTES)
@pytest.mark.parametrize(
    ("limit", "offset", "expected"),
    [(2, 0, ["id-0", "id-1"]), (2, 4, ["id-4"]), (2, 9, [])],
)
async def test_list_pages_the_bare_array(module_name, tool, limit, offset, expected):
    module = importlib.import_module(f"src.tools.{module_name}")
    items = [{"id": f"id-{n}", "name": f"Item {n}"} for n in range(5)]
    client = MagicMock(authenticate=AsyncMock(), get=AsyncMock(return_value=items))
    settings = MagicMock(log_level="INFO")
    with patch.object(module, "ProtectClient") as protect_client:
        protect_client.return_value.__aenter__ = AsyncMock(return_value=client)
        protect_client.return_value.__aexit__ = AsyncMock(return_value=None)
        result = await getattr(module, tool)(settings, limit=limit, offset=offset)

    assert [item["id"] for item in result["data"]] == expected
    assert result["count"] == len(expected)
    assert result["totalCount"] == 5
    assert "params" not in client.get.await_args.kwargs
