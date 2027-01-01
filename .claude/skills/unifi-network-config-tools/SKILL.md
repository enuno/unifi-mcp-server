---
name: unifi-network-config-tools
description: Use when adding, changing or testing a UniFi Network configuration MCP tool (networks, WiFi, WAN, DHCP, DNS, QoS, port profiles, switching, VPN) - covers URL spaces and site ID translation, read-modify-write updates, the write pattern, caching, test fixtures and firmware gotchas.
---

# UniFi Network Configuration Tools

These tools read and change network configuration on the local gateway. Most of them use the legacy Network API, and a few use the integration API. Read this before you change one. For the general add-a-tool workflow, see `unifi-mcp-tool-builder`.

## Module map

| Module | Tools | Examples |
|--------|-------|----------|
| `src/tools/networks.py` | 4 | `get_network_details`, `list_vlans`, `get_subnet_info` |
| `src/tools/network_config.py` | 3 | `create_network`, `update_network`, `delete_network` |
| `src/tools/mdns_proxy.py` | 1 | `get_mdns_proxy_settings` |
| `src/tools/wifi.py` | 6 | `list_wlans`, `list_ap_groups`, `update_wlan`, `get_wlan_statistics` |
| `src/tools/wans.py` | 6 | `list_wan_connections`, `create_dynamic_dns` |
| `src/tools/dhcp_reservations.py` | 5 | `create_dhcp_reservation`, `remove_dhcp_reservation` |
| `src/tools/dns_management.py` | 4 | `list_wan_dns`, `update_dns_filter` |
| `src/tools/routing.py` | 5 | `list_static_routes`, `get_routing_table`, `create_static_route`, `update_static_route`, `delete_static_route` |
| `src/tools/qos.py` | 3 | `list_traffic_routes`, `configure_smart_queue` |
| `src/tools/port_profiles.py` | 10 | `update_port_profile`, `set_device_port_overrides`, `set_device_port_native_network` |
| `src/tools/switching.py` | 6 | `list_switch_stacks`, `get_lag_details` (reads only) |
| `src/tools/vpn.py` | 2 | `list_vpn_tunnels`, `list_vpn_servers` |
| `src/tools/site_vpn.py` | 3 | `get_site_to_site_vpn`, `update_site_to_site_vpn` |

## Registration and modes

- Every public `async def` is a tool (`register_module_tools()` in `src/tool_registry.py`). `port_profiles.get_device_by_mac` is public, so it is a tool too. Name helpers with a leading `_`.
- The network configuration modules are in `_LOCAL_TOOL_MODULES` (`src/main.py`). None of them exists in cloud modes.
- Some tools also refuse non-local modes at run time with a `_ensure_local_api()` helper: DHCP, DNS, Dynamic DNS and traffic routes.
- `UNIFI_PROFILE` sets in `src/main.py`:

  | Profile | Modules |
  |---------|---------|
  | `network` | dhcp, dns, network_config, networks, routing, wans, wifi |
  | `devices` | port_profiles, switching |
  | `security` | site_vpn, vpn |
  | `system` | qos, routing |

  Add a new module to the right set.
- No module checks the Network version in code. When a feature needs Network 9.0+, say so in the tool docstring.

## URL spaces

| Space | How to build the path | Site ID |
|-------|-----------------------|---------|
| Legacy | Write `/ea/sites/{site_id}/<resource>`. `UniFiClient` rewrites it to `/proxy/network/api/s/{site_name}/<resource>` in local mode | UUID or name; the client maps a UUID to the site name |
| v2 | `settings.get_v2_api_path(site_id)` | the client maps a UUID to the site name |
| Integration | `settings.get_integration_path(f"sites/{site_id}/...")` | the client maps a name to the UUID; `client.resolve_site_id()` returns the UUID |

Legacy resources in use: `rest/networkconf`, `rest/wlanconf`, `rest/portconf`, `rest/user`, `rest/dynamicdns`, `get/setting/ips`. The client also rewrites `devices` to `stat/device` and `sta` to `stat/sta`.

Do not hardcode `/proxy/network/api/s/...`. The client passes such a path through unchanged, so a site UUID is never turned into a site name (see Known defects).

## Models

- Models: `src/models/network.py`, `src/models/wan.py`, `src/models/vpn.py`, `src/models/port_profile.py`, `src/models/switching.py`, `src/models/qos_profile.py`.
- Legacy records use `id` with `alias="_id"` and `populate_by_name=True`. Integration models use camelCase aliases.
- Only `WANConnection` and `TrafficRoute` set `extra="allow"`. The rest drop unknown keys.
- The legacy API calls the VLAN field `vlan`. `Network` aliases `vlan_id` to `vlan`, but `network_config` returns raw controller records, which contain `vlan`. The two modules return different shapes.

