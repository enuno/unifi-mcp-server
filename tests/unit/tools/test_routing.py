"""Local routing contracts (#421), using mocked controller responses."""

from unittest.mock import AsyncMock, call, patch

import pytest

from src.config import APIType, Settings
from src.tools import routing as r
from src.utils.exceptions import (
    APIError,
    AuthenticationError,
    NetworkError,
    ResourceNotFoundError,
    ValidationError,
)

RID = "a" * 24
BASE = "/proxy/network/api/s/default/"
REST = BASE + "rest/routing"
ROW = {
    "_id": RID,
    "name": "VPN",
    "type": "static-route",
    "enabled": True,
    "static-route_network": "10.2.0.0/16",
    "static-route_type": "nexthop-route",
    "static-route_nexthop": "192.0.2.1",
    "static-route_distance": "10",
}
CREATE = {"name": "VPN", "destination": "10.2.0.0/16", "next_hop": "192.0.2.1", "distance": 10}


@pytest.fixture
def local():
    settings = Settings(UNIFI_API_TYPE="local", UNIFI_LOCAL_HOST="gateway.test", UNIFI_API_KEY=RID)
    with patch.object(r, "UniFiClient") as ctor:
        c = AsyncMock()
        c._site_uuid_to_name = {"uuid": "default"}
        ctor.return_value.__aenter__.return_value = c
        ctor.return_value.__aexit__.return_value = False
        yield settings, c, ctor


async def test_static(local):
    s, c, _ = local
    c.get.return_value = {"data": [{"type": "other"}, {**ROW, "secret": RID}]}
    assert await r.list_static_routes("uuid", s) == [
        {"id": RID, "enabled": True, "route_type": "nexthop-route", "interface": None, **CREATE}
    ]
    c.get.assert_awaited_once_with(REST)


@pytest.mark.parametrize("value", [{}, [None], [{"name": "no type"}], [{"type": "static-route"}]])
async def test_unexpected_static(local, value):
    s, c, _ = local
    c.get.return_value = value
    with pytest.raises(APIError):
        await r.list_static_routes("uuid", s)


async def test_active(local):
    s, c, _ = local
    c.get.return_value = {
        "data": [
            {
                "pfx": "::/0",
                "nh": [{"via": "fe80::1", "intf": "wan0"}, {"intf": "wan1"}],
                "metric": 0,
                "origin": "BGP",
                "table": 42,
            }
        ]
    }
    rows = await r.get_routing_table("uuid", s)
    c.get.assert_awaited_once_with(BASE + "stat/routing")
    assert len(rows) == 2 and rows[0]["metric"] == 0 and rows[0]["next_hop"] == "fe80::1"
    assert rows[1]["table"] == 42 and rows[1]["interface"] == "wan1" and rows[1]["origin"] == "BGP"


@pytest.mark.parametrize(
    "legacy",
    [
        [],
        ResourceNotFoundError("resource", "stat/routing"),
        {"meta": {"rc": "error", "msg": "api.err.NotFound"}},
    ],
)
async def test_v2(local, legacy):
    s, c, _ = local
    c.get.side_effect = [
        legacy,
        {
            "items": [
                {
                    "destination": "192.0.2.0/24",
                    "origin": "Kernel",
                    "distance": 5,
                    "nexthops": [{"in_use": False}, {"interface": "LAN", "in_use": True}],
                },
                {"destination": "::/0", "type": "blackhole"},
            ],
            "truncated": False,
        },
    ]
    rows = await r.get_routing_table("uuid", s)
    assert c.get.await_args.args[0] == "/proxy/network/v2/api/site/default/routes"
    assert (
        len(rows) == 2
        and rows[0]["interface"] == "LAN"
        and rows[0]["metric"] is None
        and rows[0]["distance"] == 5
    )
    assert rows[1]["route_type"] == "blackhole" and rows[1]["prefix"] == "::/0"


@pytest.mark.parametrize(
    "bad",
    [
        {},
        {"items": [], "truncated": True},
        [{"name": "wrong"}],
        [{"pfx": "::/0", "nh": [None]}],
        AuthenticationError("secret"),
    ],
)
async def test_no_false_empty(local, bad):
    s, c, _ = local
    c.get.side_effect = [ResourceNotFoundError("resource", "stat/routing"), bad]
    with pytest.raises((APIError, AuthenticationError)) as err:
        await r.get_routing_table("uuid", s)
    assert "secret" not in str(err.value)


