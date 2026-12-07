"""Bounded property tests for identifier, merge, and verification invariants."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from hypothesis import given
from hypothesis import settings as hypothesis_settings
from hypothesis import strategies as st

from src.tools.firewall_policies import _resolve_policy_network_ids
from src.tools.mdns_proxy import _public_mdns_state
from src.tools.port_profiles import set_device_port_native_network
from src.utils.access_points import ap_connection_state, resolve_ap_macs
from src.utils.exceptions import ValidationError
from src.utils.network_ids import network_id_map_from_records
from src.utils.verify import poll_until


@hypothesis_settings(max_examples=30, deadline=None)
@given(
    suffix=st.integers(min_value=0, max_value=255),
    use_name=st.booleans(),
    duplicate=st.booleans(),
)
def test_ap_resolution_normalizes_mac_and_deduplicates_selectors(
    suffix: int, use_name: bool, duplicate: bool
) -> None:
    mac = f"00:00:5e:00:53:{suffix:02x}"
    device = {"type": "ugw", "mac": mac, "name": "Gateway AP"}
    client = SimpleNamespace(
        settings=SimpleNamespace(get_v2_api_path=lambda site: f"/v2/{site}"),
        _site_uuid_to_name={},
        get=AsyncMock(return_value=[{"attr_hidden_id": "default", "device_macs": [mac]}]),
    )
    selector = "Gateway AP" if use_name else mac.upper()
    selectors = ["Gateway AP", mac.upper()] if duplicate else [selector]

    result = asyncio.run(resolve_ap_macs(client, "default", selectors, devices=[device]))

    assert result == [mac]


@hypothesis_settings(max_examples=14, deadline=None)
@given(state=st.sampled_from([0, 1, 2, 4, 5, 6, 7]))
def test_device_state_codes_have_distinct_ap_connection_names(state: int) -> None:
    expected = {
        0: "disconnected",
        1: "connected",
        2: "pending",
        4: "upgrading",
        5: "provisioning",
        6: "heartbeat missed",
        7: "adopting",
    }
    assert ap_connection_state({"state": state}) == expected[state]


@hypothesis_settings(max_examples=40, deadline=None)
@given(
    internal_number=st.integers(min_value=0, max_value=100_000),
    external_number=st.integers(min_value=0, max_value=100_000),
)
def test_network_id_forms_round_trip_to_internal_and_unknown_ids_fail(
    internal_number: int, external_number: int
) -> None:
    internal = f"internal-{internal_number}"
    external = f"external-{external_number}"
    mapping = network_id_map_from_records([{"_id": internal, "external_id": external}])

    assert mapping[internal] == internal
    assert mapping[external] == internal
    assert _resolve_policy_network_ids([internal, external], mapping, "default") == [
        internal,
        internal,
    ]
    try:
        _resolve_policy_network_ids(["unknown-network"], mapping, "default")
    except ValidationError:
        pass
    else:
        raise AssertionError("unknown network IDs must always be rejected")


@hypothesis_settings(max_examples=30, deadline=None)
@given(
    attempts=st.integers(min_value=1, max_value=8),
    match_after=st.integers(min_value=1, max_value=10),
)
def test_polling_succeeds_only_after_matching_state_with_bounded_attempts(
    attempts: int, match_after: int
) -> None:
    reads = 0
    delays: list[float] = []

    async def read_and_check() -> tuple[bool, int]:
        nonlocal reads
        reads += 1
        return reads >= match_after, reads

    async def no_sleep(delay: float) -> None:
        delays.append(delay)

    consistent, observed = asyncio.run(
        poll_until(read_and_check, attempts=attempts, delay=1.75, sleep=no_sleep)
    )

    expected_reads = min(attempts, match_after)
    assert consistent is (match_after <= attempts)
    assert observed == expected_reads
    assert reads == expected_reads
    assert delays == [1.75] * (expected_reads - 1)


@hypothesis_settings(max_examples=25, deadline=None)
@given(
    target_idx=st.integers(min_value=1, max_value=32),
    poe=st.sampled_from(["auto", "off", "pasv24"]),
    port_name=st.text(min_size=0, max_size=12),
)
def test_port_native_network_plan_changes_only_the_target_port(
    target_idx: int, poe: str, port_name: str
) -> None:
    other_idx = target_idx + 1
    existing = [
        {"port_idx": target_idx, "portconf_id": "old-profile", "name": port_name, "poe_mode": poe},
        {"port_idx": other_idx, "portconf_id": "other-profile", "poe_mode": "off"},
    ]
    device = {"data": [{"_id": "device-1", "port_overrides": existing}]}
    profiles = {
        "data": [
            {
                "_id": "old-profile",
                "name": "Old Profile",
                "native_networkconf_id": "network-old",
                "tagged_vlan_mgmt": "block_all",
                "tagged_networkconf_ids": [],
            },
            {
                "_id": "target-profile",
                "name": "Target Profile",
                "native_networkconf_id": "network-target",
                "tagged_vlan_mgmt": "block_all",
                "tagged_networkconf_ids": [],
            },
        ]
    }
    client = AsyncMock()
    client.authenticate = AsyncMock()
    client.get = AsyncMock(side_effect=[device, profiles])
    client.__aenter__ = AsyncMock(return_value=client)
    client.__aexit__ = AsyncMock(return_value=False)
    settings = SimpleNamespace(log_level="INFO")

    with patch("src.tools.port_profiles.UniFiClient", return_value=client):
        plan = asyncio.run(
            set_device_port_native_network(
                "default",
                "device-1",
                target_idx,
                "network-target",
                settings,
                confirm=True,
                dry_run=True,
            )
        )

    expected = [dict(item) for item in existing]
    expected[0]["portconf_id"] = "target-profile"
    assert plan["port_overrides"] == expected
    assert plan["port_overrides"][1] == existing[1]
    client.put.assert_not_awaited()


@hypothesis_settings(max_examples=35, deadline=None)
@given(
    flags=st.lists(st.booleans(), min_size=1, max_size=6),
    wire_ids=st.lists(st.text(min_size=1, max_size=10), max_size=6),
)
def test_mdns_unknown_wire_state_remains_unknown_without_raising(
    flags: list[bool], wire_ids: list[str]
) -> None:
    networks = [
        {"_id": f"network-{index}", "mdns_enabled": value} for index, value in enumerate(flags)
    ]
    state = _public_mdns_state(
        {
            "mode": "unrecognized",
            "enabled_for": "unrecognized",
            "enabled_for_network_ids": wire_ids,
        },
        networks,
        {},
    )

    assert state["mode"] == "unknown"
    assert state["settings"]["enabled_for_network_ids"] == wire_ids
