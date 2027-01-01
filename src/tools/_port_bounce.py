"""Legacy controller reads for a switch port bounce."""

import asyncio
import json
from typing import Any

import anyio

from ..api import UniFiClient
from ..utils import (
    APIError,
    AuthenticationError,
    NetworkError,
    ResourceNotFoundError,
    ValidationError,
    validate_mac_address,
)
from ..utils.device_lookup import find_device
from ..utils.validators import validate_object_id
from ..utils.verify import poll_until

Record = dict[str, Any]


async def _rows(client: UniFiClient, path: str) -> list[Record]:
    response = await client.get(path)
    meta = response.get("meta", {}) if isinstance(response, dict) else {}
    rows = response.get("data") if isinstance(response, dict) else response
    if (
        (isinstance(response, dict) and response.get("truncated"))
        or meta.get("truncated")
        or not isinstance(rows, list)
        or not all(isinstance(row, dict) for row in rows)
        or meta.get("rc", "ok") != "ok"
        or int(meta.get("count", len(rows))) > len(rows)
    ):
        raise ValidationError("Incomplete controller response; cannot safely bounce port")
    return rows


def _check_edge(switch: Record, devices: list[Record], port: Record, macs: list[str]) -> None:
    idx = port["port_idx"]
    if switch.get("type") != "usw" or switch.get("state") != 1:
        raise ValidationError("Expected an online UniFi switch")
    uplink = switch.get("uplink") or {}
    if port.get("is_uplink") or str(uplink.get("port_idx")) == str(idx):
        raise ValidationError("Refusing to bounce an uplink")
    if port.get("is_uplink") is not False and not uplink.get("port_idx"):
        raise ValidationError("Cannot exclude an uplink")
    overrides = _overrides(switch)
    for row in (port, overrides.get(idx, {})):
        if row.get("forward") == "disabled" or row.get("enabled") is False:
            raise ValidationError("Port is already disabled")
    groups = switch.get("link_aggregation_groups") or []
    for row in [*switch["port_table"], *overrides.values(), *groups]:
        start = row.get("port_idx")
        members = row.get("aggregate_members") or []
        if (
            str(idx) in map(str, members)
            or (
                start == idx
                and (
                    row.get("op_mode") == "aggregate"
                    or row.get("lag_member")
                    or row.get("aggregated_by")
                    or row.get("lag_idx")
                    or members
                )
            )
            or (
                start is not None
                and row.get("aggregate_num_ports")
                and start <= idx < start + row["aggregate_num_ports"]
            )
        ):
            raise ValidationError("Refusing to bounce an aggregation member")
    if any(str(d.get("port_idx")) == str(idx) for d in switch.get("downlink_table") or []):
        raise ValidationError("Port has a downstream UniFi device")
    for device in devices:
        remote = device.get("uplink") or {}
        parents = (remote.get("uplink_mac"), device.get("uplink_mac"))
        remote_ports = (remote.get("uplink_remote_port"), device.get("uplink_remote_port"))
        if (
            str(idx) in map(str, remote_ports)
            and any(
                validate_mac_address(p) == validate_mac_address(switch["mac"]) for p in parents if p
            )
        ) or (device.get("mac") and validate_mac_address(device["mac"]) in macs):
            raise ValidationError("Port has a downstream UniFi device")


def _unique_switch(devices: list[Record], device_id: str) -> Record:
    switch = find_device(devices, device_id)
    if not switch:
        raise ResourceNotFoundError("device", device_id)
    validate_object_id(switch.get("_id", ""))
    identifiers = (device_id, switch["_id"], switch["mac"])
    if sum(any(find_device([row], key) for key in identifiers) for row in devices) != 1:
        raise ValidationError("Ambiguous switch identity")
    return switch


async def _inspect_port(
    client: UniFiClient, site: str, device_id: str, idx: int
) -> tuple[Record, Record]:
    clients = await _rows(client, f"/ea/sites/{site}/stat/sta")
    devices = await _rows(client, f"/ea/sites/{site}/stat/device")
    switch = _unique_switch(devices, device_id)
    ports = _index_ports(switch, "port_table")
    if idx not in ports:
        raise ValidationError("Expected one matching switch port")
    port = ports[idx]
    mac = validate_mac_address(switch["mac"])
    macs = sorted(
        {
            validate_mac_address(c["mac"])
            for c in clients
            if str(c.get("sw_port")) == str(idx)
            and c.get("sw_mac")
            and validate_mac_address(c["sw_mac"]) == mac
        }
    )
    _check_edge(switch, devices, port, macs)
    return switch, {
        "port_idx": idx,
        "up": port.get("up"),
        "connected_macs": macs,
        "warnings": (
            ["Multiple MAC addresses; this may be a trunk or hypervisor."] if len(macs) > 1 else []
        ),
    }


def _index_ports(switch: Record, field: str) -> dict[int, Record]:
    # Validate before matching: True == 1, and a string index could hide an uplink.
    rows = switch.get(field)
    if not isinstance(rows, list) or any(
        not isinstance(r, dict) or type(r.get("port_idx")) is not int for r in rows
    ):
        raise ValidationError(f"Missing or invalid {field}")
    indexed = {r["port_idx"]: r for r in rows}
    if len(indexed) != len(rows):
        raise ValidationError(f"Duplicate port indices in {field}")
    return indexed


def _overrides(switch: Record) -> dict[int, Record]:
    return _index_ports(switch, "port_overrides")


def _same(a: object, b: object) -> bool:
    # JSON equality must distinguish false from 0, even in nested vendor fields.
    return json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


class _Rejected(Exception):
    """An explicit controller refusal, not an ambiguous transport failure."""


def _disabled(target: Record | None) -> bool:
    return target is not None and (
        target.get("forward") == "disabled" or target.get("enabled") is False
    )