@pytest.mark.parametrize(
    "op,params",
    [
        ("create", CREATE),
        ("update", {"route_id": RID, "enabled": False}),
        ("delete", {"route_id": RID}),
    ],
)
async def test_guards(local, op, params):
    s, c, ctor = local
    fn = getattr(r, op + "_static_route")
    with pytest.raises(ValidationError):
        await fn(site_id="uuid", settings=s, confirm="false", **params)
    with pytest.raises(ValidationError):
        await fn(site_id="uuid", settings=s, confirm=True, dry_run="typo", **params)
    result = await fn(site_id="uuid", settings=s, dry_run="true", **params)
    assert result["dry_run"] and result["site_id"] == "uuid"
    ctor.assert_not_called()


async def test_create(local):
    s, c, _ = local
    c.post.return_value = {"data": [ROW]}
    c.get.return_value = [{**ROW, "gateway_type": "default"}]
    result = await r.create_static_route(site_id="uuid", settings=s, confirm=True, **CREATE)
    assert result["id"] == RID and result["gateway_type"] == "default"
    c.get.assert_awaited_once_with(REST + "/" + RID)
    c.post.assert_awaited_once_with(
        REST, {**{k: v for k, v in ROW.items() if k != "_id"}, "static-route_distance": 10}
    )


@pytest.mark.parametrize(
    "bad",
    [
        {"name": " "},
        {"distance": 0},
        {"distance": 256},
        {"distance": True},
        {"next_hop": "::1"},
        {"next_hop": "127.1.2.3"},
        {"next_hop": "255.255.255.255"},
        {"next_hop": "224.0.0.1"},
        {"next_hop": "0.0.0.0"},
        {"destination": "2001:db8::/48", "next_hop": "::1"},
        {"destination": "2001:db8::/48", "next_hop": "fe80::1%eth0"},
        {"destination": "2001:db8::/48", "next_hop": "ff02::1"},
        {"destination": "2001:db8::/48", "next_hop": "::"},
        {"destination": "10.0.0.0/255.255.255.0"},
        {"destination": "2001:db8::/48", "next_hop": "::ffff:127.0.0.1"},
        {"destination": "0.0.0.0/0"},
        {"destination": "bad"},
        {"destination": "10.0.0.1/16"},
        {"destination": "10.0.0.1"},
        {"next_hop": None},
        {"route_type": "blackhole"},
        {"interface": "../LAN"},
        {"enabled": "false"},
        {"route_type": "bad"},
    ],
)
async def test_bad_create(local, bad):
    s, c, ctor = local
    with pytest.raises(ValidationError):
        await r.create_static_route(site_id="uuid", settings=s, confirm=True, **(CREATE | bad))
    ctor.assert_not_called()


@pytest.mark.parametrize("response", [[], [{"_id": "../routing"}], [ROW, ROW]])
async def test_invalid_create_id_never_used_in_path(local, response):
    s, c, _ = local
    c.post.return_value = response
    with pytest.raises(APIError, match="List static routes before retrying"):
        await r.create_static_route(site_id="uuid", settings=s, confirm=True, **CREATE)
    c.get.assert_not_called()


@pytest.mark.parametrize(
    "bad",
    [
        {"_id": "b" * 24},
        {"enabled": 1},
        {"static-route_distance": True},
        {"name": "old"},
        {"static-route_interface": "WAN"},
        {"static-route_interface": False},
    ],
)
async def test_create_does_not_trust_echo(local, bad):
    s, c, _ = local
    echo = {**ROW, "static-route_distance": 1}
    c.post.return_value = [echo]
    c.get.return_value = [echo | bad]
    with pytest.raises(APIError, match="List static routes before retrying"):
        await r.create_static_route(
            site_id="uuid", settings=s, confirm=True, **(CREATE | {"distance": 1})
        )
    c.get.assert_awaited_once_with(REST + "/" + RID)


