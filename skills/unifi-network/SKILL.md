---
name: unifi-network
description: >
  UniFi network operations: manage clients, VLANs, WiFi SSIDs, DHCP
  reservations, DNS settings, WAN connections, and guest vouchers. Use when
  the task involves connected clients, wireless networks, IP allocation,
  or internet access management.
---

# UniFi Network Operations

API mode requirements: these tools use `local` mode. ACL rules and traffic
matching lists also need `local` (see the `unifi-security` and `unifi-system`
skills).

## Client Management

| Tool | Description |
|---|---|
| `list_active_clients` | List all currently connected clients on a site |
| `search_clients` | Search clients by MAC, IP, hostname, or username |
| `get_client_details` | Full details for a specific client (MAC address) |
| `get_client_statistics` | Traffic and usage statistics for a client |
| `block_client` | Block a client from the network |
| `unblock_client` | Remove a block from a client |
| `reconnect_client` | Force reconnect a wireless client |
| `get_client_ap_lock` | Read saved AP lock and current station AP |
| `set_client_ap_lock` | Lock a wireless client to a named or identified AP |
| `clear_client_ap_lock` | Clear the fixed-AP lock |
| `bulk_client_action` | Block, unblock, reconnect or forget several clients at once, reported per client |
| `list_client_connection_events` | Client connection and disconnection events, with the AP, WLAN and channel used |
| `authorize_guest` | Authorize a guest client through the captive portal |
| `limit_bandwidth` | Apply upload/download bandwidth limits to a client |

A locked client cannot roam and loses WiFi if the selected AP is offline.
Setting a lock reports the resolved AP name, MAC, and state. Applied writes
wait up to about 60 seconds at 2.5-second intervals for a provisioning AP to
connect; choose an MCP tool timeout that allows this wait. Dry runs do not
wait. Other non-connected states require `allow_offline_ap=True`. State labels follow the
aiounifi `DeviceState` mapping (0 disconnected, 1 connected, 2 pending, 4
upgrading, 5 provisioning, 6 heartbeat missed, 7 adopting). States 1
(connected) and 5 (provisioning) were confirmed live; other labels remain
unconfirmed.
Before setting a lock, confirm the selected AP and record the client's original
lock state; restore that state after the change. Clear sends the previous MAC
but the controller may blank it; only the disabled flag is verified.

## Networks & VLANs

| Tool | Description |
|---|---|
| `list_vlans` | List all networks/VLANs on a site |
| `get_network_details` | Configuration details for a specific network |
| `get_network_statistics` | Traffic statistics for the whole site (takes `site_id` only, not a network) |
| `get_subnet_info` | Subnet and IP allocation info for a network |
| `create_network` | Create a new VLAN/network |
| `update_network` | Modify an existing network (name, VLAN ID, subnet…) |
| `delete_network` | Delete a network (requires `confirm=True`) |
| `list_integration_networks` | List networks with the UUIDs the two IPv6 tools need |
| `get_integration_network` | One network with its full IPv6 configuration |
| `update_integration_network_ipv6` | Change or disable IPv6 on a gateway-managed network (local mode, admin role, requires `confirm=True`) |

With `UNIFI_PROFILE=network`, the server does not register the three
integration tools. Use the `system` profile or leave it unset. Read the IPv6
configuration before you change it: `disable_ipv6=True` removes the
settings and does not keep a copy. A dry run shows the requested change, not
the merged result.

## WiFi (SSIDs)

| Tool | Description |
|---|---|
| `list_wlans` | List all wireless networks on a site |
| `list_ap_groups` | List AP groups used to scope SSIDs to selected access points |
| `get_wlan_statistics` | Client counts and traffic stats per SSID |
| `create_wlan` | Create a new SSID |
| `update_wlan` | Modify SSID (password, band, VLAN, guest policy…) |
| `delete_wlan` | Delete an SSID (requires `confirm=True`) |

For `create_wlan` and `update_wlan`, `ap_names_or_macs` can target exact AP
names or MAC addresses. Live checks confirmed the v2 AP-group GET/POST/PUT/DELETE
paths and response shapes, including gateway radios in the default All APs
group. Dry runs resolve APs without writing. Writes avoid
shared and all-AP groups, read the WLAN and group back, and attempt to undo the
group change if the WLAN write or verification fails.

## DHCP Reservations

| Tool | Description |
|---|---|
| `list_dhcp_reservations` | List all static DHCP assignments on a site |
| `get_dhcp_reservation` | Get a specific reservation |
| `create_dhcp_reservation` | Reserve an IP for a MAC address |
| `update_dhcp_reservation` | Update an existing reservation |
| `remove_dhcp_reservation` | Delete a DHCP reservation |

## DNS Management

| Tool | Description |
|---|---|
| `list_wan_dns` | List WAN DNS server configuration |
| `update_wan_dns` | Update DNS servers on WAN interfaces |
| `get_dns_filter_settings` | Get DNS filtering/ad-block settings |
| `update_dns_filter` | Enable/disable DNS filter categories |

## Static routes and active routing

Read `list_static_routes` for configured entries, including disabled routes. Compare `get_routing_table` for active prefixes, next hops, interfaces and policy table IDs. A configured route alone does not establish a return path. Preview `create_static_route`, `update_static_route` or `delete_static_route` with `dry_run=true`; only apply after explicit confirmation and then recheck both views.

## WAN & Internet

| Tool | Description |
|---|---|
| `list_wan_connections` | List WAN interfaces and their status |

## Guest Vouchers

| Tool | Description |
|---|---|
| `list_vouchers` | List all active guest vouchers |
| `get_voucher` | Get details for a specific voucher |
| `create_vouchers` | Generate new guest vouchers (`count`, `time_limit_minutes`, `data_usage_limit_mb`; `name` and `time_limit_minutes` are required) |
| `delete_voucher` | Delete a single voucher |
| `bulk_delete_vouchers` | Delete multiple vouchers at once |

## Example Workflows

```
# Find a rogue client
Search clients by hostname "iPhone-unknown" then block it

# Set up a IoT VLAN
Create network with name "IoT", VLAN ID 20, subnet 192.168.20.0/24, then
create SSID "IoT-WiFi" on that VLAN

# Fix a guest's internet access
Authorize guest with client_id aa:bb:cc:dd:ee:ff, duration 14400 (seconds),
and data_usage_limit_mbytes 10240 (MB)

# Assign a static IP to a printer
Create DHCP reservation for MAC 00:11:22:33:44:55 with IP 192.168.1.100
```