def _matches_disabled(target: Record | None, requested: Record) -> bool:
    """Only accept the requested configuration, allowing equivalent disable markers."""
    if target is None or not _disabled(target):
        return False
    actual = dict(target)
    expected = dict(requested)
    # Firmware can materialize the default profile and express disabled via
    # enabled=false instead of forward. A named profile change is not cosmetic.
    if "portconf_id" not in expected and actual.get("portconf_id") == "default":
        del actual["portconf_id"]
    for record in (actual, expected):
        record.pop("forward", None)
        record.pop("enabled", None)
    return _same(actual, expected)


def _restored(target: Record | None, saved: Record | None) -> bool:
    # An inherited port must go back to inheritance. Never accept a missing VLAN,
    # a different profile, or a port that is still administratively disabled.
    if saved is None or target is None:
        return target is saved
    if _disabled(target):
        return False
    # An implicit enabled port can come back with an explicit enabled=true.
    return _same({"enabled": True, **target}, {"enabled": True, **saved})


async def _apply_bounce(client: UniFiClient, switch: Record, plan: Record) -> Record:
    # Serialize this tool's bounces per switch, including restore. The legacy
    # array PUT has no compare-and-swap protection against external writers.
    key = (asyncio.get_running_loop(), validate_mac_address(switch["mac"]))
    if key in _active:
        raise ValidationError("Another bounce is already in progress on this switch")
    _active.add(key)
    try:
        return await _bounce(client, switch, plan)
    finally:
        _active.remove(key)


_active: set[tuple[asyncio.AbstractEventLoop, str]] = set()


async def _bounce(client: UniFiClient, switch: Record, plan: Record) -> Record:
    site, idx = plan["site_id"], plan["port_idx"]
    device_id = validate_object_id(switch["_id"])
    path = f"/ea/sites/{site}/rest/device/{device_id}"
    fresh, info = await _inspect_port(client, site, device_id, idx)
    if fresh["_id"] != switch["_id"] or fresh["mac"] != switch["mac"]:
        raise ValidationError("Switch identity changed before disable")
    plan = {**plan, **info}
    original = _overrides(fresh)
    saved = original.get(idx)
    disabled = {**(saved or {"port_idx": idx}), "forward": "disabled"}
    temporary = {**original, idx: disabled}

    async def read() -> dict[int, Record]:
        # Automatic client retries are off to prevent replaying a stale PUT.
        # A read is safe to retry once, particularly before the restore PUT.
        path = f"/ea/sites/{site}/stat/device"
        try:
            devices = await _rows(client, path)
        except NetworkError:
            devices = await _rows(client, path)
        current = _unique_switch(devices, device_id)
        if current["_id"] != switch["_id"] or current["mac"] != switch["mac"]:
            raise ValidationError("Cannot verify switch identity")
        return _overrides(current)

    async def write(records: dict[int, Record]) -> None:
        try:
            reply = await client.put(path, json_data={"port_overrides": list(records.values())})
        except AuthenticationError as exc:
            raise _Rejected("access denied") from exc
        except APIError as exc:
            # A disconnect can also arrive as an APIError without a status.
            if exc.status_code in {400, 401, 403, 404, 405, 409, 412, 422, 429}:
                raise _Rejected(f"HTTP {exc.status_code}") from exc
            raise
        if isinstance(reply, dict) and reply.get("meta", {}).get("rc") == "error":
            raise _Rejected("controller error response")

    async def target_changed() -> tuple[bool, dict[int, Record]]:
        # Only unchanged pre-disable snapshots are safe to retry. Once a
        # conflict is seen a later stale echo must not authorize restoration.
        snapshot = await read()
        return not _same(snapshot.get(idx), saved), snapshot

    async def restore() -> bool:
        # Never replay the pre-bounce array over edits made while the port was down.
        changed, current = await poll_until(target_changed)
        # Even the first read may include an intervening edit. Check against
        # our intent again here, including when the disable reply was lost.
        if not changed or not _matches_disabled(current.get(idx), disabled):
            return False
        if saved is None:
            del current[idx]
        else:
            current[idx] = saved
        try:
            await write(current)
        except (APIError, NetworkError):
            # A lost PUT response is inconclusive. Reconcile without replaying it.
            pass

        async def check_restored() -> tuple[bool, None]:
            return _restored((await read()).get(idx), saved), None

        verified, _ = await poll_until(check_restored)
        return verified

    completed = False
    restored = False
    conflict = False
    rejection = None
    restore_error = "Restoration unverified"
    try:
        await write(temporary)
        changed, current = await poll_until(target_changed)
        conflict = changed and not _matches_disabled(current.get(idx), disabled)
        if conflict:
            restore_error = "Conflicting port change detected; restore skipped"
        elif changed:
            await asyncio.sleep(plan["seconds"])
            completed = True
    except _Rejected as exc:
        rejection = str(exc)
    except Exception:
        # Even a timeout may have committed the disable. Always enter cleanup.
        completed = False
    finally:
        if rejection is None and not conflict:
            with anyio.CancelScope(shield=True):
                try:
                    restored = await restore()
                except _Rejected as exc:
                    restore_error = f"Restore rejected ({exc})"
                except Exception:
                    restored = False
    if rejection is not None:
        return {
            **plan,
            "success": False,
            "applied": False,
            "restored": True,
            "error": f"Disable rejected ({rejection}); no change applied.",
        }
    result = {**plan, "success": completed and restored, "restored": restored}
    if not restored:
        result.update(
            error=f"{restore_error}; port may still be disabled. Check manually before retrying.",
            saved_override=saved,
        )
    elif not completed:
        result.update(error="Bounce incomplete; original port override restored.")
    return result