@pytest.mark.parametrize(
    "bad",
    [
        {"enabled": True},
        {"enabled": 0},
        {"_id": "b" * 24},
        {"static-route_type": "bad"},
        {"static-route_nexthop": ""},
        {"static-route_type": "blackhole", "static-route_nexthop": ""},
    ],
)
async def test_update_does_not_trust_echo(local, bad):
    s, c, _ = local
    echo = dict(ROW, enabled=False)
    c.put.return_value = [echo]
    c.get.side_effect = [[ROW], [echo | bad]]
    with pytest.raises(APIError, match="List static routes before retrying"):
        await r.update_static_route("uuid", RID, s, enabled=False, confirm=True)
    assert c.get.await_args_list == [call(REST + "/" + RID)] * 2


async def test_update_rejects_retained_next_hop(local):
    s, c, _ = local
    stale = {**ROW, "static-route_type": "blackhole"}
    c.put.return_value = [{**stale, "static-route_nexthop": ""}]
    c.get.side_effect = [[ROW], [stale]]
    with pytest.raises(APIError, match="List static routes before retrying"):
        await r.update_static_route("uuid", RID, s, route_type="blackhole", confirm=True)
    c.put.assert_awaited_once_with(REST + "/" + RID, {**stale, "static-route_nexthop": ""})


async def test_update_and_delete(local):
    s, c, _ = local
    c.get.side_effect = [[ROW], [dict(ROW, enabled=False)]]
    c.put.return_value = {"data": [dict(ROW, enabled=False)]}
    assert (await r.update_static_route("uuid", RID, s, enabled=False, confirm=True))[
        "enabled"
    ] is False
    c.put.assert_awaited_once_with(REST + "/" + RID, dict(ROW, enabled=False))
    c.delete.return_value = {"data": []}
    c.get.side_effect = [[ROW], []]
    assert (await r.delete_static_route("uuid", RID, s, confirm=True))["deleted"] == RID
    c.delete.assert_awaited_once_with(REST + "/" + RID)


@pytest.mark.parametrize(
    "row",
    [
        dict(ROW, type="other"),
        dict(ROW, _id="b" * 24),
        dict(ROW, attr_no_delete=True, attr_no_edit=True),
    ],
)
async def test_protected(local, row):
    s, c, _ = local
    c.get.return_value = [row]
    for op, params in [(r.delete_static_route, {}), (r.update_static_route, {"enabled": True})]:
        with pytest.raises((APIError, ValidationError)):
            await op("uuid", RID, s, confirm=True, **params)
    c.delete.assert_not_called()
    c.put.assert_not_called()


async def test_local_only_and_invalid_id(local):
    s, c, ctor = local
    with pytest.raises(ValidationError):
        await r.list_static_routes("uuid", s.model_copy(update={"api_type": APIType.CLOUD_V1}))
    with pytest.raises(ValidationError):
        await r.delete_static_route("uuid", "../routing", s, confirm=True)
    with pytest.raises(ValidationError):
        await r.update_static_route("uuid", RID, s, dry_run=True)
    with pytest.raises(ValidationError):
        await r.update_static_route(
            "uuid", RID, s, dry_run=True, interface="WAN", next_hop="192.0.2.1"
        )
    ctor.assert_not_called()


async def test_route_modes(local):
    s, c, ctor = local
    plan = await r.create_static_route(
        "uuid",
        "LAN",
        "2001:db8::/48",
        s,
        route_type="interface-route",
        interface="WAN2",
        dry_run=True,
    )
    assert plan["create"]["static-route_interface"] == "WAN2"
    ctl = await r.create_static_route(
        "uuid", "Drop", "192.0.2.0/24", s, route_type="blackhole", dry_run=True
    )
    assert "static-route_nexthop" not in ctl["create"]
    ctor.assert_not_called()
    before = {
        **ROW,
        "gateway_type": "default",
        "site_id": "site",
        "future_field": 42,
        "static-route_distance": 10,
    }
    after = {
        **before,
        "static-route_type": "interface-route",
        "static-route_interface": "WAN2",
        "static-route_nexthop": "",
    }
    c.get.side_effect = [[before], [after]]
    c.put.return_value = {}
    result = await r.update_static_route(
        "uuid", RID, s, route_type="interface-route", interface="WAN2", confirm=True
    )
    assert result["gateway_type"] == "default" and result["interface"] == "WAN2"
    c.put.assert_awaited_once_with(REST + "/" + RID, after)