## Write tools

- Signature: `confirm: bool | str = False, dry_run: bool | str = False`. `test_every_mutating_tool_declares_dry_run` (`tests/unit/test_tool_registry.py`) requires `dry_run` on every write.
- Call `validate_confirmation(confirm, "<operation>", dry_run)` first. Return the dry run before you open a client.
- Do not add audit code; the registry wrapper audits every mutating call.

**Read-modify-write.** These tools GET the whole record, merge the changes and PUT the whole record back:

- `update_network`
- `update_wlan`
- `create_wlan` and `update_wlan` accept `ap_names_or_macs` to resolve exact AP names or case-insensitive MACs. AP resolution includes devices listed in the default All APs group, including gateways with built-in radios. Live verification confirmed GET `/v2/api/site/{site}/apgroups` returns a plain list, POST create accepts `{name, device_macs, for_wlanconf: true}` and returns a plain object with `_id`, PUT update accepts that body and returns the updated object, and DELETE returns HTTP 204 with an empty body. A deleted group can remain visible in list results for about a minute. Never modify groups with `attr_hidden_id`, `attr_no_delete=true`, or `for_wlanconf=false`.
- These AP-scoped WLAN writes update a linked, unshared, mutable tool-created group with the deterministic WLAN name in place. UI-created, shared, default, and protected groups are left untouched; the tool creates a new group and reports that action when necessary. Dry runs read and validate APs without writes. After a write, verification checks WLAN mode/group IDs and the case-insensitive AP member set (order and unrelated controller-added fields do not matter); rollback checks the same member set. If verification or the WLAN write fails, delete a newly created group or restore the previous members. A create response missing `_id` triggers a safe exact-name/member check before cleanup; ambiguous or protected matches are left for manual cleanup. Rollback treats DELETE 404 as already removed and does not wait for stale list entries to disappear.
- `update_port_profile`
- `update_integration_network_ipv6` (`src/tools/integration_api.py`, models in `src/models/network_ipv6.py`) uses the integration API, where PUT replaces the network and omitting `ipv6Configuration` disables IPv6. It builds the body from the raw GET record, refuses a record without `ipv4Configuration`, and takes `disable_ipv6` as the only way to remove IPv6. Checked against the 11.1.61 schema and mocks only, not on hardware.
- `bounce_device_port` (destructive; reads live topology even in preview, writes only the override array, and returns the saved target on unverified restoration)
- `set_device_port_overrides` (PUTs the whole device and verifies requested fields using `stat/device` read-back; mismatch means the write was applied and state was not rolled back)
- `set_device_port_native_network` (assigns one existing port profile, then reads the device and profile back)
- `update_site_to_site_vpn`

Rules for them:

- Optional update arguments must default to `None`. A default such as `False` overwrites the stored value on every update.
- Take a record from a list reply with `first_response_item()` (`src/utils/helpers.py`), never with `[0]`.
- The controller rewrites some fields on its own. `port_profiles` re-reads the record and reports the differences (`_stored_value_warnings`). Do the same when you add a read-modify-write tool.
- `set_device_port_overrides(merge=False)` replaces every override, and the `dns_filters` list in `update_dns_filter` replaces the whole list. Say so in the docstring of any argument that replaces a list.
- `get_device_port_overrides` joins each override to its existing profile and preserves raw override fields while adding profile name, native network, tagged VLAN, and excluded-network details.
- `set_device_port_native_network` only uses existing profiles with the requested native network, `tagged_vlan_mgmt="block_all"`, and no tagged networks. Multiple suitable profiles require an explicit `portconf_id`; no match fails with rejected profile details. The effective old profile comes from the override or the matching `port_table` entry. If it is unknown, has tagged network IDs, or its tagged mode is not `block_all`, the caller must explicitly set `allow_tagged_loss=True` (string booleans are coerced too). The plan and result include old/new profile summaries. It changes only one port and preserves the complete override list. After the expected `portconf_id` is read back, the controller may drop these target-port duplicates: `autoneg`, `voice_networkconf_id`, `forward`, `native_networkconf_id`, `tagged_vlan_mgmt`, `tagged_networkconf_ids`, and `excluded_networkconf_ids`; the same keys may disappear on other ports only when their existing `portconf_id` is unchanged. Only disappearance is tolerated. Changed values, disappearance of any other target-port key (including `poe_mode` or `name`), and changes to other fields fail verification. `set_device_port_overrides` verifies only caller-requested fields. Verification errors say the write was applied and state was not rolled back; controller lag or key normalization can cause a false mismatch. No profile is created implicitly. The native-network write and requested-field override read-back were confirmed live.
- `get_mdns_proxy_settings` reads confirmed GET `/rest/setting/mdns`, a derived, read-only view; the stored state is `mdns_enabled` on each `rest/networkconf` network. Custom is confirmed as `enabled_for=some` with internal network `_id` values. Auto (every flag true, view `enabled_for=all`) and off (every flag false, view `enabled_for=none`) are assumptions; unknown combinations return the raw setting with mode `unknown`.
- The mDNS setting is read-only through the reachable controller API. Writes to the setting record, setting collection, and networkconf were accepted but ignored; the v2 settings endpoint returned 404. The UI write request is unknown, so do not claim mDNS write support. The gateway-wide setting affects casting and service discovery across networks.
- WLAN/AP-group, client-lock, and switch-port read-after-write verification retries stale reads for up to about 12.5 seconds per check; WLAN create/update may chain checks and take about 40 seconds. Separately, an applied client AP lock can wait up to about 60 seconds at the same 2.5-second interval for a provisioning AP to connect. Configure the MCP client tool timeout for the operation. Deleted AP groups can remain in list results for about a minute; a successful DELETE does not depend on immediate list removal.
- UniFi enforces a per-radio WLAN limit. When an AP has reached it, the controller can reject a WLAN update with `api.err.TooManyWirelessNetwork`; preserve and report the controller's step/status diagnostic rather than treating it as an AP-group failure.

**Partial updates.** `update_wan_dns` and `configure_smart_queue` send only the changed fields to `rest/networkconf`. DHCP sends partial fields to `rest/user`.

## Responses, errors and cache

- `UniFiClient` returns `{"data": ...}` for a reply that has a data key, and `{}` for an empty body. Handle a list or a dict.
- 404 raises `ResourceNotFoundError`, 401 and 403 raise `AuthenticationError`, and other errors raise `APIError`.
- The Redis read cache covers only the `networks` and `wifi` modules (`CACHED_MODULES` in `src/cache.py`). Tool names containing "statistics" are never cached.
- Any write that is not a dry run clears every cached read for that controller. A write tool needs no cache code of its own.
- `src/tools/wifi.py` passes WLAN output through `_redact_wlan()`. Keep that for any tool that returns WLAN records, because they contain passphrases.

## Tests

- Files: `tests/unit/tools/test_<module>_tools.py`. Switching tests are in `tests/unit/test_switching.py`. Representative: `tests/unit/tools/test_network_config_tools.py`.
- Patch the module's client name: `patch.object(nc_module, "UniFiClient", ...)`. Use a `MagicMock` client with `AsyncMock` methods, and make `__aexit__` return `False`, or exceptions inside the tool are swallowed.
- Assert the request body: `client.put.call_args[1]["json_data"]`.
- When a tool checks the API mode, set `settings.api_type = APIType.LOCAL` on the settings fixture.

## Firmware gotchas

- Mock-only tests once passed for endpoints that do not exist (`rest/qosprofile`, `rest/wanconf`). Before you add an endpoint, find it in `docs/UNIFI_API.md` or a spec snapshot in `scripts/`, and say if it is not verified on hardware.
- Smart Queue rates are stored in kbps; the UI shows Mbps.
- DNS-over-TLS has no REST field on firmware 10.2.x.
- POSTing a MAC the controller already knows fails with `api.err.MacUsed`, so DHCP looks the client up first. Setting `fixed_ip` without `use_fixedip` does nothing.
- A network's `purpose` cannot change after creation.
- The integration API WAN list returns only `id` and `name`.

## Known defects (not fixed)

- `src/tools/site_vpn.py` sends `/ea/sites/{site_id}/rest/networkconf`, which the client translates to the legacy path with the site name, so a site UUID and a site name both work.
- The confirmation checks are not the same everywhere. `site_vpn` returns `{"error": ...}` where other modules raise, and the DHCP and DNS modules raise `ValueError` where others raise `ValidationError`.
- Dry-run replies differ between modules: `{"dry_run": True, "would_create": ...}` in `network_config` and `{"status": "dry_run", ...}` in `dhcp_reservations`.
- `qos.py` maps site UUIDs to names by hand through `client._site_uuid_to_name`, which the client now does for v2 paths anyway.