async def test_verify_failures(local):
    s, c, _ = local
    c.get.return_value = [ROW]
    c.put.return_value = {"data": [ROW]}
    with pytest.raises(APIError):
        await r.update_static_route("uuid", RID, s, enabled=False, confirm=True)
    with pytest.raises(APIError):
        await r.delete_static_route("uuid", RID, s, confirm=True)
    c.put.return_value = [dict(ROW, enabled=False)]
    c.get.side_effect = [[ROW], [dict(ROW, enabled=False)]]
    result = await r.update_static_route("uuid", RID, s, enabled=False, confirm=True)
    assert result["enabled"] is False


async def test_bad_new_target_before_write(local):
    s, c, _ = local
    c.get.return_value = [ROW]
    with pytest.raises(ValidationError):
        await r.update_static_route("uuid", RID, s, destination="2001:db8::/48", confirm=True)
    c.put.assert_not_called()


async def test_reject_failed_controller_envelope(local):
    s, c, _ = local
    c.get.return_value = {"meta": {"rc": "error"}, "data": []}
    with pytest.raises(APIError):
        await r.list_static_routes("uuid", s)


async def test_static_only_doc():
    from src.tools.qos import list_traffic_routes

    assert "does not include static routes" in list_traffic_routes.__doc__.lower()


async def test_create_timeout_does_not_replay_post():
    import httpx

    s = Settings(
        UNIFI_API_TYPE="local", UNIFI_LOCAL_HOST="gateway.test", UNIFI_API_KEY=RID
    ).model_copy(update={"max_retries": 1})
    dispatched = []

    async def send(client, request, **kwargs):
        dispatched.append((request.method, request.url.path))
        raise httpx.ReadTimeout("response lost", request=request)

    with (
        patch.object(r.UniFiClient, "authenticate", new_callable=AsyncMock),
        patch.object(httpx.AsyncClient, "send", send),
        pytest.raises(APIError, match="List static routes before retrying"),
    ):
        await r.create_static_route(site_id="default", settings=s, confirm=True, **CREATE)
    assert dispatched == [("POST", REST)]
    assert s.max_retries == 1


async def test_real_client_preserves_routing_error():
    import httpx

    s = Settings(UNIFI_API_TYPE="local", UNIFI_LOCAL_HOST="gateway.test", UNIFI_API_KEY=RID)

    async def send(client, request, **kwargs):
        assert request.url.path == REST
        return httpx.Response(200, json={"meta": {"rc": "error"}, "data": []}, request=request)

    with (
        patch.object(r.UniFiClient, "authenticate", new_callable=AsyncMock),
        patch.object(httpx.AsyncClient, "send", send),
    ):
        with pytest.raises(APIError):
            await r.list_static_routes("default", s)


async def test_missing_hops(local):
    s, c, _ = local
    c.get.return_value = [
        {"pfx": "::/0", "nh": None},
        {"pfx": "10.0.0.0/8", "nh": {}, "nexthops": [{"via": "192.0.2.1"}]},
        {"pfx": "192.0.2.0/24", "nh": None, "intf": "lan"},
    ]
    rows = await r.get_routing_table("uuid", s)
    assert [(row["next_hop"], row["interface"]) for row in rows] == [
        (None, None),
        ("192.0.2.1", None),
        (None, "lan"),
    ]


@pytest.mark.parametrize(
    "denial",
    [AuthenticationError("denied"), {"meta": {"rc": "error", "msg": "api.err.LoginRequired"}}],
)
async def test_legacy_auth_stops_lookup(local, denial):
    s, c, _ = local
    c.get.side_effect = [denial]
    with pytest.raises(AuthenticationError):
        await r.get_routing_table("uuid", s)
    c.get.assert_awaited_once_with(BASE + "stat/routing")


@pytest.mark.parametrize(
    "blocked",
    [
        AuthenticationError("denied"),
        ResourceNotFoundError("resource", "routes"),
        {"meta": {"rc": "error", "msg": "api.err.NotFound"}},
    ],
)
async def test_empty_legacy_survives_blocked_v2(local, blocked):
    s, c, _ = local
    c.get.side_effect = [[], blocked]
    assert await r.get_routing_table("uuid", s) == []


@pytest.mark.parametrize(
    "op,params,method",
    [
        ("create", CREATE, "post"),
        ("update", {"route_id": RID, "distance": 1}, "put"),
        ("delete", {"route_id": RID}, "delete"),
    ],
)
async def test_definite_rejection(local, op, params, method):
    s, c, _ = local
    c.get.return_value = [ROW]
    getattr(c, method).return_value = {
        "meta": {"rc": "error", "msg": "api.err.InvalidRoute"},
        "data": [],
    }
    with pytest.raises(APIError, match="api.err.InvalidRoute"):
        await getattr(r, op + "_static_route")(site_id="uuid", settings=s, confirm=True, **params)


@pytest.mark.parametrize("failure", [NetworkError("lost"), ResourceNotFoundError("route", RID)])
async def test_delete_reconciles_once(local, failure):
    s, c, ctor = local
    c.get.side_effect = [[ROW], [{"type": "other"}]]
    c.delete.side_effect = failure
    assert await r.delete_static_route("uuid", RID, s, confirm=True) == {"deleted": RID}
    assert ctor.call_args.args[0].max_retries == 0
    c.delete.assert_awaited_once_with(REST + "/" + RID)


async def test_route_card_previews(local):
    import json
    from pathlib import Path

    s, _, ctor = local
    card = json.loads((Path(__file__).resolve().parents[3] / "agent-card.json").read_text())
    examples = {
        skill["examples"][0]["tool"]: skill["examples"][0]["arguments"]
        for skill in card["skills"]
        if skill.get("examples")
    }
    for op in ("create_static_route", "update_static_route", "delete_static_route"):
        args = examples[op]
        assert args["dry_run"] and not args["confirm"]
        result = await getattr(r, op)(settings=s, **args)
        if op == "update_static_route":
            assert result["changes"] == {"static-route_distance": 10}
    ctor.assert_not_called()


async def test_missing_endpoints_do_not_mean_empty(local):
    s, c, _ = local
    c.get.side_effect = ResourceNotFoundError("resource", "routes")
    with pytest.raises(APIError, match="unavailable"):
        await r.get_routing_table("uuid", s)


@pytest.mark.parametrize("row", [{}, {"type": "static-route"}, dict(ROW, _id=None)])
async def test_lost_delete_requires_identifiable_routes(local, row):
    s, c, _ = local
    c.get.side_effect = [[ROW], [row]]
    c.delete.side_effect = NetworkError("response lost")
    with pytest.raises(APIError, match="Could not verify deletion"):
        await r.delete_static_route("uuid", RID, s, confirm=True)
    c.delete.assert_awaited_once_with(REST + "/" + RID)


async def test_delete_disconnect_reconciles_without_replay():
    import httpx

    s = Settings(UNIFI_API_TYPE="local", UNIFI_LOCAL_HOST="gateway.test", UNIFI_API_KEY=RID)
    calls = []

    async def send(client, request, **kwargs):
        calls.append((request.method, request.url.path))
        if request.method == "DELETE":
            raise httpx.RemoteProtocolError("disconnected", request=request)
        data = [] if request.url.path == REST else [ROW]
        return httpx.Response(200, json={"data": data}, request=request)

    with (
        patch.object(r.UniFiClient, "authenticate", new_callable=AsyncMock),
        patch.object(httpx.AsyncClient, "send", send),
    ):
        assert await r.delete_static_route("default", RID, s, confirm=True) == {"deleted": RID}
    path = REST + "/" + RID
    assert calls == [("GET", path), ("DELETE", path), ("GET", REST)]


async def test_unconfirmed_delete(local):
    s, c, _ = local
    c.get.side_effect = [[ROW], NetworkError("lost")]
    with pytest.raises(APIError, match="Could not verify deletion"):
        await r.delete_static_route("uuid", RID, s, confirm=True)


async def test_readback_rejection_is_not_write_rejection(local):
    s, c, _ = local
    c.post.return_value = [ROW]
    c.get.return_value = {"meta": {"rc": "error", "msg": "api.err.Invalid"}}
    with pytest.raises(APIError, match="creation unconfirmed"):
        await r.create_static_route(site_id="uuid", settings=s, confirm=True, **CREATE)


@pytest.mark.parametrize("status,expected", [(400, "rejected"), (503, "unconfirmed")])
async def test_http_errors(local, status, expected):
    s, c, _ = local
    c.post.side_effect = APIError("secret", status_code=status)
    with pytest.raises(APIError, match=expected) as error:
        await r.create_static_route(site_id="uuid", settings=s, confirm=True, **CREATE)
    assert "secret" not in str(error.value)
