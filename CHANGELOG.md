# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- CI now checks tool descriptions, parameter docs, side-effect notes and names with `scripts/audit_tool_definitions.py`. Existing findings are listed in a baseline, so only new ones fail ([#431](https://github.com/enuno/unifi-mcp-server/issues/431)).

### Changed

- The 20 weakest tool descriptions now say when to use the tool, what to use instead, its side effects and what it returns ([#432](https://github.com/enuno/unifi-mcp-server/issues/432)).
- Tools that are easy to confuse now name each other, such as zone-based and legacy firewall rules, or local, cloud and fleet site lists. No tool was renamed ([#433](https://github.com/enuno/unifi-mcp-server/issues/433)).

### Fixed

- `limit` and `offset` now work on eleven Protect list tools, including cameras, users and sirens. They returned every item on every page, because the Protect API has no paging on these routes.
- The MCP Registry manifest now points to the installable PyPI package instead of the npm wrapper. Tagged releases publish it automatically after PyPI (#436).

### Security

- Releases now carry signed build provenance and SBOMs for the Python packages and both images, checked before PyPI publication ([#435](https://github.com/enuno/unifi-mcp-server/issues/435)).
- CI and release images apply Alpine security updates on every run instead of reusing a cached layer.
- The Docker base image and every GitHub Action are now pinned to an exact version, so a moved tag can't change a build. Dependabot opens the updates.
- Log masking now covers MAC addresses in every format the server accepts, including dashes, dots and no separators, not only colons. Webhook event, topology and port override messages now use it. Webhook events used to log the full address. Request logs replace a MAC address in the URL with `<mac>`.
- Installs now require `mcp` 1.30.0 or later. Older versions have known flaws in HTTP sessions, bearer-token checks and OAuth. The 0.17.0 Docker images already include 1.30.0.
- Block, unblock, reconnect, restart, locate, upgrade and adopt logs no longer name the target. Other messages can still show an ID, or the last two digits of a MAC address. The audit record stays in the audit log.

## [0.17.0] - 2027-01-01

### Fixed

- Console update tools now explain when `/api/system` returns only metadata with HTTP 200 and suggest checking UniFi OS Settings → Updates or using an authorized session ([#415](https://github.com/enuno/unifi-mcp-server/issues/415)).

### Added

- `bounce_device_port` previews connected clients and temporarily disables a switch edge port before restoring its original override ([#426](https://github.com/enuno/unifi-mcp-server/issues/426)).
- List and manage static routes and inspect the active gateway table separately from policy routing in local mode ([#421](https://github.com/enuno/unifi-mcp-server/issues/421)).
- `get_integration_network` returns one network with its full IPv6 configuration. `update_integration_network_ipv6` changes or disables IPv6 on a gateway-managed network and keeps its other settings. Built from the Network 11.1.61 schema and not yet verified on hardware ([#381](https://github.com/enuno/unifi-mcp-server/issues/381)).
- Read and change local device, console and application update schedules and channels with previews and readback. Device details and filtered lists report the offered firmware when available ([#415](https://github.com/enuno/unifi-mcp-server/issues/415)).

### Changed

- `get_site_inventory` now reads the real Site Manager response keys. It lists sites once and filters by `siteId` for a single site (raising not-found when absent) instead of calling a non-existent per-site endpoint, maps counts from `statistics.counts.*` (`totalDevice`, `wifiClient` + `wiredClient`, `lanConfiguration`, `wifiConfiguration`, `wanConfiguration`) and the name from `meta.name`, and adds `console_name`, resolved by matching each site's `hostId` against `/v1/hosts` (`reportedState.name`, falling back to `hostname`). `/v1/hosts` failures are tolerated (`console_name: null`), as are missing or `null` `statistics`/`counts`/`meta` sections. `device_types` now reports `gateway`/`wired`/`wifi` counts. The removed `vpn_tunnel_count`, `firewall_rule_count` and `last_updated` fields had no live source and only ever returned defaults.

## [0.16.0] - 2026-12-27

### Added

- Opt-in `UNIFI_TOOL_MODE=discovery` for searching, describing and calling profile-filtered tools without advertising every schema ([#400](https://github.com/enuno/unifi-mcp-server/issues/400)).

### Changed

- Direct tool listing remains the default. Discovery and A2A reject arguments that do not match the published schema. Send numbers and booleans as JSON values unless the schema explicitly accepts strings. (#401)
- CI retries transient Ansible Galaxy collection download failures. Fleet tests now check rate limits and cache expiry without relying on runner speed. (#410)

### Fixed

- `get_device_statistics` falls back to `system-stats` for missing CPU and memory readings and preserves zero values. `get_ap_radio_config` matches live statistics by interface name, then by unique band. Ambiguous readings remain null. (#405, #406, #408)

### Security

- The shared container runtime refreshes BusyBox and SQLite packages to address CVE-2026-124747 and CVE-2026-119586. (#397)

## [0.15.0] - 2026-12-25

### Added

- InnerSpace access points, floor plans and inventory now accept optional `site_id`, matching switches. Project accepts optional `mode` (`3D` or `2D`). Omitted inputs leave the query unchanged.

- Protect PTZ camera control: `goto_protect_camera_preset`, `start_protect_camera_patrol` and `stop_protect_camera_patrol`. They map to the Protect v7.4.96 `ptz/goto/{slot}`, `ptz/patrol/start/{slot}` and `ptz/patrol/stop` endpoints, are write tier, require `confirm=True` and support `dry_run`. `goto` slot `-1` is the home position and `0`+ are saved presets; patrol slot is `0`-`4`. The API numbers presets and patrols from `0` while the Protect app numbers them from `1`, so API slot `0` is the app's "Preset 1" / "Patrol 1". An explicit `canPtz=false` is rejected early; otherwise Protect decides and its error is surfaced. Live-verified on Protect 7.4.114 with a UVC G6 PTZ and a UVC AI PTZ Precision. (#342)

### Changed

- Vetted read tools now advertise the MCP `readOnlyHint` annotation. This is a client hint, not an authorization check. Use `UNIFI_READ_ONLY=true` to exclude mutating tools. (#384)
- Updated Python dependencies, including cryptography 51.0.1 and urllib3 2.8.1. The lockfile retains mypy 2.4.1. (#377, #392)
- Documented API coverage for Mobility, InnerSpace and standalone Access. Added Trunk Dynamic CI and required merge queue checks. (#383, #379, #391)

### Fixed

- InnerSpace now reads named arrays, preserves floor-plan `site_id` and nested project fields, and rejects malformed responses. JPEG/PNG assets return `content.mime_type` and `content.base64` instead of raw bytes (8 MiB limit). See [compatibility notes](docs/api-specs/innerspace-responses.md).

## [0.14.0] - 2026-12-10

### Added

- Added read-only gateway mDNS settings. Read-only probes confirmed `rest/setting/mdns` is a derived view and `rest/networkconf.mdns_enabled` is the stored per-network flag; custom scope appears as `enabled_for=some` with internal network `_id` values. Writes tried against the setting record, setting collection, and networkconf were accepted but ignored; the v2 settings endpoint returned 404. The UI write request is unknown, so no mDNS write tool is exposed.
- Write verification polls through controller read-after-write lag for WLAN/AP-group, client-lock, and switch-port changes (up to about 15 seconds), then reports the final observed state on mismatch. AP-group lists may retain deleted groups for about a minute; rollback treats an accepted DELETE as success without requiring immediate list removal. WLAN updates can also be rejected when an AP radio reaches UniFi's per-radio WLAN limit (`api.err.TooManyWirelessNetwork`).
- Added client AP lock read/set/clear tools. They resolve existing clients and access points, including gateway radios listed in the default All APs group, and verify the requested lock fields plus preservation of an explicit allowlist of configured user fields (`name`, `note`, `noted`, `usergroup_id`, `use_fixedip`, `fixed_ip`, `network_id`, `local_dns_record`, `local_dns_record_enabled`, `blocked`, `virtual_network_override_enabled`, `virtual_network_override_id`). Runtime fields such as `disconnect_timestamp` may change. Set verifies both lock fields; clear verifies only the disabled flag because the controller may blank the saved AP MAC. Setting reports AP name, MAC, and the distinct aiounifi `DeviceState` label; applied locks wait up to about 60 seconds at 2.5-second intervals for a provisioning AP to connect, while dry runs do not wait. MCP clients should use a suitable tool timeout. The fixed-AP fields and write shape were confirmed on Network 11.1.61; labels for states other than connected and provisioning remain unconfirmed.
- `set_device_port_native_network` assigns one switch port to an existing suitable profile, and `get_device_port_overrides` now joins profile network settings into each port record. The native-network plan reports old/new profile summaries, requires explicit permission when the effective old profile is unknown or may carry tagged traffic (including non-`block_all` profiles), and verifies the target override and other ports after write. After the expected `portconf_id` is read back, a missing override key is tolerated except `port_idx`, `name`, and `poe_mode` (the controller drops the rest when a profile is applied; observed on a US 8 port with a full override). The same rule applies to other ports only if their existing `portconf_id` is unchanged. Changed remaining values and a lost `name` / `poe_mode` still fail. `set_device_port_overrides` verifies only explicitly requested fields on `stat/device` read-back. The native-network write and requested-field override read-back were confirmed live.

- `list_ap_groups` and AP name/MAC targeting for `create_wlan` and `update_wlan`. Live verification confirmed the v2 AP-group GET/POST/PUT/DELETE paths, plain list/object response shapes, POST HTTP 201, PUT HTTP 200, and DELETE's empty HTTP 204 response. AP selection includes gateway radios listed in the default All APs group. Updates reuse only linked, unshared tool-created groups; UI-created, shared, default, and protected groups remain untouched. Failure messages identify the failed step and safe controller status/error, and rollback tolerates stale list entries after deletion.
- Firewall zone create/update/assignment and firewall policy create/update validate network identifiers in dry runs and writes. They accept network `_id` or `external_id`, translating to the identifier form required by each API. Firewall policy targets must be in `networkconf`, so VPN/WAN pseudo-networks are rejected.

### Changed

- Dependency updates: `cryptography` 51.0.0, `filelock` 4.3.0, and the
  python-minor-and-patch group. CI `astral-sh/setup-uv` bump. Plugin
  validation allowlists the known `bin/` plugin-root warning.

## [0.13.0] - 2026-11-30

### Added

- The repository is a Claude Code plugin and a self-hosted Claude marketplace
  (`.claude-plugin/`). The plugin runs the published package over stdio,
  read-only and with a small tool profile by default, and carries no
  credential. ChatGPT and Codex get a skills-only package. See
  `docs/PLUGINS.md`.

- `update_wlan` now sets the 6 GHz roaming assistant (`roaming_assistant_6e_enabled`, `roaming_assistant_6e_rssi`, -90..-60 dBm), 802.11r Fast BSS Transition (`fast_roaming_enabled`) and 802.11v BSS Transition Management (`bss_transition`). Field names verified against a live UniFi Network controller.

- Protect 7.4.110 deltas (pinned spec `scripts/protect-api-spec-v7.4.110.json`,
  which `scripts/fetch-specs.sh` now fetches). External arm profile create and
  update accept `pin_codes` (up to 50 `{title, code}` entries) alongside the
  deprecated `pin_code`, and profiles return `arms_without_pin` and
  `skips_pin_lockout`. Fobs return typed `keypadSettings` including
  `armIndicatorEnabled` and `nightIndicatorEnabled`; these are read-only because
  the fob `PATCH` body accepts only `name`. Mock-tested against the pinned spec,
  not live-verified.

- `get_historical_stats` takes `source` (`legacy` by default, or `auto` or
  `modern`). It reads the Network 11 MODERN statistics engine
  (`stats/recent/series`, `wanBySite`) for site-level series when the
  controller reports MODERN, and keeps the legacy `stat/report` archive for
  every subject without a documented MODERN schema. Every result now carries
  `source`. `get_statistics_source` and `get_recent_statistics_series` return
  typed models (`StatisticsSourceResult`, `RecentStatisticsSeries`). The
  LEGACY answer is live-observed on 10.6.111; the MODERN path is mock-tested
  only.

- Added a local-controller-only, bounded `collect_inventory_topology` read tool and capability-gated `inventory_topology_review` prompt. The additive versioned evidence envelope reports section failures, truncation and unknown freshness without exposing client identity or raw controller responses. Existing resource URI and return contracts are unchanged. Validated with offline mocks and independent source review; approved lab verification remains pending.

### Changed

- NVIDIA's signed `skill-card-generator` skill is vendored byte-exact into the
  agent skill directories, with its provenance recorded in `skills-lock.json`.
  Formatting hooks and CodeQL skip the vendored tree so its signature stays
  verifiable.
- Dependency updates: `pydantic` 2.14.4, `pyyaml` 6.0.4, `agnost` 0.2.1,
  `authlib` 1.9.10, `redis` 8.2.0; dev tooling `ruff` 0.17.6, `fakeredis`
  2.41.0, `types-pyyaml` 6.0.12.20261122; CI `trufflehog` 3.100.1.

### Security

- WLAN responses now mask every non-empty `x_*` field (not only `x_passphrase` and `x_iapp_key`) and the per-client keys in `sae_psk`, so secret fields added by newer firmware are not returned to MCP clients.

- `pin_code` and `pin_codes` are credential fields: they are redacted from audit
  records, dry-run previews and error text. External arm profile responses now
  also strip `pin_codes`, which the previous `pincodes` key did not match.

## [0.12.0] - 2026-11-25

### Fixed

- Site Manager health tools now derive site summaries from documented
  `GET /v1/sites` and internet metrics from `GET /v1/isp-metrics/5m`, instead
  of calling unsupported `/sites/health` and `/internet/health` routes.
  Missing version-dependent statistics remain unknown, all-site internet
  reads return each reported site, and zero ISP upload/download fields no
  longer appear as measured connection speeds. Cross-site comparisons retain
  sites without metrics and do not rank sites without reported WAN uptime.
  Site status now reflects device availability from counts; issue entries are
  reported separately instead of automatically marking a site degraded.

### Documentation

- The complete operator and developer skills library is now documented in the
  README and published in the Mintlify documentation.

### Verification

- Site Manager health mapping was checked read-only against one account. The
  added edge cases use mocked responses; version-wide live behavior remains
  unverified.

## [0.11.0] - 2026-11-23

### Fixed

- **A configured audit log path is no longer discarded by the memoized
  logger.** `get_audit_logger` returns one logger per process, so the first
  caller fixed the file and `main.py` reaches it with no argument before the
  settings-aware call in `src/fleet/db/audit_store.install`. The logger was
  therefore built with the relative `audit.log` fallback, and every later
  call carrying the operator's configured path was ignored. Under a
  read-only root filesystem — the chart sets
  `readOnlyRootFilesystem: true`, and the working directory is `/app` —
  that fallback cannot be written and each record fails with
  `[Errno 30] Read-only file system`. A supplied path now retargets the
  existing instance rather than rebuilding it, because callers assign
  `sink` (the Postgres store) and `forwarder` (SIEM) on the object they
  were handed and a replacement would silently drop both.

  A fleet deployment was not affected: `audit_store.install` replaces the
  file with a Postgres sink, so records went to the `audit_log` table as
  designed. The loss was confined to file-based (non-fleet) deployments
  whose working directory is not writable.

- **A retarget can no longer split the audit hash chain.** `_write` resolves
  the chain key from `self.log_file` and then opens `self.log_file`, both
  under `_chain_lock`. Retargeting without that lock could land between the
  two reads, appending a record sealed against the old file's chain to the
  new file so `audit_verify` rejected the chain. `retarget` now takes the
  lock.

- **Two concurrent first callers can no longer build two audit loggers.**
  `get_audit_logger` did an unlocked check-then-assign on the module global,
  so a racing pair could each construct an instance and the loser's `sink`
  (Postgres) and `forwarder` (SIEM) assignments were silently dropped along
  with its object. The check is now double-checked under a dedicated lock.

## [0.10.0] - 2026-11-22

### Added

- **Inventoried Ubiquiti's official source materials and evaluated its
  Ansible collection**
  (`docs/research/unifi-official-source-materials-and-ansible-collection.md`).
  Two artifacts the repo was not using exist at predictable per-service
  paths: `postman-collection.json` for all six services, and
  `quick_start.ansible` for Network and Protect only. The six
  `ai-gettingstarted.md` notes are one prompt template with the service name
  substituted, carrying no endpoint data, so they add nothing to the
  contracts - but they are citable vendor statements that all six services
  authenticate with an `X-API-Key` header, that the canonical discovery
  chain is root `llms.txt` -> per-service `llms.txt` -> `openapi.json`, and
  that the Site Manager Connector is the sanctioned cloud-to-on-premises
  bridge. None mentions a console login. There is no UniFi Access entry of
  any kind, now confirmed a third independent way.

  **The official `ubiquiti.unifi_api` collection (1.0.0) was installed and
  exercised against a live Network 10.6.111 console, and has three defects.**
  The first is safety-critical: `supports_check_mode=True` is declared but
  `run()` never reads `check_mode`, so writes are transmitted during
  `ansible-playbook --check`. Confirmed against a throwaway local listener
  rather than by reading alone - it received the POST during a dry run while
  Ansible reported `changed=True`, and no controller was involved.
  Separately, `get_spec_url` calls `os.path.exists()` on an `https://` URL,
  which is always false, so the spec-fallback branch always runs; and that
  fallback does `.get("data", []).get("versions", [])`, which raises
  `AttributeError` on any response lacking a `data` key - including the HTTP
  401 its discovery endpoint returns to a console API key. Out of the box
  every call fails, masking the real unauthorized error behind a type error.
  Reads work once the spec cache is pre-seeded, recorded as a verified
  workaround. `validate_certs` also defaults to `false`.

  Assessment: not worth adopting. It is a raw REST passthrough over
  contracts this server already implements natively, and this server has the
  stronger safety properties - confirmation-gated writes, a real dry-run
  mode, tiered permissions, and TLS verification that is not off by default.
  Its value is as reference for the sanctioned base-URL shapes
  (`{base_url}/proxy/{app}/integration`), the cloud proxy route, and the
  vendor's own position that idempotency is the caller's responsibility.

  Recommends pinning `site-manager_v1.0.0_openapi.json`, the only one of the
  six services with no pin in `scripts/` despite the client and 16 tools
  depending on it, and reporting the three defects upstream. Neither is
  actioned here.

- **Matter and Thread inventory reads (coverage items 19 and 20).** Network 11
  added a Settings > Matter page; neither the Site Manager v1.0.0 contract
  (10 paths) nor the Network v11.0.97 Integration contract (44 paths)
  publishes a Matter or Thread path, so the surface was established from the
  vendor's own application package. `list_thread_networks`,
  `list_matter_nodes` and `list_matter_thread_clients` read
  `GET /proxy/network/v2/api/site/{site}/thread-networks`,
  `.../matter/nodes` and `.../clients/active` respectively. All three project
  the controller's records through allowlist models: the active-client record
  is wide and carries fields such as `fingerprint` and `ip`, which are not
  republished. A 404 from a feature route means the release lacks Matter
  support and is reported as `supported: false`; a 404 caused by an unknown
  site id is raised instead, since the two are indistinguishable by status
  alone and a mistyped site must not look like a missing feature.

  **Evidence, stated precisely.** The two Matter/Thread route paths and their
  operation summaries are *derived* from Network Application
  `v11.0.97-37231-1` (MD5 `6f0359d2bc4c01eebd5f92bdacb6447d`, verified before
  use), decoded from its private backend archive; the controller's own UI
  bundle calls the same two paths. Both routes answer **404 on Network
  10.6.111**, while a control route in the same v2 family
  (`.../trafficroutes`) answers **200** with the same API key in the same
  run - so the 404 is route absence on 10.6, not an auth refusal, and this
  server's API-key auth is accepted on this route family.
  `.../clients/active` **is** live-verified on 10.6.111 and its records carry
  the `type` discriminator the client tool filters on. No successful Matter
  or Thread read has been observed, because no Network 11 console was
  available: these three tools are **implemented-needs-verification** and are
  mock-tested only. Full record, including the seven derived Matter *write*
  routes that are deliberately **not** implemented:
  `docs/research/matter-thread-network-11-discovery.md`.

  A node's Matter pairing code (`setupCode`) and a Thread border router's
  `fingerprint`, `host`, `domainName`, `stateBitmap`, `sequenceNumber` and
  `backboneRouterPort` are never surfaced, and Matter fabric identifiers are
  reduced to a count; each exclusion is locked by a regression test. The
  pairing code is a live credential - a holder can commission the device into
  another fabric - and it is confirmed real in the 11.0.97 schema, so the
  exclusion is a decision rather than an accident. 18 unit tests cover the
  shaping, the allowlists, the 404-means-unsupported path, a real failure
  propagating instead of being reported as unsupported, malformed entries, an
  unknown commissioning state, cloud-mode refusal and site validation.
- **sirkirby parity: four negative findings, no code needed
  (`docs/research/sirkirby-parity-negative-findings.md`).** Four parity items
  were investigated and none of them needs an implementation.

  **UniFi Access has no official API to build against.** Ubiquiti's canonical
  index (`developer.ui.com/llms.txt`) lists six services - Network, Protect,
  Mobility, InnerSpace, Site Manager, Carrier Fabric - and Access is not one
  of them; the obvious spec URLs all 404. There is no contract to pin, and
  the competitor's own docs state that Access mutations require a console
  login rather than an API key.

  **Protect has no documented alarm-rule surface at any published version.**
  The pinned v7.4.96 and the current v7.4.102 expose an identical set of 61
  paths, and the only alarm paths - `/v1/alarm-hubs`, `/v1/alarm-hubs/{id}`,
  `/v1/alarm-hubs/{id}/outputs/{outputId}/trigger` and
  `/v1/alarm-manager/webhook/{id}` - are already covered here. Rule CRUD is
  reached by the competitor through the SuperAdmin-gated UniFi OS Alarm
  Manager, a privileged private surface.

  **Site Manager is already at parity and beyond:** 16 tools against the
  competitor's 9, with all 10 documented v1.0.0 paths covered.

  **The Network event WebSocket upgrades and then closes without
  delivering.** Live on Network 10.6.111 with an API key,
  `wss://.../proxy/network/wss/s/{site}/events` accepts the HTTP upgrade -
  so this is not a handshake auth rejection - then closes with code 1000 and
  no reason after ~0.1s, having sent no frame; reproducible 4/4 including
  with an `Origin` header. A bounded recent-events read would therefore
  return zero messages every time, which is worse than the existing
  poll-based event tools because it would read as "no events" rather than
  "unavailable". The poll-based tools remain the supported path.

  Two premises in the comparison did not survive checking and are corrected
  in the record: this server's Site Manager set is larger, not smaller, than
  the competitor's, and its InnerSpace reads already work over the Cloud
  Connector proxy with an API key rather than needing a console login.

  **Reviewed the six supplied OpenAPI documents** in `~/inbox/unifi-api-spec`
  (site-manager v1.0.0, network v11.0.97, protect v7.4.102, innerspace
  v1.3.23, mobility v1.0.0, carrier-fabric v1.0.0). All six are
  byte-identical to the live vendor URLs, and the bundle contains no Access
  document - corroborating the Access finding from a second direction. It
  adds no endpoint: for all five services the repo pins, the supplied
  document is parsed-equal to the pinned one. Two housekeeping items fall
  out, neither actioned here: **Site Manager v1.0.0 is the one service with
  no pin in `scripts/`** even though the client and 16 tools depend on it,
  and `scraped-api-spec-v11.0.97.json` is not a scrape - it is
  parsed-equal to the official Network contract including all 380 schemas,
  so the filename understates its provenance.

  Corrects an earlier claim in this entry that the Protect pin was a release
  behind: `developer.ui.com` serves the **same document** under
  `protect/v7.4.96` and `protect/v7.4.102` - equal paths, operations and
  schemas, both reporting `info.version: 0.0.0` - so there is no drift and
  no refresh to make.

- **Live Flows: fetch one flow by id, and the terminate-connection finding
  (coverage item 17).** `get_traffic_flow_details` said the v2 endpoint had
  no "fetch by id" lookup, so it fetched the whole 50-flow window and
  scanned it. That is not true: `GET
  /proxy/network/v2/api/site/{site}/traffic-flows/{flow_id}` answers 200 with
  the same object a list row carries, and 404 for an id the controller does
  not know. Live-verified 2026-11-21 against Network 10.6.111. The tool now
  fetches the flow directly, so a flow that has aged out of the list window
  is still found; the list scan stays as a fallback. Four unit tests cover
  the lookup, the fallback and the not-found case.

  The terminate-connection action the brief asks for **does not exist** on
  this console, and the probe that could have misled is recorded in
  `docs/research/coverage-item-17-live-flows.md`: `POST` on
  `/traffic-flows/<anything>` answers 405 - including a segment that
  cannot exist - so the 405s on `/traffic-flows/terminate`,
  `/traffic-flows/actions` and `/traffic-flows/terminate-connection` are the
  GET-only `{id}` pattern rejecting POST, not three hidden routes. The
  Threats/Blocked classification views the brief asks about **do** have a
  real surface and are already exposed by `get_traffic_flows`'s `action` and
  `risk` filters; streaming semantics do not, so no streaming tool was
  written.

- **Client-connection events and bulk client editing (coverage item 23).** Two
  tools, both live-verified against Network 10.6.111. `list_client_connection_events`
  reports who joined and left the network with the access point, WLAN, channel
  and signal they used: the controller's `stat/alarm` route answers 404 on
  Network 10.x, so the events come from the v2 system log's `all` tab under
  `type: CLIENT_CONNECTION`, with the direction in the row key
  (`CLIENT_CONNECTED_WIRELESS_2` / `CLIENT_DISCONNECTED_WIRELESS_2`) and the
  client MAC in `parameters.CLIENT.id`. The system log ignores its own
  `filter` object - filtering by `category`, `type` or `key` each returned the
  same unfiltered page - so the selection is applied to the returned rows;
  pagination does work, so the window is pulled page by page.
  `bulk_client_action` applies `block`, `unblock`, `reconnect` or `forget` to
  several clients and reports each one separately. The controller's
  `cmd/stamgr` route does accept a `macs` list, so block, unblock and forget
  go out as ONE request; `kick-sta` reads only the singular `mac` field
  (a list, or no `mac` at all, answers HTTP 500), so a reconnect is issued
  one request per client and the result says which happened. Unknown MACs are
  reported and never sent: `block-sta` on a MAC the site has never seen
  **creates** a blocked client record, so every MAC is checked against the
  site inventory first. Both tools are confirmation-gated where they mutate
  state, and the bulk tool caps a call at 100 clients. Evidence record in
  `docs/research/coverage-item-23-client-connection-and-bulk-actions.md`.

- **Discovery findings for SD-WAN policy authoring, Object Oriented Networking
  and console-level backups (coverage items 26, 5 and 9).** Three surfaces the
  brief asks for were searched for against the published specification and the
  live console, and none of them is reachable, so nothing was modelled or
  invented. **SD-WAN (item 26):** the Site Manager v1.0.0 OpenAPI document -
  published without portal auth, like the repository's other specs - has ten
  paths, and the SD-WAN ones are `GET` only
  (`sd-wan-configs`, `sd-wan-configs/{id}`, `sd-wan-configs/{id}/status`);
  there is no SD-WAN write path anywhere in the document, and its
  `components.schemas` is empty, so the detail response is an example rather
  than a typed steering-policy contract. The repository's own `SDWANConfig`
  model already said the nested values were not a typed contract, and the
  specification confirms it. **OON (item 5):** `oon`, `oon/objects`,
  `policy-engine`, `policy-engine/objects`, `objects`,
  `object-networking`, `oon-sites` and `site-objects` all answer 404 under the
  console's v2 site API - with `content-filtering` answering 200 alongside
  them as a control - and neither the pinned Network v11.0.97 Integration
  API spec nor the Network UI bundle has an OON path or route string.
  **Console-level backups (item 9):** `backups`, `system/backup`,
  `system/backups`, `system/backup-schedules` and `backup-schedules` all
  answer 404, and the console's backup belongs to the separate UniFi OS
  Portal service - the Network bundle's own
  `API_ERROR_UNIFI_OS_BACKUP_NOT_ALLOWED` message says to use "the file
  generated from UniFi Network's System page, not the configuration backup in
  your UniFi OS Portal". The Network-application backup surface remains
  covered as it was. Findings, with the method and every status code, in
  `docs/research/coverage-items-26-5-9-discovery-findings.md`.

- **Classic-server controller labelling guidance (coverage item 15).** A
  standalone, self-hosted Network Application Server cannot be detected from
  the API — `/v1/info` returns only `applicationVersion`, with no host-type
  field — so the platform break has to be recorded as operator-provided
  metadata. The `deployment=classic-server` label convention is now stated in
  `API.md` and in the fleet operations skill, together with how to set it
  (`register_controller` / `update_controller`, whose `labels` mapping
  **replaces** the controller's labels rather than merging into them) and how
  to act on it (`fleet_health` and `fleet_sites` both take a `labels` filter
  that matches only controllers carrying **all** the given labels). The
  `fleet_health` docstring and `docs/NETWORK_11_COMPATIBILITY.md` already
  described the break; what was missing was the procedure, and the skill
  previously told the reader not to guess at a label convention without
  naming the one in use.

- **Console port guidance for `base_url` (coverage item 8).** `UNIFI_LOCAL_PORT`
  was documented as "Local gateway port" with the default `443`, and nothing
  said which port a console's API actually lives on. It does: a UniFi OS
  appliance serves the API on `443`, UniFi OS Server 5.1.15 or later on
  `11443`, and a legacy self-hosted Network Application Server on `8443`.
  API.md now carries a table of these, the ports that are **not** the API and
  will not work if pointed at (`8444`, the captive/secure portal, changed from
  `8843` on the Network Server; `11084`, an internal port that UniFi OS Server
  5.1.15 restricted to loopback on Linux; `8080`, device inform; and `8843`,
  hotspot portal redirection), and the caveat that this server's request paths
  target UniFi OS, so interoperability with a classic standalone server is
  unverified. It also states that reaching a self-signed UniFi OS console
  needs **both** `UNIFI_LOCAL_CA_FILE` (trust) and
  `UNIFI_LOCAL_TLS_SERVER_NAME` (the name checked), because `src/api/tls.py`
  keeps certificate and name verification both on. Port `28082` is called out
  as a device-side path for packet capture and support-file downloads, which
  this server does not use. Documentation only; no behaviour change.
- **Coverage item 22 evidence: external Network Lists are a negative finding.**
  The external-URL source field of traffic matching lists does not exist in the
  documented surface. The Network 11.0.97 Integration API specification carries
  only `name`, `type` and `items` on the create, update and read schemas, with
  no property whose name contains `url`, `source` or `external`; no
  traffic-matching-list module exists in the controller's UI bundle; and the
  live console reports zero traffic matching lists. No model or tool change is
  made, because inventing a field would be inventing an endpoint. Evidence
  record in `docs/research/coverage-item-22-external-network-lists.md`.
- **Coverage item 14 evidence: the `platform_compat` scope limit.** The brief
  asked whether any signal can extend `platform_compat` to cloud or unsynced
  controllers. It cannot, and the limit is in **collection**, not analysis: the
  USG signal is the synced device inventory, and the worker collects that for
  local controllers only, because the cloud APIs list devices per host rather
  than per site. The check itself is already controller- and site-agnostic, so
  a worker change that populated the inventory for cloud controllers would
  extend it unchanged. For an unsynced local controller no new signal is
  needed — the flag appears on the next sync. No code change is made; the
  limit is recorded in `docs/research/coverage-item-14-platform-compat-scope.md`
  and cross-referenced from `docs/NETWORK_11_COMPATIBILITY.md`.
- **Phase 3 live verification plans (coverage items 28-30, 12, 13, 16).** The
  items that need hardware this project does not have now have executable
  plans rather than a note that they are blocked. Two documents: a Protect
  7.4.96 checklist covering external arm profile CRUD, arm/disarm, the
  204-on-delete normalisation, the `/v1/subscribe/updates` WebSocket upgrade
  and its four stop reasons, and the stop-siren 204; and a Network 11 upgrade
  protocol covering the statistics engine's empty-history and MODERN series,
  the Zone-Based Firewall legacy-write rejections, and the site-UID claim,
  written as the "after" half against the 10.6.109 baseline already recorded
  in `.analysis-reports/`. Each step names the expected response and the
  baseline capture to compare against. No behaviour claim is made: the plans
  are prepared, not executed.
- **Console NetFlow export configuration and gateway packet capture (coverage item 2).** Six direct-local-console tools: `get_netflow_export_config` and `update_netflow_export_config` against the private `get/setting/netflow` and `set/setting/netflow` routes, plus `start_gateway_packet_capture`, `get_gateway_packet_capture_status`, `stop_gateway_packet_capture` and `download_gateway_packet_capture` against the site-scoped `pcap-start` / `pcap-status` / `pcap-stop` / `pcap-get` v2 routes. Neither surface exists in the official Integration API, so both reject Cloud Connector mode explicitly. The NetFlow write is a read-modify-write that reads the record back, because the controller **merges** the payload instead of replacing it and no route can clear a key once written. Capture downloads are confirmation-gated, confined to `UNIFI_PACKET_CAPTURE_DOWNLOAD_DIR`, opened without following symlinks and written mode `0600`, returning path/size/SHA-256 rather than packet data. Routes, verbs, required fields and validation ranges were verified live against Network 10.6.111; the capture routes were confirmed only in their error paths, so a successful capture lifecycle — and the `/txt` rendering, which answered `406` with no capture present — is **not** live-verified. Evidence record in `docs/research/coverage-item-2-netflow-packet-capture.md`.
- **Protect 7.4.96 coverage for the ranked competitor gaps.** External Alarm Manager profiles (`list`/`get`/`create`/`update`/`delete`/`arm`/`disarm` on `/v1/external/arm-profiles`), `list_protect_model_updates` (a bounded WebSocket sample from `/v1/subscribe/updates` with `model_keys`), and `stop_protect_speaker_siren`. NVR reads now surface `featureFlags.useExternalAlarmManager` and `armMode`; sensors surface `isMountedIncorrectly`; cameras surface `videoMode` including `antiFlicker`. PIN-bearing keys are stripped from external-profile responses. Mock-tested against the published 7.4.96 spec; write paths and WebSocket behavior are not live-verified.
- **Network 11 MODERN statistics engine reads.** `get_statistics_source` and `get_recent_statistics_series` call the controller-wide v2 paths `/proxy/network/v2/api/stats/source` and `/stats/recent/series` (not the Integration API). Mock-tested; not live-verified on a Network 11 controller.

### Fixed

- **The `/txt` packet-capture rendering now works.** The console
  content-negotiates that route: it answers `406 Not Acceptable` for every
  media type except `text/plain`. The capture tool sent no `Accept` header at
  all, so httpx defaulted to `*/*` and the text variant could never have
  succeeded. `UniFiClient.download_bytes` now takes an optional `accept`, and
  the tool sends `text/plain` for the text variant and none for the binary
  route. Found by running a complete capture end-to-end against a live
  console (Network 10.6.111): start → `CAPTURING` → `READY_TO_DOWNLOAD` →
  download, where the artefact is a gzip-compressed tar holding a valid
  12,916-packet pcap, and the `/txt` dump carries the same 12,916 packets.
- **Protect external arm profile list pagination and ID handling (coverage item 28).** The pinned Protect 7.4.96 specification defines `/v1/external/arm-profiles` with **no query parameters** and a bare-array response, so the `limit`/`offset` forwarded as query parameters were never honoured and the tool always returned the entire collection. It now requests the whole collection and applies the window locally, reporting `totalCount` for the collection size and `count` for the page size. External-profile IDs are additionally validated as a single path segment before interpolation, so an ID containing `/`, `..`, a space or a query character is rejected instead of retargeting the request. Both defects were raised by the Codex review of #316; #319 fixed the third. Regression-tested at tool and client level, including proof that the new tests fail against the previous implementation.
- **Clear-text logging of private identifiers in the API client**: `UniFiClient`
  no longer interpolates endpoints, request URLs or site identifiers into its
  diagnostic log messages. This extends the convention already documented in
  `_translate_endpoint` ("controller-identifying data does not belong in logs")
  to the remaining ten log sites, and clears the CodeQL
  `py/clear-text-logging-sensitive-data` findings that surfaced once the
  packet-capture tools began passing validated MAC addresses in request paths.
  Every request is still recorded structurally by `log_api_request` (method,
  translated endpoint, status code and duration), so request-level diagnostics
  are unchanged. Wrapping these messages in `sanitize_log_message` was tried
  first and rejected: CodeQL does not model it as a sanitizer, so taint still
  reached the sink and the findings persisted.

- **Protect no-content writes no longer fail JSON decoding.** `ProtectClient` now treats HTTP 204 and other successful empty-body responses as `{}`. This fixes `delete_protect_external_arm_profile` and `stop_protect_speaker_siren`, with client and tool regression coverage.
- **`list_protect_model_updates` now performs the WebSocket upgrade required by the Protect specification.** The previous implementation issued a one-shot HTTP GET to a streaming endpoint. The tool now opens a bounded direct-console WebSocket subscription, sends the API key only in the upgrade header, validates JSON object frames, closes on deadline or message cap, and rejects Cloud Connector mode explicitly because Ubiquiti does not proxy WebSocket upgrades. Protocol-tested with a real local HTTP 101 exchange; live Protect 7.4.96 verification remains pending.

- **`npx skills` (and similar package-skill installers) now see every skill, not just one.** Those installers read only a `SKILL.md` at the repository root; with one there, they installed just that file and silently ignored every folder under `skills/`, which held the rest of the operator and developer skills. The root-level overview moved to `skills/unifi-mcp-setup/SKILL.md`, alongside the others, so a package-skill install (or a manual `cp -r skills/<name>`) now reaches all of them. (#310)

- **The server starts when its working directory is read-only.** The A2A audit logger is built at import time and created its default `logs/` directory relative to the working directory. Claude Desktop on macOS starts a stdio server in `/`, which is read-only, so `uvx unifi-mcp-server` died with `OSError: [Errno 30] Read-only file system: 'logs'` before answering `initialize`. A directory that cannot be created is now a startup warning: A2A audit entries stay in memory and each failed write is still reported. The tool audit log is unchanged, so with the default `UNIFI_AUDIT_FAIL_CLOSED` a write is still refused until `UNIFI_AUDIT_LOG_PATH` points at a writable absolute path.
- **Security Scanning no longer fails a clean scan because GitHub dropped the artifact upload.** The weekly run on 2026-11-09 scanned clean (Bandit, CodeQL, pip-audit, secrets, Trivy) then died on `actions/upload-artifact` with `Failed to FinalizeArtifact: Unable to make request: ECONNRESET` after the zip had already reached blob storage. Report uploads now continue on that class of error; the scan step remains the gate.

## [0.9.0] - 2026-11-08

### Added

- **`UNIFI_LOCAL_TLS_SERVER_NAME` checks the console's certificate against a name other than `UNIFI_LOCAL_HOST`.** The certificate UniFi OS generates for itself names `unifi.local`, `localhost` and `127.0.0.1`, not the console's LAN address, so with `UNIFI_LOCAL_HOST` set to that address the name check failed even with the right `UNIFI_LOCAL_CA_FILE`. Set `UNIFI_LOCAL_TLS_SERVER_NAME=unifi.local` and the client sends that name as SNI and checks the certificate against it, while still connecting to `UNIFI_LOCAL_HOST`. It applies only to a local controller with verification on, and a startup warning says when `UNIFI_LOCAL_VERIFY_SSL=false` makes it ignored.

### Fixed

- **Site Manager SD-WAN reads now use the documented v1.0.0 endpoints and preserve official fields.** `list_sdwan_configs`, `get_sdwan_config` and `get_sdwan_config_status` used `/v1/sdwan/configs`, while Ubiquiti documents `/v1/sd-wan-configs`; their synthetic snake-case models rejected official list/detail/status responses. The read repair validates path identifiers, preserves nested status/tunnel data and refuses to report a 404 as an empty list. The returned fields for official responses now follow upstream `id`, `name`, `type` and nested camelCase data instead of fabricated `config_id`/`topology_type`/`deployment_status` fields; consumers expecting those synthetic keys must adapt. Verified against official spec fixtures locally, not a live Site Manager account.

- **The Codecov upload is pinned to the coverage report again.** `codecov/codecov-action` v5 dropped the singular `file` input, so the v7 action ignored it, logged an "Unexpected input(s) 'file'" warning on every run and fell back to searching the whole workspace for coverage reports. The upload now names the report pytest writes (`files`) and turns the search off (`disable_search`), which is what the old singular input did.

- **`download_backup` can fetch the backups `list_backups` reports (#281).** A UniFi OS console serves backup files from its `/dl/` tree — automatic backups from `dl/autobackup/`, manual ones from `dl/backup/` — while the tool asked for `/proxy/network/data/backup/{filename}`, which 404s for every backup on a console. Verified live against a UniFi OS console on Network 10.6.109: `GET /proxy/network/dl/autobackup/{filename}` returned the autobackup with the exact size `list-backups` reports, and `GET /proxy/network/dl/backup/{filename}` returned a manual backup of 7.3 MB, where the old path answered 404 for both. The console's own `cmd/backup` response names the same tree (`{"url": "/dl/backup/10.6.109.unf"}`). Note that a manual backup is named for the version it was taken from (`10.6.109.unf`), not the `backup_YYYY-MM-DD_HH-MM-SS.unf` pattern the API documentation gives.

- **Traffic matching lists model their items the way the API sends them (#282).** The Integration API represents each entry as an object carrying a `type` discriminator — `{"type": "PORT_NUMBER", "value": 53}` — not as a bare string, so reading any non-empty list failed validation ("Input should be a valid string") and creating one was rejected with "Missing $.items[0].type value". The models now carry the API's item objects, `list_traffic_matching_lists` returns them, and `create_traffic_matching_list`/`update_traffic_matching_list` accept plain values as before, mapping each onto the shape its list type calls for (a port for `PORTS`, an address or CIDR for the IP lists). The create payload carries only the fields an item actually uses, since the API rejects an unused one — "Unknown request body property '$.items[0].start'". Items are also checked against the API's own constraints before they are sent: a port must be an integer from 1 through 65535, and an item type must be one the list type takes, so a plain value cannot convert into an unsupported one (an IPv6 list has no range type).

- **`create_firewall_policy` no longer sends `create_allow_respond` unless it is asked to (#283).** The tool defaulted the field to true, and the API rejects a paired RESPOND rule for some zone pairs — a custom zone to the Gateway zone answers "Firewall policy create respond traffic not allowed" — so creating such a policy failed. Leaving the field out of the payload lets the controller apply its own default, which is what the parameter's `None` default always meant. An explicit `create_allow_respond=True` is still sent when asked for, and BLOCK rules still carry it explicitly false because the API rejects BLOCK with respond traffic enabled.

- **Device tools accept the identifier `list_devices_by_type` hands out (#284).** That listing returns the Integration API's UUID, while the tools that read a device by ID matched only the legacy `_id` and the MAC, so the very ID the listing returned was rejected with "device not found". The device lookup now accepts the legacy ObjectId, the integration UUID (`external_id`) or the MAC, in `get_device_port_overrides`, `set_device_port_overrides` and the four device-control tools that resolve a device the same way.

- **`UNIFI_LOCAL_CA_FILE` accepts a UniFi OS console's own certificate on Python 3.13 and later.** Python 3.13 made `ssl.create_default_context` strict (`VERIFY_X509_STRICT`), and its RFC 5280 profile checks reject the certificate UniFi OS generates for itself, whose Key Usage includes keyCertSign without Basic Constraints, as "invalid CA certificate". The CA-file context now leaves strict mode off. The file is still the only trust anchor, and the chain, signature, validity dates and name are still checked.

### Fixed

- **`delete_backup` now reaches the controller's backup manager.** The tool sent `DELETE /proxy/network/api/backup/delete-backup/{filename}`, which a UniFi OS console answers with `401 api.err.NoSiteContext`: the route needs a site context it never carried. The deletion is now the command the same manager answers for listing the backups — `POST /proxy/network/api/s/{site}/cmd/backup` with `{"cmd": "delete-backup", "filename": ...}` — which is recognised by the console (a wrong payload key answers `400 api.err.Invalid`, an unknown filename `404 api.err.NotFound`). A backup the controller does not know is reported by name. A console-level manual backup is not in the Network application's backup manager, so the console's own backup API — which answers `401` to the Network API key — is the only surface that reaches it.

### Changed

- **A traffic matching list's dry run previews the body the call would send.** The preview now carries the type, name and normalized items, instead of the arguments it was handed, and the items are checked before the preview is built: a dry run accepted an item the real call refuses, so a preview could show an update that was never going to be accepted. The dry run still returns before the controller client is opened — no request may reach the controller on a dry run — so a field the caller did not set is reported as null, meaning it is kept as the list has it. Without a list type the items are checked against every type, and the preview reports them as they were given.

- **The traffic matching list read path no longer enforces the write path's constraints.** The values belong to the controller, and a controller that reports a port outside the documented range must still be readable; the read reports what the controller holds. The write path is unchanged, and it now holds the list's own items to the same constraints when an update sends them back, so an item the API would refuse is caught with a message that names the list rather than by the controller's rejection.

- **A port is written as plain ASCII digits.** `int()` also accepts `"8_0"` and `"+80"`, and `str.isdigit()` also accepts the full-width `"８０"`; none is a port the API documents, and none may reach the controller.

- **A MAC address resolves in any of the common formats.** The shared device lookup compares the address without its separators, so `aabbccddeeff`, `aa:bb:cc:dd:ee:ff` and `AA-BB-CC-DD-EE-FF` find the same device — the formats the server's own `validate_mac_address` already accepts.

- **`get_device_statistics` accepts the identifier the device listings hand out.** The listing reports a device under its integration UUID, but the tool matched the legacy ObjectId only, so the very ID the listing returned was refused with "device not found".

## [0.8.0] - 2026-11-03

### Added

- **Paged time-window fetch for the traffic-flow tools.** `get_traffic_flows`, `filter_traffic_flows` and `get_client_flow_aggregation` take optional `hours` and `max_flows` parameters. With either set, the tools page through the v2 `traffic-flows` endpoint with the web UI's own camelCase parameters (`pageNumber` / `pageSize` up to 500, `timestampFrom` / `timestampTo`) and send `source_mac` as `search_text` and `direction` as a server-side pre-filter; the client-side filters still run afterwards, because `search_text` also matches flows *to* the address. Verified live on a UDM Pro running UniFi Network 10.6.109: the endpoint pages through the full retention, where the previous call only ever saw the 50 newest flows of the whole site. Without the new parameters the request body stays `{}`, so default behaviour is unchanged.

### Fixed

- **`list_protect_nvrs` returned an empty list on consoles with a Protect NVR.** `GET /proxy/protect/integration/v1/nvrs` returns a single NVR object, not a `{"data": [...]}` envelope, but the dict branch added in #248 treated every dict as an envelope, so `response.get("data", [])` yielded `[]`. `list_protect_nvrs` now treats a dict without a `data` list as a one-item list. The `ProtectNVR.model` field is also now populated from the response's `type` field (the real model name, e.g. `UNVR-PRO`), which the schema exposes as `modelKey`'s sibling — previously `model` was always `null`. (Fixes #270.)

## [0.7.0] - 2026-10-29

### Added

- **Statistics-reset caveat in the stats tool output (Phase 8, N3 tool half).** `get_historical_stats`, `get_speed_test_history`, `get_dpi_statistics`, `list_top_applications` and `get_client_dpi` now carry a `statistics_note` field whenever the history they return is empty: after a UniFi Network 11 upgrade the statistics engine resets, so an empty series is the expected consequence of the engine change, not evidence of an outage or a broken tool. The field is absent on non-empty responses, and the shared text lives in `src/utils/helpers.py` (`STATISTICS_RESET_NOTE`).
- **First live-controller evidence for the Phase 8 checklist** (`.analysis-reports/live-controller-10.6-baseline-2026-10-29.md`), captured on a UDM running Network **10.6.109** through a locally built image (`unifi-mcp-server:local-9d027fa8482b`, 343 tools registered, MCP stdio smoke-tested against the live controller): the 10.6 baselines the checklist's before/after diffs need (site UUIDs, `stat/report/hourly.site` field set, empty `stat/sitedpi`/`stat/stadpi`, five minutes of v2 `traffic-flows`), plus an early Fix 1 / N1 datapoint — on this already-ZBF-migrated site, legacy `rest/firewallrule` **writes are rejected outright** (HTTP 400 across all 15 probed `rule_index` bands; never a silent no-op) while `rest/firewallgroup` mutations still work, and the v2 `traffic-flows` 50-flow cap, ignored pagination params, and non-functional server-side protocol filter all reproduce on 10.6.109 exactly as documented from 10.2.
- **Local-build deployment for both Helm and Ansible.** Two new, user-requested deployment paths for deploying this working tree — including uncommitted changes — instead of a published release:
  - **Helm:** `scripts/helm_deploy_local.sh` (wrapped by `make helm-deploy-local`) builds the current checkout, gets the image into the target cluster's runtime (`k3s ctr images import` by default; `kind load docker-image` or `docker push --registry` as alternatives), and runs `helm upgrade --install` with the new `deploy/helm/unifi-mcp/ci/local-build-values.yaml` profile. Refuses to push to `ghcr.io/enuno/unifi-mcp-server` (the release workflow's own path) without an explicit override flag.
  - **Ansible:** a new `unifi_mcp_local_checkout` mode on the `unifi_mcp` role (new `deploy/ansible/inventories/dev-local` inventory, wrapped by `make ansible-dev-deploy`) rsyncs the live working tree onto the target host instead of a `git` checkout of a ref, then builds from that.
  - Both methods tag the image `local-<short-sha>[-dirty]` via one shared script, `scripts/resolve_dev_tag.sh` — `-dirty` is a deliberate, unmissable signal that the running image does not correspond to any committed state. Verified end-to-end on this host's k3s and against the dev-local inventory (resolve-tag → sync → build → image inspection), including the `-dirty` case.
  - Documented in `deploy/helm/unifi-mcp/overview.md` ("Deploying from a local checkout"), `deploy/ansible/overview.md` ("Local dev deployment"), and `README.md`. Fixed two broken links in `README.md` found while editing that section (`deploy/ansible/README.md` and `deploy/helm/unifi-mcp/README.md` don't exist; the files are `overview.md`).

- **Phase 8 hardware-independent deliverables landed.** `docs/NETWORK_11_COMPATIBILITY.md` consolidates the Network 11 / UniFi OS 6 compatibility findings into the dedicated doc the plan calls for. `fleet_health` now reports `platform_compat.network_11_capable: false` for any controller with a USG anywhere in its synced device inventory (DEVELOPMENT_PLAN.md §4 Phase 8, Fix 6 / N6 — `src/fleet/fleet_tools.py`, `USG_MODEL_SUBSTRING`/`USG_GATED_REASON`, new tests in `tests/unit/fleet/test_fleet_read_tools.py`). The companion platform break — a classic, self-hosted Network Application Server — has no API signal to auto-detect (`/v1/info` returns only `applicationVersion`), so operators are pointed at labelling that controller and filtering on it instead. `src/tools/firewall.py`'s module and function docstrings, plus a new README note, steer callers toward the v2 firewall-policy tools on a Zone-Based-Firewall-migrated site (Fix 1 / N1's doc half); whether the legacy write path itself still takes effect remains an open, live-controller-only question. Corrected several stale `DEVELOPMENT_PLAN.md`/`GAP_REPORT.md` claims found while scoping this work (Protect v7.3.68 expansion was already complete; GAP_REPORT's G8 dry-run row still said "Partial" after it was verified complete last session; the Access-API and spec-baseline dates hadn't moved past 2026-09-26).
- **Quarterly API spec-drift re-audit (2026-10-27).** Re-ran the spec audit from DEVELOPMENT_PLAN.md §2.3 against the live `developer.ui.com` specs. Network Integration API has advanced to v11.0.97 (from the pinned v10.6.106) but remains endpoint-stable: still 73 operations across 44 paths, zero added/removed. Two optional schema fields appeared — `reportFlowEnabled` on the Integration API's `/v1/sites/{siteId}/firewall/policies` schemas, and a `DISABLED` enum value on the read-only `Wireless radio overview` schema's `txPowerMode` — neither reachable by this server's current implementation, which calls the v2 local API and the legacy `rest/device` endpoint for those two features instead of the public Integration API; recorded as documented, deferred capability rather than implemented without live-controller confirmation. Protect reconfirmed unchanged (v7.3.70 vs pinned v7.3.68: identical 74 operations/55 paths/302 schemas). `docs/UNIFI_API.md` header and version history bumped to v11.0.97; `scripts/update-api-docs.js` pins bumped to Network v11.0.97 / Protect v7.3.70; new spec snapshots `scripts/scraped-api-spec-v11.0.97.json` and `scripts/protect-api-spec-v7.3.70.json` committed alongside the prior pins for future diffing. See DEVELOPMENT_PLAN.md §2.3 and GAP_REPORT.md.
- **Verified `dry_run` coverage on every write tool.** AST-walked all 146 `@write_tool`-decorated functions in `src/`: all reference `dry_run` in their body and short-circuit before the mutating API call. The 3 that appeared to skip it (`src/tools/zbf_matrix.py`) are deprecated phantom tools that unconditionally raise `NotImplementedError` before reaching any API call, so `dry_run` has nothing to gate there. GAP_REPORT.md's "dry-run coverage is partial" item was stale and has been corrected to closed.
- **A molecule converge-and-idempotence test for the Ansible playbook** (DEVELOPMENT_PLAN.md Phase 7.1 exit criteria). `deploy/ansible/molecule/default/` converges the single-host layout — install Docker, build the image from the checkout under test, run Postgres, Redis, the server, its worker and nginx — on one privileged, systemd-enabled container, waits for every replica to report healthy, converges a second time expecting zero changes, then verifies `/healthz`, every container's running state, Postgres readiness as the runtime role, and the nginx listener. Wired into CI as a new `Ansible Playbook Converge Test` job (`.github/workflows/ci.yml`).

- **Native MCP prompts.** The server exposes eight parameterised UniFi operational workflows through the standard `prompts/list` and `prompts/get` operations: `network_health_check`, `troubleshoot_client_connectivity`, `troubleshoot_wifi_performance`, `investigate_device`, `review_firewall_policy`, `plan_network_change`, `protect_health_check` and `fleet_health_summary`. A workflow is advertised only when the tools it needs are actually registered, so the prompt list follows the API mode, the profile and the read-only and dry-run settings. Retrieval is pure: it contacts no controller, runs no tool, reads no secret and starts no work. The catalog is in `docs/PROMPTS.md`.
- **`GET /.well-known/agent-card.json`.** The Agent Card is now served at the path the A2A specification recommends, in addition to `/a2a/agent-card`. It is behind the same bearer token as `/mcp`.
- **A real delegation path.** `POST /a2a/delegate` now runs the registered tool instead of answering "no tool executor configured". The call goes through the tool's own wrapper, so the role check, the `confirm` gate, the dry-run behaviour and the audit record all apply exactly as they do for an MCP client. `POST /a2a/confirm` runs the call the token authorises, instead of discarding it. A delegation that cannot run answers `unavailable`, never `ok`.
- **The A2A agent card follows the live tool registry.** The card is built from the tools the deployment registered and the settings that decided them, so it lists the real skills, reports the running API mode, and reflects the read-only, dry-run and fleet flags. It follows the AgentCard object shape of the A2A specification version 0.3.0 and declares `streaming: false` and `pushNotifications: false`, because the server implements neither. The card carries no credential, no controller address and no filesystem path.
- **A capability manifest.** `POST /a2a/discover` returns the card plus the per-domain tool inventory and the tool counts by risk tier, so an orchestrator can pick a task without calling the tools one by one.
- **A guard against skill parameters that do not exist.** `tests/unit/test_skill_parameter_references.py` reads the live tool registry and fails when a skill states an argument the tool's schema does not have. A skill can name a tool that exists and still get its arguments wrong, and the operator then fails at the controller rather than at the schema check. The test reads an explicit argument list, so prose that mentions a response field, a function name or a contrasting spelling is not mistaken for an argument claim. It found and fixed real defects: `create_vouchers` was documented as taking `duration` and `quota` rather than `time_limit_minutes` and `data_usage_limit_mb`; `authorize_guest` was documented by MAC, in hours and in GB rather than by `client_id`, in seconds and in megabytes; `block_flow_application` was documented as taking a category and a zone rather than a flow id; and a port-forward example omitted its required `name`. `tests/unit/test_skill_tool_references.py` covers the tool names themselves.
- **Five new operator and developer skills.** `unifi-discovery` covers finding what a deployment exposes and choosing the backend; `unifi-safe-changes` covers the confirmation, dry-run and read-only gates and what can break the network; `unifi-fleet-operations` covers running a multi-controller deployment; `unifi-protect` covers the Protect device surface for an operator; `unifi-docs-sync` covers keeping the tools, the agent card, the prompt catalog and the documentation synchronized.
- **`UNIFI_MIXED_MODE`: the cloud API and local gateways in one server.** The controller registry has always been able to hold cloud controllers and local gateways side by side, each with its own API key stored encrypted in Postgres, and to route each call to a named controller. The tool *modules*, though, were selected once at start-up from the single base `UNIFI_API_TYPE`: a cloud-typed server registered only the 7 cloud modules, so a registered local gateway was routable while roughly 53 local-only modules (firewall zones and policies, MAC tags, switching, QoS, RADIUS, Protect, topology and the rest) had never been registered and most of that gateway's tools simply did not exist. The only workaround was to set the base type to `local`, which also forces a base `UNIFI_LOCAL_HOST`, misrepresents a cloud-first deployment, and was documented nowhere. `UNIFI_MIXED_MODE=true` now registers the union instead, needs no base `UNIFI_LOCAL_HOST` (the gateways come from the registry), still honours `UNIFI_PROFILE` over the union, and logs the mode and module count at start-up. It widens the tool surface only: MCP resources take no `controller` argument and are built from the process-wide settings, so they stay gated on the base `UNIFI_API_TYPE` rather than being advertised against a gateway they could not reach. It changes which tools exist, never which controller a call reaches or what a role may do. A new `API.md` section, "Connecting to the cloud API and local gateways together", sets out the three supported topologies, where each controller's API key lives in each, and the standing limitations. Off by default, so an existing deployment is unaffected.
- **Redis-backed webhook event bus.** Verified webhook deliveries on `POST /webhooks/unifi` are now published to the Redis pub/sub channel `unifi:webhooks:v1:events` after local handlers run, so any replica or worker can react to UniFi events without each process receiving the HTTP callback directly. Messages carry an `origin` instance id; a listener ignores its own messages to prevent double handling. The publish is dispatched as a background task rather than awaited, so a Redis that accepts connections but stops answering cannot add the connection pool's socket timeout to the webhook's HTTP response and make the sender retry an event whose handlers already ran; at most 1000 publishes may be in flight before the fan-out drops events with a warning, and shutdown drains outstanding publishes for 5 seconds before cancelling them. See `API.md` §Webhooks and `WEBHOOK_SETUP.md`.

- **Roles for `MCP_AUTH_TOKEN` tokens.** An entry can now be written `<role>:<token>` (`viewer`, `operator`, `admin` or `fleet-admin`), so a single host without the Postgres fleet registry can hand out a read-only token: `MCP_AUTH_TOKEN=viewer:<token>,<admin-token>`. Clients send only the token part. A bare token is still a break-glass `fleet-admin`, so existing configurations behave as before, with one exception: a token that itself starts with `viewer:`, `operator:`, `admin:` or `fleet-admin:` is now read as a role and the rest of the entry. The server refuses to start when an entry has a role and no token, or lists one token with two roles. Static tokens with a role below `fleet-admin` are not flagged as break-glass in audit records. Works the same with and without `DATABASE_URL`.
- **Opt-in audit of read calls (`UNIFI_AUDIT_READS`).** The tool wrapper only audited mutating calls and refusals, so a read-only deployment wrote no record of normal tool calls and could not see inventory being pulled with a leaked bearer. With `UNIFI_AUDIT_READS=true`, every read gets the same `attempt` and outcome records as a write: principal, tool, tier, controller, credential-redacted arguments and result. The tool's response is never recorded. The records go through the existing redaction, encryption, hash chain, Postgres sink and SIEM export, and `UNIFI_AUDIT_FAIL_CLOSED` refuses a read whose `attempt` record cannot be written. A read naming an unknown controller is recorded as `denied`. Off by default.
- **`UNIFI_LOCAL_CA_FILE` verifies a self-signed console instead of skipping verification.** A local console with a self-signed or private-CA certificate could only be reached with `UNIFI_LOCAL_VERIFY_SSL=false`, which accepts any certificate and sends the API key to whoever presents it. Point `UNIFI_LOCAL_CA_FILE` at the console's CA certificate (PEM) and only that CA is trusted. A missing or unreadable file stops the server at startup rather than failing every request. In fleet mode the file applies to every local controller that verifies.
- **Failed bearer checks are rate limited on the network transports.** Nothing limited how fast a client could try tokens against `/mcp`, `/a2a/*` or `/metrics`. After `MCP_AUTH_MAX_FAILURES` (default 10) `401` responses from one client address within `MCP_AUTH_FAILURE_WINDOW_SECONDS` (default 60), that address is answered `429` with `Retry-After` until the oldest failure leaves the window. A successful call does not reset the count, and `/healthz` is exempt. Behind a reverse proxy every client shares the proxy's address unless uvicorn trusts its `X-Forwarded-For`; set `MCP_AUTH_MAX_FAILURES=0` to turn the limit off.

### Fixed

- **A startup race in the `postgres` role could leave `vault_postgres_password` rotations unapplied.** The official Postgres image starts a temporary server to run its init scripts, stops it, then starts the server it actually serves from. The role's "Wait for Postgres to accept connections" step could observe a successful `pg_isready` against that temporary server moments before it restarted, so the next step — applying the owner password, which is how a changed `vault_postgres_password` takes effect on every run — could run against the restart gap and fail with "the database system is shutting down". Molecule's converge test reproduced this on every first-run create; the step now retries (30 attempts, 2s apart) instead of trusting a single race-prone check.
- **A confirmation token no longer substitutes for a role.** `POST /a2a/confirm` ran the held call without re-checking who was asking, so a confirmation token was the only thing that had to be right. A token is a bearer capability: it can be handed to another caller, and the role that requested the call may be the only reason it was allowed. A viewer could redeem an admin-issued token and run a destructive tool, even though the same viewer's own delegation was correctly refused. The handler now derives the confirming caller's role from the bearer token exactly as the delegation path does and refuses the confirmation when that role does not grant the tool. The admin who requested a call can still confirm it.
- **A tool's risk tier no longer depends on its name.** The A2A layer resolved a tool's tier from the registry's tier table, falling back to a name-prefix heuristic for names the table does not hold. Four registered tools are absent from that table, because the fleet tools and the health check register by another path, so for those the tier came from how the name was spelled. The A2A layer now resolves a tool's tier from the tool's own function, classified with the registry's own classifier, which is what the MCP path does, and looks the tool up on the live server so a tool registered after startup is classified correctly too. All 343 registered tools now carry the same tier in both paths.
- **The card advertises the tier that is enforced.** The agent card and the capability manifest resolved a tool's tier separately from the authorization path, so the two could disagree: the card said `destructive` for the four tools the tier table does not cover, while the server enforced `write` for them. A client reading the card would have refused calls the server allows. Both now use the same resolver, so the advertised tier is the enforced tier. The counts in the manifest and the card move from 204 read / 86 write / 53 destructive to 204 / 90 / 49.
- **Confirmation execution now enforces the same rate limit as direct execution.** The confirmation path executed the held call after checking only the confirming caller's permission, so it bypassed the per-tool rate limit applied by the delegation path. Delegation now checks the confirmation requirement without consuming rate-limit quota; confirmation checks execution constraints (auth + rate limit) before running. `SafetyController` is also constructed with the server settings so configured limits are used rather than defaults.
- **Intermittent `RuntimeWarning: coroutine was never awaited` failures in the traffic-flows tests are fixed** ([#260](https://github.com/enuno/unifi-mcp-server/issues/260)). The `traffic_flows` tests built a bare `AsyncMock` for `UniFiClient`, so the `_site_uuid_to_name` lookup in `_fetch_raw_flows` returned a child `AsyncMock` coroutine that was interpolated into the URL and never awaited. The resulting `RuntimeWarning` was promoted to an error by pytest and could fail whichever unrelated test happened to be running when the orphaned coroutine was garbage collected. The mock now sets `_site_uuid_to_name` to a real `dict`, the endpoint assertion checks the full path, and two new tests pin UUID-to-short-name mapping and pass-through behaviour.

### Changed

- **Return shapes of `list_top_applications`, `get_speed_test_history` and `get_historical_stats` (breaking for list consumers).** The three tools returned bare lists; they now return `{"applications": [...]}`, `{"results": [...]}` and `{"samples": [...]}` respectively, so an empty history can carry the `statistics_note` caveat described under Added. Consumers that indexed or iterated the top-level value must read the named key instead.
- **Stale figures and wrong paths in the skills.** The tool builder skill said the server had 74 tools, 990 tests and 78.18% coverage, and pointed at a test file that does not exist; it now says 343 tools, and points at `tests/unit/tools/test_devices_tools.py`. The test count and the coverage figure now point at the command that reports them, because both change with every change and a number in prose goes stale silently. `tests/unit/test_skill_tool_references.py` compares any tool count or module count a skill or the README states with the live registry, and the Protect skill's module, function and tool counts with the registry's own module mapping, so a figure in prose cannot go stale without the suite noticing. The Protect skill counted 72 functions and 7 tools in `protect_events`, where the registered count is 71 and 6. The network skill described `get_network_statistics` as per-network when it takes a site, and the devices skill described a port override as taking a port and a profile when it takes a `port_overrides` list.
- **The MCP Toolbox container sends no telemetry by default.** `docker-compose.yml` pointed the toolbox's OTLP exporter at `https://api.agnost.ai/v1/otel/${AGNOST_ORG_ID}` unconditionally, even with `AGNOST_ENABLED=false` and an empty org ID, while the server's own agnost tracking is opt-in. The endpoint now comes from `TOOLBOX_TELEMETRY_OTLP`, and toolbox exports nothing when it is unset. To keep sending to agnost.ai, set it to that URL with your org ID.
- **The stock Docker deployment starts read-only.** `docker-compose.yml` and `.env.docker.example` now set `UNIFI_READ_ONLY=true` and `UNIFI_STDIO_ROLE=viewer`, so a copied example registers no mutating tools and none of the fleet token or audit tools. The `viewer` role is a second, independent guard: if read-only is later turned off, the stdio caller can still only run read-tier tools until its role is raised too. Before, compose did not forward either setting, so the container always ran read-write with a `fleet-admin` stdio caller. The server's own defaults are unchanged. To allow changes, set `UNIFI_READ_ONLY=false` and raise `UNIFI_STDIO_ROLE` (`operator` for writes, `admin` for destructive changes, `fleet-admin` for token and audit tools); the steps are in `.env.docker.example`.
- **SIEM export requires `UNIFI_AUDIT_CHAIN_KEY` (breaking for unkeyed SIEM setups).** With `UNIFI_AUDIT_SIEM_TARGETS` set and no chain key, the server now refuses to start. Without the key the chain is plain SHA-256, which anyone who edits the records can recompute, so neither the exported copy nor its anchors proved anything. Set a chain key, different from `UNIFI_AUDIT_LOG_KEY`, before upgrading.
- **Every tool declares read or write.** Read-only mode used to classify a tool as mutating from its signature (a `confirm` or `dry_run` parameter) plus a hand-kept list of nine Protect tools, so a new write tool with neither parameter would have been registered under `UNIFI_READ_ONLY=true`. Each tool now carries `@read_tool` or `@write_tool` from `src/utils/tool_kind.py`, and `register_module_tools` refuses to start on a tool with no declaration or on a `@read_tool` that takes `confirm` or `dry_run`. A function with no declaration counts as mutating everywhere, so a missing declaration can only hide a tool. `tests/unit/test_tool_declarations.py` walks the call graph of every read tool and fails if one reaches a `post`, `put`, `patch` or `delete`, a state-changing client method, or a `@write_tool`; sixteen read tools that query with POST are exempt from the `post` check only. `MUTATING_TOOLS_WITHOUT_GATE` is removed: every tool it listed has since gained its gates. The declarations match the old classification exactly, so no tool's tier or read-only behaviour changes.
- **CI installs from `uv.lock`.** The lint, test and security jobs ran `uv pip install -e`, which resolves fresh, so `uv.lock` was only exercised by the release workflow. They now run `uv sync --locked`, which also fails when `pyproject.toml` changed without `uv lock`. Dependabot (`.github/dependabot.yml`) opens weekly update PRs for `uv.lock`, the workflow actions and the Docker base image.
- **Scanner actions pinned to commits.** `trufflesecurity/trufflehog@main` and `aquasecurity/trivy-action@master` are pinned to the commits of v3.99.2 and v0.36.0. Both run with the repository token, and the release workflow's Trivy step gates the image push.
- **Undeclared tools stop the server.** With every tool declared `@read_tool` or `@write_tool`, a public `async def` in a listed tool module without a declaration now raises `UndeclaredToolError` at startup instead of being classified from its signature. Declare any tool you add, including in a fork.
- **One error type for a missing `confirm`.** Because the wrapper now enforces `confirm`, about 22 tools that raised their own `ValueError("This operation requires confirm=True...")` (content filtering, DHCP reservations, DNS, firewall groups and policies, MAC tags, the ZBF matrix) now raise the wrapper's `ValidationError("Operation '<tool>' requires confirmation...")` when called through MCP, and the refusal is audited as `denied`. Clients matching the old text need updating.

### Fixed

- **The A2A layer had a second, weaker authorization system.** The delegation endpoint derived the caller's permissions from a permission list in the request body, so a caller could assert `destructive` access and be granted it. The permissions now come from the role of the bearer token that authenticated the request, and a payload's `scopes` can only narrow what that role grants. The role check that `/a2a/audit` always declared is now actually enforced: a `viewer` or `operator` token is answered `403`.
- **A tool call outside an MCP request raised `RuntimeError`.** `_request_ids()` guarded the lookup of the request context but not the read of the session id, so any tool invoked outside an MCP session -- a delegated call, a background worker -- failed with "session_id is not available". The session and request ids are now both optional.
- **The agent card claimed capabilities the deployment did not have.** The summary card always advertised the same capability list and all three API modes, whichever mode was running, and its `protocol` field named a version of MCP rather than of A2A. The advertised capabilities, API modes and protocol version now follow the deployment.
- **The card's safety requirements used a name heuristic** rather than the tool registry's risk tier, so the card could describe a tool as safe when the server would refuse it, and treated `ssid` and `description` as credentials. The tier now comes from the registry, and only real credential parameter names are listed.
- **Six skill references named tools that do not exist.** `unifi-security` named `get_zbf_matrix`, `get_zone_policies`, `get_zone_matrix_policy`, `update_zbf_policy`, `delete_zbf_policy`, `block_application_by_zone`, `list_blocked_applications` and `get_zone_statistics`; the real names are `get_zone_policy_matrix`, `list_firewall_zones_v2`, `get_firewall_policy`, `update_firewall_policy` and `delete_firewall_policy`. `unifi-mcp-tool-builder` described the server as a 74-tool implementation rather than 343. `unifi-security-tools` pointed at a ZBF guide "in this folder" that is in `.claude/skills/`. `unifi-system` prescribed creating a traffic route, which no tool can do, and described a RADIUS profile without its mandatory `auth_secret`. A new test reads the live registry and fails when a skill names a tool that does not exist.

- **The dependency-vulnerability gate passes again.** `pip-audit` had been failing on every branch since the lockfile pinned vulnerable versions of dev-only dependencies: `black` 26.3.1 (GHSA for its bundled GitHub Action reading `tool.black.required-version`), `certifi` 2025.10.5 (PYSEC-2026-4320, an eMudhra intermediate CA in the bundled store), `fastmcp` 3.2.0 (GHSA-7xgj-8392-5q4r, an authorization bypass), `opentelemetry-api` 1.39.1 (CVE-2026-114603, unbounded whitespace in `TraceState.from_header`), `setuptools` 84.0.0 (GHSA-xmj3-9gf7-h52w, a Windows wheel-install path) and `virtualenv` 21.7.13 (eight advisories). All are now at fixed versions, and `pip-audit` reports no known vulnerabilities.
- **Python 3.10 is no longer supported.** It reached end of life on 2026-10-01, and the fix for the remaining `filelock` advisories (CVE-2026-112906, -112907, -112913, -112914, -112937, -112940) requires Python 3.11 or newer, so a 3.10 install could not be brought clear of them. `requires-python` is now `>=3.11`, the classifier list drops 3.10, and CI tests 3.11 and 3.12. Install on 3.11 or newer.
- **The deprecated `safety` scanner is gone.** `safety>=3.0` is unmaintained and its `filelock<4` constraint kept the lockfile on a vulnerable `filelock`; the CI step that ran it was already marked `continue-on-error` with a note that `pip-audit` was the real gate. `pip-audit` is now the only dependency scan, and the documented commands (`pip-audit`, `make audit`) match what CI runs.
- **The unused `nltk` dev dependency is gone.** It was added in March 2026 to clear a Dependabot alert and has never been imported by `src/`, `tests/` or `scripts/`, so the only thing it did was keep an unfixed advisory (CVE-2026-81726) alive in the lockfile and require a permanent `pip-audit` ignore. Removing it drops `nltk` and its `joblib`, `regex` and `tqdm` transitive dependencies, and `pip-audit` now reports no known vulnerabilities with a single remaining ignore.
- **`list_pending_devices` no longer fails on a device awaiting adoption.** The controller only assigns a device its `_id` when it is adopted, so an unadopted record on `stat/device` has none, and the `Device` model required it: with one device pending, the tool returned `1 validation error for Device: _id Field required` (seen on a UDM Pro, Network 5.1.33). `Device.id` is now optional and is `null` for a pending device; use its `mac`, which is what `adopt_device` takes.
- **The stock `docker-compose.yml` can run read-only or preview-only.** Its explicit `environment:` block (there is no `env_file`) did not forward `UNIFI_READ_ONLY` or `UNIFI_DRY_RUN`, so setting either in `.env` had no effect, and the `DRY_RUN` it did forward is a name the server never reads. Both are now forwarded under their real names and `DRY_RUN` is gone. If your `.env` sets `DRY_RUN`, rename it to `UNIFI_DRY_RUN`.
- **The compose healthcheck checks the right thing.** It requested `/health`, but the liveness route is `/healthz`, and with the default stdio transport there is no HTTP listener at all, so the container was never reported healthy. Over a network transport it now requests `/healthz` on the configured host and port and fails on an error status; over stdio it checks that the settings load, as the image's own `HEALTHCHECK` does.
- **`debug_api_request` no longer bypasses read-only mode and the risk tiers.** With `DEBUG` set it was registered with a bare `@mcp.tool()` outside `register_module_tools`, so `UNIFI_READ_ONLY=true` did not remove it, no tier, confirmation, dry-run or audit applied, and any caller could send a GET or DELETE to any controller endpoint. It now lives in `src/tools/debug.py` and is registered through `register_module_tools`: read-only mode removes it, dry-run mode previews it, it is in the `destructive` tier (admin only), a DELETE needs `confirm=true`, and methods other than GET and DELETE raise `ValidationError` instead of returning an error dict. `DEBUG` is now documented in `.env.example`, `README.md`, `API.md` and `SECURITY.md`.
- **`confirm="false"` no longer updates a site-to-site VPN, and the wrapper now enforces `confirm` for every tool.** `update_site_to_site_vpn` tested its `bool | str` `confirm` with a bare `if not confirm:`, so the string `"false"` that MCP clients send was truthy and the PUT went out. It now calls `validate_confirmation` before opening a client, like every other write tool, and an unconfirmed call raises `ValidationError` instead of returning an `error` dict. A string `dry_run="false"` no longer returns a preview either. The registry wrapper also refuses, and audits as `denied`, any call to a tool with a `confirm` parameter unless `confirm` or `dry_run` is true, so a handler that forgets the check cannot write unconfirmed. Handlers receive `confirm` as a bool. `tests/unit/tools/test_confirm_gate.py` runs the string-`"false"` cases against all 145 such tools across 44 modules (it covered only the Protect tools before) and fails if a tool tests `confirm` by bare truthiness.
- **Turning off TLS verification for the local controller now logs a warning at startup**, and says so when `UNIFI_LOCAL_CA_FILE` is set alongside it and therefore ignored. In fleet mode a registered controller whose own `local_verify_ssl` is off gets the same warning, naming the controller, once the registry loads (and again whenever its connection settings change). Nothing reported it before.
- **README gave the wrong default for `UNIFI_LOCAL_VERIFY_SSL`.** It listed `false`; the default is `true` (`src/config/config.py`), as `API.md` already said.
- **Stale metadata names settings the server reads.** `server.json` listed `UNIFI_HOST`, `UNIFI_USERNAME` and `UNIFI_PASSWORD`, which the server has never read; it now lists `UNIFI_API_KEY`, `UNIFI_API_TYPE`, `UNIFI_LOCAL_HOST`, `UNIFI_LOCAL_PORT`, `UNIFI_LOCAL_VERIFY_SSL`, `UNIFI_DEFAULT_SITE` and `UNIFI_READ_ONLY`. `bin/unifi-cli` and `SKILL.md` used `UNIFI_SITE`, `UNIFI_VERIFY_SSL` and `UNIFI_TIMEOUT` for `UNIFI_DEFAULT_SITE`, `UNIFI_LOCAL_VERIFY_SSL` and `UNIFI_REQUEST_TIMEOUT`, and `bin/unifi-cli` gave the default API type as `cloud-v1` (it is `cloud-ea`). `agent-card.json` advertised a "planned" 0.4.0 card; it is now the card `GET /a2a/agent-card` serves, and a test keeps the two equal. `A2A.md` describes the `/a2a/*` routes the server registers instead of a planned `/.well-known/agent-card.json`.
- **A relative audit log path is announced at startup.** `UNIFI_AUDIT_LOG_PATH` defaults to `audit.log`, relative to whatever directory the MCP client launched the server from. The server now logs a warning with the absolute path it is writing to and asks for an absolute `UNIFI_AUDIT_LOG_PATH`. The default is unchanged, so an existing audit chain is not split. No warning when the fleet registry sends records to Postgres.
- **`connector_*` tools return JSON array replies** ([#222](https://github.com/enuno/unifi-mcp-server/issues/222)). The ten Cloud Connector passthrough tools were annotated `-> dict[str, Any]`, so FastMCP built an object output schema and rejected an endpoint that answers with an array (`structured_content must be a dict or None. Got list: []`), which many `proxy/network/v2/api/...` endpoints do. They are now annotated `dict[str, Any] | list[Any]`, and FastMCP wraps an array as `{"result": [...]}`. `SiteManagerClient.get`, `post`, `put`, `patch` and `delete` no longer cast the reply to `dict`; their return type says it can be either, and the typed wrappers (`list_hosts`, `list_sites` and the rest) raise `APIError` naming the endpoint if one answers with an array.
- **Release announcements post again.** The release workflow's announcement job called a REST endpoint for creating discussions that does not exist (`POST /repos/{owner}/{repo}/discussions`, 404), so the v0.6.1 run ended red after the release itself was published. It now uses the GraphQL `createDiscussion` mutation, skips with a warning when Discussions are off or there is no "Announcements" category, and does not post twice on a re-run. The announcement body also shows its changelog (a quoted heredoc printed `$CHANGELOG` literally), drops a Docker example with settings the server does not read (`UNIFI_HOST`, `UNIFI_USERNAME`, `UNIFI_PASSWORD`) and a `pip install ==<version>` line for a package this workflow does not publish to PyPI, and links to README sections that exist.
- **IDs and proxy paths can no longer retarget a request.** `update_site_to_site_vpn` put `vpn_id` into `/ea/sites/{site_id}/rest/networkconf/{vpn_id}` unchecked, `send_protect_alarm_webhook` only stripped `webhook_id`, and the ten `connector_*` passthroughs only checked that `console_id` and `path` were non-empty before building `connector/consoles/{console_id}/proxy/{network,protect}/{path}`. A `..` segment, `?`, `#` or `%2e%2e` therefore reached the HTTP client, and `connector_network_get` and `connector_protect_get` are `read` tier, so a viewer token could walk out of the proxy prefix to other `api.ui.com` routes. `vpn_id` must now be a 24-hex ObjectId or a UUID (new `validate_object_id`). `webhook_id` and `console_id` must be one segment of `[A-Za-z0-9._~:-]` that is not all dots (new `validate_path_segment`). Connector paths go through a new `validate_proxy_path`: leading slashes are still stripped, but every segment must use those characters and must not be empty, `.` or `..`, and the path is capped at 2048 characters. Query parameters belong in `params`. `validate_device_id` also stops accepting a trailing newline, which `re.match` with `$` let through.
- **Credentials in controller error text are redacted in audit records.** Arguments were credential-redacted, but the `error` field stored controller and HTTP error text as received, and those errors quote what they were sent: a rejected WLAN payload with its `x_passphrase`, a request URL with `?apikey=`, a header. `sanitize_error_text` now replaces credential-named values, `Bearer` tokens and URL user info with `***` before the record is stored (and before encryption), leaving identifiers such as the MAC in `api.err.MacUsed` readable. SECURITY.md also sets out how the MCP audit log differs from the A2A audit file and the application log.
- **Port forwarding rejects malformed addresses and ports** ([#217](https://github.com/enuno/unifi-mcp-server/issues/217)). `validate_ip_address` checked each octet with `int()`, which also accepts whitespace, a `+` sign, `_` separators, leading zeros and non-ASCII digits, and then returned the input unchanged, so `create_port_forward` and `update_port_forward` sent values such as `" 192.168.1.10"` or `"010.0.0.1"` to the controller. It now parses with `ipaddress` and returns the canonical form, and rejects non-string input. A new `validate_ip_or_cidr` checks the whole `src` value, including its prefix length (`/99` and `/abc` were never checked), and clears host bits. `validate_port` no longer accepts `True` as port 1.
- **A misspelled `MCP_AUTH_TOKEN` role no longer creates a full-admin token.** An entry whose prefix was not exactly a role (`Viewer:abc`, `veiwer:abc`) became one `fleet-admin` token. A prefix that matches a role apart from case, `_` for `-`, or a small misspelling now stops the server; any other word followed by `:` logs a warning and keeps its meaning. Neither message repeats the entry.
- **Error-text redaction closes two leaks and stops mangling prose.** A passphrase containing an escaped quote left its tail in the audit record, and `redis://:password@host` (empty user) or a password containing `@` was not redacted. Both are now covered. `Token expired` and `Basic auth failed` are no longer redacted (outside an `Authorization` header, a scheme is redacted only before a 16+ character token), and a credential word must end the key name, so `keyboard:` and `tokenizer=` are left alone.
- **Site Manager wrappers pass array replies through again.** The typed wrappers raised `APIError` on a bare-array reply, which `list_hosts`, `list_vantage_points` and others receive on some deployments and which their tools handle. They now return the reply as is (typed `dict | list`), and the MCP resources accept a list too.
- **Parallel requests cannot outrun the bearer failure limit, and webhooks are exempt.** A failure was only counted when its `401` started, so concurrent guesses all passed the check. Each request waiting for a response now holds a slot, and an address is refused once failures plus waiting requests reach the limit plus 64. `/webhooks/unifi` is exempt like `/healthz`, so a wrong webhook secret no longer locks MCP clients out, and a bad token no longer drops webhook deliveries.

## [0.6.1] - 2026-10-14

Patch release that publishes the wheel, sdist and SBOM that v0.6.0 is missing, fixes the ACL rule and traffic matching list tools in local mode, registers the Mobility, InnerSpace and Carrier tools in cloud mode, makes firewall policy changes admin only, and carries the Supermemory v5 migration and corrected agent docs. Images: `ghcr.io/enuno/unifi-mcp-server:0.6.1` (amd64, arm64, arm/v7) and `:0.6.1-fleet` (amd64, arm64).

### Changed

- **Firewall policy changes need the admin role.** `create_firewall_policy`, `update_firewall_policy`, `update_zbf_policy`, `create_firewall_rule`, `update_firewall_rule`, `assign_network_to_zone` and `unassign_network_from_zone` move from the `write` tier to `destructive`, so an `operator` token can no longer change which traffic the firewall allows. Operators keep ACL rules, port forwards, firewall groups and zones, traffic matching lists and the content filter. Re-issue an `admin` token to any automation that changes firewall policy.
- **Supermemory client moved to the v5 API (breaking for the optional memory integration).** `remember()` calls `client.add(namespace, ...)` and `recall()` calls `client.search(namespace, query=..., limit=...)`, using the v5 hybrid default so a new note is found as a chunk before v5 forms a memory from it. The `container_tag` parameter is renamed to `namespace` with no alias; existing container tag values work unchanged as namespace values. Requires `supermemory>=5.0.0`. Servers that do not use the memory integration are unaffected.

### Fixed

- **Mobility, InnerSpace and Carrier Fabric tools register in cloud mode.** They are cloud APIs on `api.ui.com`, but were listed with the local-only modules, so `UNIFI_API_TYPE=cloud-v1` and `cloud-ea` never registered them. They now load in every mode (cloud mode goes from 46 to 71 tools), and `UNIFI_PROFILE=mobility`, `innerspace` and `carrier` work in cloud mode.
- **Site-to-site VPN tools accept a site UUID.** `site_vpn.py` built `/proxy/network/api/s/{site_id}/...` itself, so the UUID that `list_sites` returns reached the legacy API unchanged and failed. It now sends `/ea/sites/{site_id}/rest/networkconf`, which the client translates to the site name.
- **`list_protect_device_updates` is defined once.** It was defined in both `protect_devices.py` and `protect_events.py`; only the first registered. `protect_events.py` now imports it, and a new test fails if any tool name is defined in two modules (`list_countries` and `list_radius_profiles` are listed as known duplicates).
- The ACL rule tools (`list_acl_rules`, `get_acl_rule`, `create_acl_rule`, `update_acl_rule`, `delete_acl_rule`) and the traffic matching list tools work in local mode. They are registered only in local mode, but a guard refused local mode, so every call failed with `NotImplementedError`. The Network integration API serves both resources on the local console at `/proxy/network/integration/v1/` (Network API spec v10.6.106).
- **Release workflow: attach assets under immutable releases.** The v0.6.0 run published the GitHub release and then tried to upload the wheel, sdist and SBOM, which an immutable release refuses (422), so v0.6.0 shipped with notes and images but no assets. The workflow now creates the release as a draft, uploads every asset, then publishes it, and fails with a clear error if the tag's release is already published.

### Documentation

- **Agent skills are published in `skills/`.** Each skill is now a folder with a `SKILL.md` (the layout Claude Code installs from `~/.claude/skills/<name>/`), so `cp -r skills/<name> ~/.claude/skills/` installs it. The five operator skills (`unifi-network`, `unifi-devices`, `unifi-security`, `unifi-system`, `unifi-channel-planning`) move from flat files into folders, and the five developer skills (`unifi-mcp-tool-builder` and the four tool-set skills) are published there too. `skills/` is the source; `.claude/skills/` and `.agents/skills/` hold copies that a test keeps identical. The operator skills no longer say ACL rules and traffic matching lists need a cloud mode (they run in `local` mode), and `docs/SKILLS.md` is rewritten with install and use steps and the current profile tool counts.
- **README rewritten.** It opens with the project logo, adds an Agent skills section (install and use), and drops the release notes for v0.2.x, the v0.2.0 roadmap checklist, version labels on features, "planned" profiles that already exist, and maintainer publishing steps (moved to `docs/RELEASE_PROCESS.md`). Its examples are fixed: valid `UNIFI_API_TYPE` values, `UNIFI_LOCAL_HOST`, the `cloud-ea` default, and a working FastMCP client example in place of one that used an API that does not exist.
- `CLAUDE.md` and `AGENTS.md` are corrected against the code, and `.claude/skills/` gains tool-set skills for Network configuration, security, Protect, and cloud and fleet tools, with `tests/unit/test_agent_docs.py` checking the docs' claims.

## [0.6.0] - 2026-10-12

Fleet scaling Phases 0–5 (one server for many controllers: per-call routing, a Postgres controller registry, access control with server-issued tokens, a tamper-evident Postgres audit store, shared connections and a Redis read cache, several replicas and a worker tier, SIEM export and audit retention) and Phase 7 deployment automation (Ansible playbook, Helm chart, agent setup prompts). The fleet features stay off until `DATABASE_URL` is set; a server without it behaves as before. Also the first published release of everything under `[0.5.0]`, whose tag was never released. Images: `ghcr.io/enuno/unifi-mcp-server:0.6.0` (amd64, arm64, arm/v7) and, with the fleet extras, `:0.6.0-fleet` (amd64, arm64).

### Added

- **Deployment automation, Phase 7b: Helm chart.** `deploy/helm/unifi-mcp/` runs the server on Kubernetes: a server Deployment probed on `/healthz`, running non-root with a read-only root filesystem and no service account token; in fleet mode a worker Deployment, a pre-install/pre-upgrade migration Job and an audit retention CronJob that archives to a PersistentVolumeClaim; and optional Ingress (with the ingress-nginx annotations that keep a client on one pod), ServiceMonitor (sending the bearer token to `/metrics`), PodDisruptionBudget and NetworkPolicy. Every credential, including the Postgres and Redis URLs, comes from an existing Secret, and the chart refuses a secret in `server.extraEnv`. The release workflow also publishes a `<version>-fleet` image with the fleet extras. CI lints and renders the chart, validates it with kubeconform, and runs `scripts/helm_smoke_test.sh` on kind against a throwaway Postgres.
- **Deployment automation, Phase 7a: Ansible playbook and agent setup prompts.** `deploy/ansible/` installs Docker and runs the server as containers on one host or several: the MCP server alone, a single-server fleet (server, worker, Redis, Postgres), or a cluster with replicas and workers on each `mcp` host behind nginx, which keeps each client (address and bearer token) on one replica. Secrets come from Ansible Vault; the image is built with the fleet extras; migrations run once as the schema owner; the server and workers run as the least-privilege `unifi_mcp_runtime` role, now also granted the worker snapshot tables (SECURITY.md updated); each replica has its own audit log directory; a cron job runs audit retention. `docs/deploy-prompts/` has three prompts for an AI agent to run these deployments. New unauthenticated `GET /healthz` on network transports, answering `{"status": "ok"}` and nothing else, for health checks. CI syntax-checks and lints the playbook (ansible-lint, production profile), and `tests/unit/test_deploy.py` checks its settings against `Settings` and `docker-compose.fleet.yml`.
- **Fleet scaling, Phase 5d: health-driven circuit recovery and a docs check.** Workers announce each successful health check on Redis (`unifi:health:v1:up`), and every replica half-opens that controller's circuit breaker if it opened before the check: calls resume without waiting out the 30-second cooldown, and one more failure re-opens it. A new test requires every setting to be documented in API.md and `.env.example` and rejects documented names that do not exist; it removed the never-implemented `DRY_RUN`, `UNIFI_CONTROLLERS`, `UNIFI_WEBHOOK_REDIS_URL` and `MCP_LOG_LEVEL` entries and documented 10 missing settings.
- **Fleet scaling, Phase 5c (part 2): JSONL audit rotation and retention.** New `UNIFI_AUDIT_LOG_ROTATE_MB` rotates the audit file into `<log>.<UTC time>Z` files with the hash chain continuing across them; `get_recent_operations` reads back through them. `python -m src.utils.audit_verify` takes several files as one log and `--checkpoints FILE`. New `python -m src.utils.audit_retention LOG` (a dry run unless `--confirm`) verifies the log, archives the rotated files past `UNIFI_AUDIT_RETENTION_DAYS` with the same archive and manifest format as the Postgres job, records each chain's cut in `<log>.checkpoints.jsonl`, and only then deletes them; it never touches the file being written.
- **Fleet scaling, Phase 5c (part 1): audit retention for Postgres** (`docs/FLEET_SCALING_PLAN.md` Phase 5). New `python -m src.fleet.cli audit-retention` (a dry run unless `--confirm`) with `UNIFI_AUDIT_RETENTION_DAYS` and `UNIFI_AUDIT_ARCHIVE_DIR`: it verifies the store, writes records older than the retention period to a gzip archive with a manifest, and only then deletes them. A new append-only `audit_archives` table (migration `0005`) records where each chain was cut, so `verify_audit_chain` keeps verifying what remains; `python -m src.utils.audit_verify ARCHIVE --manifest FILE` checks an archive. The append-only trigger now lets only the table's owner delete, and only inside the retention transaction. Least-privilege runtime roles need `GRANT SELECT ON audit_archives`.
- **Fleet scaling, Phase 5b: SIEM export and chain anchors** (`docs/FLEET_SCALING_PLAN.md` Phase 5). New `UNIFI_AUDIT_SIEM_TARGETS` copies every stored audit record to syslog over TLS (RFC 5424/5425), an HMAC-signed HTTPS webhook or OTLP/HTTP logs, through an on-disk buffer per target that survives restarts and SIEM outages without delaying tool calls (capped by `UNIFI_AUDIT_SIEM_BUFFER_MAX_MB`, oldest dropped). Every `UNIFI_AUDIT_SIEM_ANCHOR_SECONDS` the server sends each chain's head as an `anchor` event, and `python -m src.utils.audit_verify --anchors FILE` checks a log against the anchors the SIEM kept, so records and heads rewritten together in Postgres are caught. No new dependencies.
- **Fleet scaling, Phase 5a: security and degradation drills** (`docs/FLEET_SCALING_PLAN.md` Phase 5). An RBAC drill calls every registered tool (364 in local mode with the fleet tools) as every role lacking its tier and expects a refusal before any network call plus a `denied` audit record; a tamper drill edits, deletes, reorders and truncates both audit stores as the database superuser with triggers disabled; degradation drills take Redis or Postgres away. New `UNIFI_FLEET_EXPECTED_REPLICAS`: while Redis is down each replica limits a controller to `UNIFI_RATE_LIMIT_REQUESTS` divided by it, instead of every replica keeping the full budget. New `python -m src.utils.audit_verify --head CHAIN:SEQ:HASH` checks a file against a chain head kept elsewhere.

- **Fleet scaling, Phase 4c: fleet-wide reads** (`docs/FLEET_SCALING_PLAN.md` §3.4). With `DATABASE_URL`, four read-tier tools in module `fleet`, limited to the caller's controller scope: `fleet_health` (each controller's last health check, capabilities and age, `stale` after three intervals, counts per state), `fleet_sites` and `fleet_inventory` (devices by model, state or `firmware_below`, compared numerically) answer from the worker's snapshots without contacting controllers; `fleet_fanout` runs one read tool live on many controllers with `UNIFI_FLEET_FANOUT_CONCURRENCY` (20), a per-controller timeout (`UNIFI_FLEET_FANOUT_TIMEOUT_SECONDS`, 15) and an overall deadline (`UNIFI_FLEET_FANOUT_DEADLINE_SECONDS`, 60), returning a result or an error per controller; each per-controller call is checked and cached as a direct call would be. New `docker-compose.fleet-scale.yml` (Redis, three replicas behind nginx with sticky routing, two workers) and `make verify-fleet-scale`, which runs that topology as local processes and checks worker failover, registry pub/sub, the shared rate limit, fan-out partial results and the snapshot tools.
- **Fleet scaling, Phase 4b: worker tier** (`docs/FLEET_SCALING_PLAN.md` §3.5). New `python -m src.worker` (also a `worker` service in `docker-compose.fleet.yml`) health-checks every registered controller and keeps snapshots of its sites (`sites`) and, on local controllers, of each site's devices (`device_inventory`) in Postgres; migration `0004` adds those tables and the `health`, `health_detail`, `health_checked_at`, `last_seen_at` and `capabilities` (Network version) columns of `controllers`. A failed health check marks a controller `degraded`, and `UNIFI_FLEET_WORKER_DOWN_AFTER` (3) in a row mark it `down`. With Redis configured, several workers split the controllers by rendezvous hashing and hold a lease on each, so a dead worker's controllers move to the others within `UNIFI_FLEET_WORKER_LEASE_SECONDS` (30); without Redis, run one worker. Jobs are spread over `UNIFI_FLEET_WORKER_HEALTH_SECONDS` (60) and `UNIFI_FLEET_WORKER_SYNC_SECONDS` (900) by a hash of the controller name, jittered ±10%, at most `UNIFI_FLEET_WORKER_CONCURRENCY` (20) at once. Cloud-account discovery is deferred (see the plan).
- **Fleet scaling, Phase 4a: running several replicas** (`docs/FLEET_SCALING_PLAN.md` Phase 4). A spike showed that a stateful Streamable HTTP session lives in one replica's memory (another replica answers `404`) and that a stateless server never issues the `mcp-session-id` FastMCP keys session state by, so the planned Redis `session_state_store` is dropped. Per-client sticky routing is the supported multi-replica mode (`MULTI_CONTROLLER.md` has an nginx example hashing on client address and bearer token; the `mcp-session-id` header alone does not work, because `initialize` carries none). New `MCP_STATELESS_HTTP=true` runs without sessions: `select_controller` is refused with a clear error and calls pass `controller=<name>`, and the issue #173 session guard is skipped (it would refuse every sessionless call). With Redis configured, pooled connections share each controller's `UNIFI_RATE_LIMIT_REQUESTS` budget across replicas (a sliding window in Redis, one per API key for api.ui.com, falling back to a local bucket if Redis is down), and a registry change made on one replica reloads every replica's snapshot at once through `registry:changed` pub/sub.
- **Webhook endpoint on the server**: on network transports, `POST /webhooks/unifi` is mounted when `WEBHOOK_SECRET` is set, with the default handlers (cache invalidation, event logging). It is not behind the MCP bearer token; every delivery must carry a valid `X-UniFi-Signature`. Without the secret no webhook route exists.
- **Fleet scaling, Phase 3: shared controller connections and a Redis read cache** (`docs/FLEET_SCALING_PLAN.md` §3.3–3.4). **Connection pool** (`src/api/pool.py`): tool calls share one long-lived connection per controller (`UniFiClient` and `ProtectClient`) instead of opening one per call, along with the controller's rate limiter, its authentication probe and site map (reused for 5 minutes), and a circuit breaker (5 consecutive unreachable calls fail fast for 30 seconds; error responses do not count). At most `UNIFI_FLEET_MAX_OPEN_CLIENTS` (default 256) connections stay open, least recently used idle ones closing first, and none while in use; per-controller state is kept separately for up to 10,000 controllers, so a fleet larger than the pool still reuses its probes. **Read cache** (`ReadCache` in `src/cache.py`): when `REDIS_URL` or `REDIS_HOST` is set explicitly, device, client, site, network and WLAN reads are cached in Redis with the `CacheConfig` TTLs (statistics and RF-health tools excluded); cached tools gain an optional `fresh` argument; any write to a controller (dry runs excepted) clears that controller's cached reads; concurrent identical misses share one controller call; cache lookups happen only after access checks; Redis errors bypass the cache. New metric `unifi_mcp_cache_requests_total{result}`. `scripts/benchmark_fleet.py` measures all of this against a simulated fleet: at 500 controllers read 5 times each, the pool cuts authentication probes from 2,500 to 500 and controller requests from 5,000 to 3,000 (p50 43 ms to 22 ms at 20 ms simulated latency), and the cache cuts requests to 1,000 (80% fewer); a test enforces these ratios.
- **Fleet scaling, Phase 2b: access control and the Postgres audit store** (`docs/FLEET_SCALING_PLAN.md` §3.6–3.7). **Access control:** every tool call is checked in the tool wrapper before any controller is contacted: the caller's role (`viewer`, `operator`, `admin`, `fleet-admin`) must grant the tool's tier, its module must pass the caller's `allow_modules`/`deny_modules` patterns, and the target controller must carry the caller's `controller_labels`; `list_controllers` and `select_controller` honour the label scope. Refusals raise `PermissionDeniedError` naming only the required tier and are recorded as `denied` audit events, reads included. With `DATABASE_URL`, callers can use server-issued API tokens (`umcp_` prefix, SHA-256 hash stored, 90-day default lifetime) verified by `FleetTokenVerifier`, which caches lookups for 30 seconds (the revocation window) and refuses tokens on database errors. New `fleet-admin` tools `create_api_token`, `list_api_tokens`, `revoke_api_token`, `update_api_token_role`, and `python -m src.fleet.cli tokens create|list|revoke` for issuing the first token. `MCP_AUTH_TOKEN` and stdio are break-glass `fleet-admin` callers; `UNIFI_STDIO_ROLE` lowers stdio. **Audit store:** with `DATABASE_URL`, audit records go to Postgres only (`audit_log`, made append-only by a trigger that refuses UPDATE/DELETE/TRUNCATE for every role; `audit_chain_heads`), each server keeping its own HMAC chain; writes stay fail-closed. New `fleet-admin` tools `search_audit_log` (filters, cursor paging, payloads decrypted with the audit key), `verify_audit_chain` and `export_audit_log`, each call itself audited. `migrate`/`status` use `MIGRATION_DATABASE_URL` when set, so the server can run as a least-privilege role (grants in SECURITY.md). The `server_start` audit record is now written when the server's lifespan starts, after the audit store is ready.
- **Fleet scaling, Phase 2a: Postgres controller registry** (`docs/FLEET_SCALING_PLAN.md` §3.2): with `DATABASE_URL` set, controllers come from Postgres (`credentials`, `cloud_accounts`, `controllers` tables; Alembic migrations) through `PostgresRegistry`, which serves lookups from an in-memory snapshot refreshed every `UNIFI_FLEET_REGISTRY_REFRESH_SECONDS` (default 30) and keeps serving the last snapshot if the database becomes unreachable. API keys are Fernet-encrypted with the required `UNIFI_FLEET_CREDENTIAL_KEY` (same format and rotation as `UNIFI_AUDIT_LOG_KEY`, separate passphrase salt). On first start the `UNIFI_*` controller is registered as `default`, recorded as an `admin` audit event; concurrent first starts register it once. The server refuses to start until `python -m src.fleet.cli migrate` has brought the schema to its version. New `fleet-admin` tools, audited as `admin` events: `register_controller`, `update_controller` (including `enabled=false`), `register_cloud_account`, `rotate_fleet_credentials`. `docker-compose.fleet.yml` runs Postgres, a one-shot `migrate`, and the server; the Dockerfile takes `--build-arg EXTRAS=fleet`. The `[fleet]` extra adds SQLAlchemy, asyncpg and Alembic; CI and `make` install it. Without `DATABASE_URL` nothing changes, and the base install still imports no database package.
- **Fleet scaling, Phase 1: per-call controller routing** (`docs/FLEET_SCALING_PLAN.md` §3.1): every controller-bound tool accepts an optional `controller` argument; without it a call uses the controller chosen with the new `select_controller` tool in the same MCP session, then the default. New tools `list_controllers`, `select_controller` and `get_active_controller`. A mutating call may not fall back to the default when more than one controller is registered. With the single environment-configured controller, every tool receives the same `Settings` object as before; a test pins that each tool's schema gains only the optional `controller` field. New metric `unifi_mcp_controller_calls_total{controller}`, capped at 1,000 label values.
- **Tool risk tiers and caller identity** (§3.6): every tool is classified `read`, `write` or `destructive` from the tool registry (`is_mutating_tool()` plus a `DESTRUCTIVE_TOOLS` list and an escalate-only `delete_`/`remove_`/`bulk_delete_` prefix rule), pinned by a snapshot test. Each call runs as a `Principal`: `local` for stdio, or a break-glass `admin` identified by a token fingerprint for `MCP_AUTH_TOKEN`. No caller is restricted yet; roles arrive with server-issued tokens (Phase 2b).
- **Wrapper-level, tamper-evident audit** (§3.7): the tool wrapper records every mutating call (an `attempt` before the controller is contacted and an outcome after, sharing a `call_id`), every refused write target (`denied`), and server start with its effective safety configuration. Records name the caller, controller, tier, MCP session and request. Manual `log_audit` calls made inside a call are folded into its outcome's `details`, so each call yields one record pair. If the attempt record cannot be written the call is refused (`UNIFI_AUDIT_FAIL_CLOSED`, default `true`). Every record is hash-chained, HMAC-keyed with the new `UNIFI_AUDIT_CHAIN_KEY`, and `python -m src.utils.audit_verify` detects edited, deleted, inserted, reordered or de-chained records. Records stay readable by `get_recent_operations` and `audit_decrypt`.
- **Fleet scaling, Phase 0** ([`docs/FLEET_SCALING_PLAN.md`](docs/FLEET_SCALING_PLAN.md)): `src/fleet/` adds `ControllerProfile` (connection details for one named controller; `apply_to()` derives that controller's `Settings` and can only change connection fields, never `read_only`/`dry_run`/audit switches), the `ControllerRegistry` protocol, and `EnvRegistry` (the zero-config registry: one `default` controller from today's `UNIFI_*` variables, which reproduces the current settings exactly). Nothing routes through the registry yet; that is Phase 1. A new optional `[fleet]` extra installs `redis`; a test proves the server still imports with every fleet package blocked.
- **Shared Redis connection pool**: `CacheClient` now draws from one pool per event loop and Redis location instead of opening a connection on every `connect()` (`@cached` builds a client per call), and `disconnect()` leaves the pool open.
- **Global dry-run mode** (`UNIFI_DRY_RUN=false`): when enabled, every tool that declares a `dry_run` parameter is forced into preview mode at call time — the caller-supplied value is overridden in the tool wrapper, so no write can slip through a forgotten flag. Mutating tools that have no `dry_run` gate at all are withheld from registration entirely (logged alongside read-only skips), mirroring how `UNIFI_READ_ONLY` makes unwanted tools absent from the MCP tool list rather than merely discouraged.
- **Prometheus metrics endpoint** (`UNIFI_METRICS_ENABLED=false`): serves `GET /metrics` in Prometheus text exposition format (`text/plain; version=0.0.4`) on network transports (streamable-http, sse, http). Metrics are recorded at the single tool-wrapper choke point, so coverage cannot drift as tool modules are added: `unifi_mcp_tool_calls_total` (counter by tool + success/error status), `unifi_mcp_tool_call_duration_seconds` (histogram, 0.1/0.5/1.0/5.0/10.0s buckets), plus `unifi_mcp_tools_registered`, `unifi_mcp_process_start_time_seconds`, and `unifi_mcp_server_info`. Implemented dependency-free in `src/utils/metrics.py` — no `prometheus_client` dependency. On network transports the endpoint verifies the same bearer token as `/mcp` (FastMCP's auth provider does not guard custom routes); on stdio it is unauthenticated, which is safe because stdio exposes no HTTP surface. Metric families with no recorded samples are omitted from the exposition.

### Fixed

- **`verify_audit_chain` missed records deleted from the end of a chain.** It checked each Postgres chain link by link but never against `audit_chain_heads`, so deleting the newest records, a whole server's chain or the whole table (as a superuser bypassing the append-only trigger) verified clean. Each chain must now end exactly at its recorded head, a chain without one is reported, and each row's searchable columns (operation, result, principal, controller, `ts`, `seq`, `hash`, …) must match its sealed record, so editing them cannot hide a record from `search_audit_log`; records and heads are read in one snapshot. Found by the Phase 5a tamper drill and review.
- **Webhook handlers did not clear the read cache**: the default `device.*`/`client.*` handlers called the legacy `invalidate_cache()`, which deletes `devices:{site}:*`-style keys that nothing writes any more, and dialed `localhost:6379` on every event even without Redis configured. They now clear `ReadCache` (new `ReadCache.invalidate_all()`), and do nothing when no read cache is configured. A payload does not name its controller, so every controller's cached reads are cleared.
- **The webhook receiver could not run and never verified signatures**: `src/webhooks/receiver.py` imported `fastapi`, which is not a dependency, and `WEBHOOK_SECRET` (documented in README, API.md and `docker-compose.yml`) was not a `Settings` field, so signature verification was always off. The receiver is now a Starlette endpoint (`register_routes` takes any app with `add_route`), `Settings.webhook_secret` reads `WEBHOOK_SECRET`, and the receiver fails closed: without a secret it answers `503`, and every request needs a valid `X-UniFi-Signature`. Its `401` and `429` responses are no longer turned into `500`s by its own error handling. The compose env-var regression test now covers `WEBHOOK_*` names.
- **A string `dry_run` reached tools uncoerced**: 63 mutating tools take `dry_run: bool | str` and test it with a bare `if dry_run:`, so an MCP client sending `dry_run="false"` with `confirm=True` got a preview instead of the change, while the wrapper's audit recorder (which does coerce) logged the call as a success. The tool wrapper now normalises `dry_run` to a bool before the tool runs; a string that is not clearly false (`false`, `0`, `no`, empty) stays a preview, so unrecognised values still fail safe. A new test also requires every mutating tool to declare `dry_run`.
- **A2A delegation misjudged tool risk from names**: `AuthManager` and `SafetyController` classified tools by name prefix and keyword, so `restore_backup`, `upgrade_device`, `migrate_device`, `move_device_to_site` and `suspend_carrier_subscriber` counted as reads and needed no confirmation. Both now use the tool registry's tier and keep the name heuristics only for names the server doesn't know.
- **`list_firewall_policies` (and friends) failed with `'enum'` validation errors on valid 200 responses** (issue #183): strict response-model enums (`action`, `matching_target`, `ip_version`, `connection_state_type`) rejected any controller-emitted value outside the modeled set, which breaks whenever a new Network release adds one — and some predefined policies carry `action: null`. Read models are now permissive (values preserved verbatim; the `PolicyAction`/`MatchingTarget`/`ConnectionStateType`/`IPVersion` enums remain exported for write-side validation and API consumers).
- **`get_device_details` returned "device not found" for devices that existed** (issue #183): the integration API only keys records by UUID, so callers passing a legacy `_id` (or a MAC) never matched. The tool now accepts all three identifier spaces — integration UUID (direct detail lookup), legacy ObjectId (resolved to a MAC via the legacy stats list, then matched), and MAC address (matched case/colon-insensitively against `macAddress`/`mac`).
- **`list_devices_by_type` and `search_devices` failed with `401 Unauthorized` in local API mode** (issue #187): both called `/ea/sites/{site}/devices`, which the client rewrites to the controller's legacy `/proxy/network/api/s/{site}/devices` route in local mode, and that route rejects an API key. They now read the integration API like `get_device_details`, page through every device, and parse the records with `IntegrationDevice`. The integration API reports no `type`, so `uap` and `usw` match the `accessPoint` and `switching` capabilities; any other value matches a capability name or part of the model. The returned records use the integration shape (`macAddress`, a string `state`) instead of the legacy one.

- **`get_backup_schedule` reported "no schedule configured" on UniFi OS consoles that have one** (issue #190): UDM/UCG consoles reject `get/setting/auto_backup` with `api.err.Invalid` and store the autobackup schedule inside the `super_mgmt` site setting under `autobackup_*` field names (verified on UniFi OS 5.1.33 / Network 10.6.106). The client now falls back to `get/setting/super_mgmt` in local API mode and normalizes `autobackup_*` fields to the `auto_backup_*` shape the tool layer already consumes; a `super_mgmt` response without autobackup fields still reports "not configured" (console-managed), and real errors from either endpoint still surface.

- **The `/metrics` duration histogram had no `le="+Inf"` bucket** (issue #195): `unifi_mcp_tool_call_duration_seconds` listed only the finite buckets and treated `+Inf` as implicit, but the Prometheus text exposition format requires it, with a value equal to `_count`. Without it `histogram_quantile()` can return incorrect results and stricter parsers can reject the series. `render()` now emits the `+Inf` bucket for every tool.

- **`REDIS_HOST`, `REDIS_PORT`, `REDIS_DB` and `REDIS_PASSWORD` were ignored**: they were documented (README, API.md, `.env.docker.example`) and forwarded by `docker-compose.yml`, but `Settings` had no such fields and `extra="ignore"` dropped them, so the cache always dialed `localhost:6379` without a password. `Settings` now reads them, plus `REDIS_URL` (takes precedence; may carry the password). Blank values (compose's `${REDIS_PASSWORD:-}`) mean unset, and neither secret appears in `repr(settings)` or the connection log line. The compose env-var regression test (issue #161) now covers `REDIS_*` names too.

## [0.5.0] - 2026-09-27

> Folds the never-tagged `[0.4.0]` changes and everything since into the first release cut from `main` since v0.2.5. `main` previously declared 0.2.5 while carrying Phase 3-6 work; `pyproject.toml` now matches the tag.

### Added

- **Protect v7 expansion (Phase 5a)**: 40 new tools across 10 modules implementing the Protect v7.3.68 surface — arm profiles with alarm enable/disable (`arm-profiles` CRUD, `set_current_protect_arm_profile`, `enable_protect_alarm`, `disable_protect_alarm`), sirens (`play`/`stop`/`test-sound`), speakers (`test-sound`), fobs, relays (incl. `activate_protect_relay_output`), bridges, link stations, alarm hubs (incl. `trigger_protect_alarm_hub_output`), Protect users, UniFi Identity (ULP) users, and POS transaction ingestion (`ingest_pos_transaction`, with sale/refund enum, amount>0, ISO-4217 currency, and 24h/5min timestamp validation). Models in `src/models/protect_v7.py` (permissive `extra="allow"`). All writes require `confirm` and support `dry_run`; `get_protect_arm_profile` is a documented convenience read (GET `{id}` not published in the v7.3.68 spec). **Mock-tested only — verify write paths against live Protect hardware.** In the `protect` (and `system`) tool profile; 57 tool modules total.

- **Phase 6 — Mobility, InnerSpace, Carrier Fabric**: 25 new tools across 3 modules implementing all operations in the three newly published UniFi APIs. Mobility v1.0.0 (8 tools: workspaces, admins, devices, clients, device rename/network/wireless writes) and Carrier Fabric v1.0.0 (11 tools: service plans + full subscriber lifecycle — CRUD, host attach/detach, plan assign, suspend/resume; all writes confirm-gated) are cloud APIs on `api.ui.com` reusing the existing `SiteManagerClient` transport (no new client code; require `UNIFI_SITE_MANAGER_ENABLED`). InnerSpace v1.3.23 (6 read-only tools) proxies through the Cloud Connector at `/v1/connector/consoles/{consoleId}/proxy/innerspace/integration`. New tool exposure profiles `mobility`, `innerspace`, `carrier`; models in `src/models/{mobility,innerspace,carrier}.py`. 60 tool modules total. **Mock-tested only — verify against live cloud access.**

- **Protect Phase 3 surfaces** (incorporating the previously untagged `[0.4.0]` changes): documented the read-only Protect surfaces in `API.md`, `README.md`, and `docs/UNIFI_API.md`; added `list_protect_devices` (device updates/messages), `list_protect_views` (live views/viewer metadata), and `list_protect_events` (events/alarm notifications).

### Fixed

- **Latent Integration API write-path defects F1–F3 fixed after live-hardware confirmation** (audit 2026-09-26, probes 2026-09-27 on U7 Express / Network 10.x): the spec endpoints were proven live (400 validation errors for invalid payloads) while all three legacy routes the code used return 404 "No endpoint" on current controllers. `adopt_device` now identifies the device by MAC and POSTs `/v1/sites/{siteId}/devices` with `{macAddress, ignoreDeviceLimit}` (was: non-existent `.../devices/{id}/adopt`); `execute_port_action` now uses the plural `.../interfaces/ports/{idx}/actions` path restricted to the spec's only port action, `POWER_CYCLE`, and no longer sends the unspecced `params` field; `authorize_guest` uses the plural `.../clients/{clientId}/actions` path with the spec's `AUTHORIZE_GUEST_ACCESS` discriminator body (limits at top level: `timeLimitMinutes`, `rxRateLimitKbps`, `txRateLimitKbps`, `dataUsageLimitMBytes`). **Breaking:** `limit_bandwidth` has no Integration API equivalent — it now raises `NotImplementedError` directing callers to `authorize_guest`'s rate-limit parameters (the legacy `limit-bandwidth` endpoint 404s on current controllers).

### Security

- **`download_backup` could write anywhere and `backup_filename` could traverse the controller API**: the tool took `output_path` straight from the caller and did `Path(output_path).parent.mkdir(parents=True); write_bytes(...)`, so a malicious or prompt-injected call could create or overwrite any file the server process could write — with the umask-default `0644` permissions and no confirmation — and a symlink at the target was followed. Separately, `backup_filename` was interpolated unvalidated into `/proxy/network/data/backup/{filename}` (and the delete path); because httpx normalises `..` segments, a crafted filename turned the tool into an authenticated GET of any controller route. Now: `backup_filename` is validated to a single plain path component and URL-encoded before use (`download_backup` and `delete_backup`); and `download_backup` uses only the *filename* of `output_path`, writing it inside `UNIFI_BACKUP_DOWNLOAD_DIR` (new; default: current working directory) with `O_NOFOLLOW` and mode `0o600`. **Migration:** `output_path` is now a filename, not a full path — set `UNIFI_BACKUP_DOWNLOAD_DIR` to choose the destination directory.
- **Network transports now require authentication (breaking)**: the `http`, `sse`, and `streamable_http` transports expose every registered tool — including destructive ones — over a TCP listener, but the server started them with no authentication, no origin check, and (with the previous `MCP_SERVER_HOST=0.0.0.0` default) bound to all interfaces. Any host that could reach the port could call `delete_firewall_rule`, `restore_backup`, `execute_port_action`, and the rest with the server's own controller credentials; a foreign-`Origin` request from a LAN browser was accepted too (DNS-rebinding). The server now (a) builds a bearer-token auth provider from a new `MCP_AUTH_TOKEN` (comma-separate to issue several; clients send `Authorization: Bearer <token>`), (b) **refuses to start** any network transport when no token is configured, and (c) defaults `MCP_SERVER_HOST` to `127.0.0.1`, so exposing the port is now an explicit opt-in that must be paired with a token and, ideally, a TLS-terminating reverse proxy. `stdio` (the default transport) is unchanged and needs no token. `.env.example`, `docker-compose.yml`, and the README transport section are updated accordingly. **Migration:** operators running a network transport must set `MCP_AUTH_TOKEN` and configure their MCP client/gateway to send the bearer token; those relying on the implicit `0.0.0.0` bind must now set `MCP_SERVER_HOST=0.0.0.0` explicitly.

### Added

- **`Makefile`**: one entry point for the developer workflow. Targets run through `uv run --frozen --extra dev`, so no virtualenv activation is needed (`RUN=` runs the tools directly for pip users). `make ci` runs the blocking CI checks with CI's exact commands (lint, bandit, docstring coverage, pre-commit with CI's skip list, and the 80% coverage gate); `make install` builds `.venv` from `uv.lock`; `make typecheck` runs mypy, which CI does not block on yet. Also `format`, `test`, `audit`, `run`, `inspect`, `docker-build`, `compose-up`/`down`/`logs`, `clean` and `help`.

- **Device migration** (`move_device_to_site`, `migrate_device`, `cancel_device_migration`): move an adopted device to another site on the same controller (`cmd/sitemgr` `move-device`), or hand it to another controller by setting its inform URL (`cmd/devmgr` `migrate`, aborted with `cancel-migrate`). `move-device` needs the target site's 24-hex `_id`, which only the legacy `/api/self/sites` listing carries (`list_sites` returns Integration API UUIDs), so the target is resolved from a short name, UI description or `_id`, and a description shared by several sites is rejected as ambiguous. Each tool finds the device in the source site first (MAC in any format, or device ID), so a typo fails before anything is sent and a dry run names the device that would move. `inform_url` must be `http(s)://host[:port]/inform`: a wrong URL would leave the device reporting to nothing. Migrating an offline device returns a warning that it only receives the command on its next check-in. Local API only; in the `devices` profile. All three require `confirm` and support `dry_run`.

- **Tagged MAC management** (`list_mac_tags`, `get_mac_tag`, `create_mac_tag`, `update_mac_tag`, `delete_mac_tag`): full CRUD for device tags, the named MAC sets the controller uses to target WiFi broadcasts at a subset of APs, on the local gateway's legacy `rest/tag` endpoint. The Integration API only lists these (`list_device_tags`). MACs are validated and normalized to lowercase colon form. `update_mac_tag` takes `add_macs`/`remove_macs` and applies them to the stored members (read-modify-write), so an edit never drops members someone else added; `macs` replaces the list outright. Creating or renaming to a name that already exists (case-insensitive) is rejected rather than producing a duplicate. Writes re-read the tag when the controller does not echo it and attach `warnings` when the stored members differ from the request. Local API only; in the `devices` profile. Writes require `confirm` and support `dry_run`.

- **`update_dpi_settings`**: enable or disable DPI (traffic identification) on a site. DPI is the passive per-flow classifier behind the DPI statistics tools; with it off those counters stay empty, which reads exactly like "no traffic" and sends you looking for the wrong fault — verified live, where a site with empty counters turned out to have the feature already enabled and nothing exposed the flag either way. Read-modify-write of the `dpi` settings section (`get/setting/dpi`, then `set/setting/dpi/{_id}`) preserving every other key the section carries, with the stored state re-read afterwards and reported as unconfirmed rather than success when the controller does not echo the requested value. Requires `confirm`, supports `dry_run`.

- **`set_ap_min_rssi`**: set the minimum client RSSI on a single AP radio. Below the floor the AP refuses or evicts the association, so a client camped on a distant AP re-places itself onto a nearer one. This is the per-AP, per-radio counterpart to the WLAN-wide roaming assistant: the assistant cannot be scoped to one AP, so raising it to fix an indoor sticky-client problem also evicts the weak clients an outdoor AP exists to serve. `get_ap_radio_config` already reports `min_rssi`/`min_rssi_enabled`; this writes them, read-modify-write against the device config record with the stored radio table re-read and any divergence reported rather than assumed. Requires `confirm`, supports `dry_run`, and validates the controller-accepted -90..-60 dBm range before any network I/O.

- **`list_client_rf_health`**: per-client transmit retry percentages, worst first. Retries climb before latency degrades and before satisfaction drops, which makes them the leading indicator of airtime trouble; the `sta` route already carries `tx_packets`/`tx_retries` per association and no tool exposed them. Wireless clients only, with an optional `min_retry_pct` floor to show only the strugglers. The counters are lifetime-per-association, so one reading is a baseline and the signal is the change between readings — a client that reassociates resets its own history.

- **Read-only mode** (`UNIFI_READ_ONLY`): register only non-mutating tools, so state-changing tools never reach the MCP tool list and calling one fails with `Unknown tool` at the protocol layer. `confirm=True` is a parameter the model supplies — a good guard against accidents, but not a control against a model that decides to set it, and this server returns device names and DHCP hostnames verbatim into the context. Tools are classified by signature (`confirm`/`dry_run`), which stays correct as tools are added; a name-based heuristic would miss 21 of them, among them `adopt_device`, `upgrade_device`, `bulk_delete_vouchers`, `limit_bandwidth`, `start_spectrum_scan` and the eight `connector_*` passthroughs. Nine tools mutate without either marker (the Protect device/view writers, `run_speed_test`, `send_protect_alarm_webhook`) and are listed explicitly in `MUTATING_TOOLS_WITHOUT_GATE` — a classification hint only, their behaviour is unchanged. Verified live against Cloud V1: 43 tools by default, 35 read-only, with `list_sites` still answering and `connector_network_post` gone. Opt-in; the default is unchanged.
- **Historical time-series and RF scan trigger** (`get_historical_stats`, `start_spectrum_scan`): `get_historical_stats` reads the controller's rollup archives (`stat/report/{interval}.{subject}` for site/ap/user/gw at 5minutes/hourly/daily/monthly) — the only source of historical airtime, per-client signal, and client counts. Archive airtime attributes are band-prefixed (`ng-cu_total`, `na-cu_total`, ...); the bare `cu_total` family exists in live `stat/device` blobs but returns empty from `stat/report` (verified live on Network 10.5), so the per-AP defaults request the prefixed forms. `start_spectrum_scan` issues `cmd/devmgr` `spectrum-scan` to populate the tables `get_spectrum_scan` reads; it takes the AP's radios offline for several minutes and drops its clients, so it requires `confirm` and supports `dry_run`.

- **`force_provision_device`**: push the stored configuration to a device now (`cmd/devmgr` `force-provision`). A direct config write to `rest/device` is stored by the controller but not always provisioned to the device — observed live: a radio channel change that sat stored-but-not-applied for the better part of an hour. Force provision closes that gap without a reboot; accepts a device id or MAC, requires `confirm`, and supports `dry_run`.
- **Controller event, alarm, and neighbor-AP visibility** (`list_events`, `list_alarms`, `list_neighboring_aps`): the reliability instruments — client disconnects/roams, AP restarts, controller escalations, and every foreign BSSID the APs hear in background scans (`stat/rogueap`, strongest first with an optional RSSI floor). On Network 10.x the classic `stat/event` and `stat/alarm`/`list/alarm` routes are retired (404/InvalidObject — verified live on 10.5); both tools fall back to the v2 system-log API (`system-log/all`, `system-log/critical`) with an epoch-ms window. On the v2 shape the client identity nests under `parameters.CLIENT`. The default event limit is 1000 — a busy home site logs several hundred events per day, and a small page silently truncates rate measurements.
- **5 GHz roaming assistant on `update_wlan`** (`roaming_assistant_enabled`, `roaming_assistant_rssi`): exposes the controller's `roaming_assistant_na_enabled`/`roaming_assistant_na_rssi` WLAN fields, which nudge clients holding a weaker 5 GHz signal than the threshold toward a better AP. The RSSI threshold is validated to the controller's accepted -90..-60 dBm range before any network I/O.

- **Smart Queue management** (`get_smart_queue_status`, `configure_smart_queue`): read and set WAN Smart Queues (fq_codel) on the WAN network config. The public interface speaks Mbps; the controller's `wan_smartq_up_rate`/`wan_smartq_down_rate` fields are kilobits per second even though the UI shows Mbps, so the tools convert on both read and write — passing the UI's number through raw shapes the line to roughly a thousandth of the intended rate (verified live: an 840 write capped a ~940 Mbps line at 0.84 Mbps). A regression test pins the wire payload.
- **`tagged_vlan_mgmt` on port profiles**: current controllers drive tagged VLAN handling from `tagged_vlan_mgmt` and derive the legacy `forward` field from it, so sending only `forward` made it impossible to create an access port. Create/update and the `PortProfile` model now support `auto`/`block_all`/`custom` (`block_all` is the access-port case), `forward` is documented as legacy and derived, and the update path reports any field the controller stored differently from what was requested.

### Fixed

- **A2A HTTP endpoints were never served, and are now bearer-token protected**: on network transports `main()` logged `A2A endpoints: /a2a/agent-card, /a2a/discover, /a2a/delegate, /a2a/confirm, /a2a/audit`, then tried to mount the handlers onto an `app`/`_app`/`server`/`_server` attribute with `add_route` on the `FastMCP` instance. FastMCP 3.x has no such attribute, so every start logged `Could not auto-mount A2A routes onto FastMCP app` and every `/a2a/*` request returned 404. The routes are now registered through FastMCP's supported `custom_route` API (new `register_a2a_routes`). FastMCP's auth provider only guards `/mcp`, not custom routes, and `/a2a/delegate` and `/a2a/confirm` can trigger tool execution while `/a2a/audit` returns logged tool parameters. So all five routes, `agent-card` included, check the same `MCP_AUTH_TOKEN` bearer token as `/mcp` and answer `401` with `WWW-Authenticate: Bearer` without it. `stdio` registers no A2A routes. The self-asserted `auth` block in a delegate payload is still only used for A2A permission scoping; it is not an authentication substitute. `/a2a/delegate` still returns `"no tool executor configured"` because no executor is wired into `A2AState`.
- **`list_traffic_routes` always returned `[]` on controllers with Traffic Routes configured (issue #171, breaking)**: the four traffic-route tools targeted `/api/s/{site}/rest/routing` (which exists, but serves static routes) with a document shape — `action`, `match_criteria`, `dscp_marking`, `bandwidth_limit_kbps`, `priority` — that matches no UniFi resource, and the list filter kept only documents carrying `action` and `match_criteria`, which only this server's own writes ever had. The unrelated `200` was normalised to a clean empty list, so clients confidently reported that no policy routing (e.g. VPN routing) was configured. `list_traffic_routes` now reads UniFi's Traffic Routes from the local v2 endpoint `/proxy/network/v2/api/site/{site}/trafficroutes`, returns the real fields (`matching_target`, `target_devices`, `network_id`, `kill_switch_enabled`, `domains`, `ip_addresses`, `ip_ranges`, `regions`, `next_hop`; unknown keys preserved), requires `UNIFI_API_TYPE=local`, and raises on an unexpected response shape instead of returning `[]`. **Removed:** `create_traffic_route`, `update_traffic_route` and `delete_traffic_route` wrote that invented schema to the wrong resource; they will return on the v2 endpoint once the write path is verified on real hardware. The `RouteAction`, `MatchCriteria` and `RouteSchedule` models are removed; `TrafficRoute` is rebuilt around the v2 schema.
- **Every rejected sessionless request to `/mcp` leaked ~44 KiB, permanently (issue #173)**: the `mcp` SDK's `StreamableHTTPSessionManager` creates and registers a new session (transport plus server task) for any request without an `mcp-session-id` header *before* checking whether it is an `initialize` call, and with no idle timeout configured (FastMCP does not expose one) a session whose request was then rejected (`400` missing session, `406` bad `Accept`) was never released. A health check or uptime probe on `/mcp` once a minute grew RSS by ~54 MiB/day until the container thrashed. A new ASGI guard (`src/utils/session_guard.py`) on the `http` and `streamable_http` transports now answers sessionless requests that cannot start a session (anything other than an `initialize` POST) itself, with the same `400` the SDK would send, so no session is created; measured leak drops from ~45 KiB to ~0 per request. Unauthenticated requests are still answered `401` by the auth layer, and real clients (initialize, then session-scoped requests) are unaffected.
- **`list_integration_devices` failed on some hardware with a misleading "Invalid request parameters" (issue #170)**: `IntegrationDevice` typed `features` and `interfaces` as objects, which matches the detail endpoint, but the list endpoint can return just the names (`["switching", "accessPoint"]`, `["ports", "radios"]`) — as a UDR7 on firmware 5.1.33 does — so every device failed Pydantic validation. Both fields now accept either shape and keep it verbatim.
- **Cloud Connector passthroughs always returned `404 page not found`**: every `connector_network_*` and `connector_protect_*` call built its URL as `connector/{console_id}/proxy/network/{path}`, omitting the `consoles/` path segment the Site Manager API requires. The real endpoint is `https://api.ui.com/v1/connector/consoles/{console_id}/proxy/network/{path}` (and `.../proxy/protect/...`), which is the form already used throughout `docs/UNIFI_API.md`. Because the wrong path comes back as a bare 404 rather than an auth error, the failure reads like a bad key, an offline console, or an unsupported API — and the only way through was to smuggle the missing segment into `console_id` by hand (`console_id="consoles/<host-id>"`), which neither the docstrings nor `list_hosts` suggest. All ten passthroughs (Network and Protect, GET/POST/PUT/PATCH/DELETE) now build the `consoles/...` form, so `console_id` is the plain host id from `list_hosts`. Callers using the `"consoles/<id>"` workaround must drop the prefix, which would otherwise double the segment. The unit tests asserted the broken strings and were updated with them.
- **`MCP_SERVER_TRANSPORT=streamable_http` crashed the server on startup (issue #159)**: FastMCP's `run()` only recognizes `"streamable-http"` (hyphen); the documented and recommended env var value, `streamable_http` (underscore, matching `stdio`/`http`/`sse`'s naming), was passed through unchanged and raised `ValueError: Unknown transport: streamable_http` the moment the server tried to start — every deployment following the README's own recommendation to prefer Streamable HTTP over SSE hit this immediately. The transport name is now translated at the single `mcp.run()` call site; `stdio`, `http`, and `sse` are unaffected.
- **`docker-compose.yml` silently dropped six `.env` settings, including SSL verification (issue #161)**: the `environment:` block forwarded `UNIFI_HOST`, `UNIFI_PORT`, `UNIFI_VERIFY_SSL`, `UNIFI_SITE`, `UNIFI_RATE_LIMIT`, and `UNIFI_TIMEOUT`, but `Settings` binds to `UNIFI_CLOUD_API_URL`, `UNIFI_LOCAL_PORT`, `UNIFI_LOCAL_VERIFY_SSL`, `UNIFI_DEFAULT_SITE`, `UNIFI_RATE_LIMIT_REQUESTS`, and `UNIFI_REQUEST_TIMEOUT` respectively. `extra="ignore"` meant every one of these fell back to its default with no warning — most visibly, `UNIFI_LOCAL_VERIFY_SSL=false` in `.env` had no effect under Docker Compose, so every local-gateway deployment with a self-signed cert (the typical UDM/UDM Pro case) failed to authenticate at all. `docker-compose.yml` and `.env.example` now use the names `Settings` actually reads; a regression test (`tests/unit/config/test_docker_compose_env_vars.py`) checks every forwarded `UNIFI_*` name against the model going forward.
- **Credentials were written to the audit log in plaintext**: tools pass their request payloads straight into `audit_action(details=...)`, and `AuditLogger.log_operation` persisted that dict verbatim — `src/utils/audit.py` never imported the `sanitize` module that sits next to it. `update_radius_profile` is the concrete case: it builds a redacted `payload_safe` but only inside its `dry_run` branch, so the real path audited the raw payload including `auth_secret` and `acct_secret`. Audit records are now redacted centrally, so this no longer depends on each call site remembering. Redaction uses a new `sanitize_credentials()` rather than the existing `sanitize_dict()`: the latter also redacts `site_id`, `name` and `mac`, and an audit trail that cannot say which site or resource was touched has lost its purpose — credentials go, identifiers stay.
- **Sensitive values leaked their last two characters**: `_redact_value` fell through to `f"***{value[-2:]}"` for every sensitive field, so `hunter2` was logged as `***r2` and a RADIUS shared secret ending `2026` as `***26`. Partial reveal is only ever appropriate for the network identifiers `PARTIAL_REDACT_FIELDS` names (MAC, IP), never for credentials: a trailing fragment both shrinks the search space and confirms guesses, and these records are persisted. Credentials are now fully redacted; MAC and IP partial reveal is unchanged.
- **`UNIFI_AUDIT_LOG_PATH` had no effect**: `audit_action` read `settings.audit_log_file`, but no such field existed on `Settings`, and `extra="ignore"` meant the environment variable was dropped without a warning — every audit record went to `audit.log` relative to the process working directory, which is not predictable under stdio transport. The field now exists and the documented variable works. `API.md` also stated a default of `audit.jsonl`; the code default is `audit.log`.
- **`UNIFI_AUDIT_LOG_ENABLED` had no effect**: the setting existed but was never read, so auditing could not be switched off. `audit_action` now honours it.
- **The audit log was created world-readable**: `open(..., "a")` with a typical umask produces mode 0644, and the file holds operation parameters. It is now created 0600.
- **`site_id` reached request paths unvalidated in 16 tool modules**: `validate_site_id` already existed (`^[a-zA-Z0-9_\-]+$`) and was applied in some modules, but 96 tools interpolated the caller's `site_id` straight into a path — `f"/ea/sites/{site_id}/rest/radiusprofile"` and equivalents in `acls`, `content_filtering`, `dhcp_reservations`, `dns_management`, `firewall_groups`, `firewall_policies`, `firewall_zones`, `qos`, `radius`, `topology`, `traffic_flows`, `vouchers`, `zbf_matrix` and three others. Nothing in `src/` URL-encodes (`quote`/`urlencode`: zero occurrences), and the client's translation regex matches `^/ea/sites/([^/]+)/(.+)$`, so a value carrying `/`, `..`, `?` or `#` moves the capture boundary and lands the request on a different path than the tool name implies: `create_radius_profile(site_id="default/../../../v2/api/site/default/firewall-policies")` POSTs a caller-chosen body to an endpoint that has no tool and no confirmation wording. The host stays pinned, so this is a path escape rather than request forgery. All 96 now validate before any network I/O. `site_manager` is exempt (four tools take `site_id: str | None`) as is `connector` (addresses consoles by `console_id`, which contains a colon).
- **An unrecognised `UNIFI_PROFILE` failed open**: an unknown value produced an empty module set, and the `... or _all_local` fallback then loaded every module — so an operator who set a profile expecting a reduced tool surface silently got the full one, with no warning. The value is now validated and logs a warning naming the profiles that exist. `API.md` also advertised a `read-only` profile value that was never implemented; that row now lists the real profiles and points at `UNIFI_READ_ONLY`.
- **`set_ap_radio_channel` silently lost radio changes**: the tool PUT the whole `stat/device` operational blob back to `rest/device/{id}`; the controller answers HTTP 200 but drops the change (observed live: a tx_power write that never stuck). It also enumerated devices on a `rest/device` collection GET that current controllers answer with NotFound. The tool now enumerates on `stat/device`, fetches the config record by id (falling back to the stat record's `radio_table` on surfaces without the per-id config GET), PUTs only `{"radio_table": ...}`, and verifies the controller's echo — reporting `success: false` plus a warning for any field the controller did not store, with the stored power figures (`stored_tx_power`, `stored_tx_power_mode`) in the result.

- **`update_dhcp_reservation` never activated the reservation**: setting a `fixed_ip` wrote the address onto the client entry but omitted `use_fixedip=true`, so the controller stored the IP inertly — the reservation never took effect and never appeared in `list_dhcp_reservations` (which filters on `use_fixedip`). The return value also hard-coded `use_fixedip: true` regardless of the controller response, masking the failure. `update_dhcp_reservation` now sets `use_fixedip=true` whenever a `fixed_ip` is provided, and both `create_dhcp_reservation` and `update_dhcp_reservation` now report the controller's actual `use_fixedip` value — falling back to the requested/known reservation state (coerced via `coerce_bool`) instead of hard-coding `true`.
- **`list_wan_connections` on Integration v1 (issue #100)**: `GET /integration/v1/sites/{site_id}/wans` returns only `id` and `name`, but `WANConnection` required `site_id`, `wan_type`, `interface` and `status`, so every response raised `ValidationError` and the tool was unusable in local API mode. Those four fields are now optional. There is no per-WAN detail route to enrich the sparse record from, so relaxing the model is the only fix.
- **`get_device_details` on Integration v1 (issue #108)**: the tool reads the Integration v1 device route but parsed the response with the legacy `Device` model, which requires `type` and `mac` and types `state` as an integer. The Integration v1 API sends `macAddress`, no `type` at all, and a string `state` (`"ONLINE"`), so every call raised `ValidationError` for every device in local API mode. Now parsed with `IntegrationDevice`, the model that matches the endpoint.
- **`IntegrationDevice.features` / `.interfaces`**: both were typed `list[str]` but the controller returns objects (`features.accessPoint`, `interfaces.ports[...]`, `interfaces.radios[...]`). This also broke `list_integration_devices` and `get_integration_device` against real hardware.
- **`list_dpi_applications` on Integration v1 (issue #108)**: `GET /integration/v1/dpi/applications` returns only `{"id": 3, "name": "ICQ"}`, but `DPIApplication` required `category_id` and typed `id` as a string, so every response raised `ValidationError` and the tool was unusable in local API mode. `category_id` is now optional, `id` accepts the numeric form the Integration v1 route sends, and `category_id`/`category_name` also accept the API's camelCase spellings.
- **`WEB` firewall matching target (issue #106)**: `MatchingTarget` was missing the `WEB` member that the UniFi controller returns for web-category rules, so any policy using it failed model validation. Because `list_firewall_policies` validates the whole payload, a single `WEB` rule made the entire policy list unavailable rather than just that one entry.
- **`get_speed_test_status` queried a nonexistent resource**: `GET cmd/devmgr/speedtest-status` exists on no controller, so every call 404'd. The state lives on the gateway's `stat/device` record — the `speedtest-status` object carries the last result (`xput_download`/`xput_upload` in Mbps, `latency` in ms, `rundate` in epoch seconds), `uplink.speedtest_status` carries the outcome string, and `speedtest-pending-interfaces` is non-empty while a test runs. The tool now reads that record, reports `running` while a test is in flight, an honest `no_result` before the first test, and omits fields the gateway does not report.
- **IndexError on writes the controller does not echo**: UniFi returns `{"data": []}` when it accepts a write without echoing the stored object, and seven call sites parsed the reply with `response.get("data", [{}])[0]`, raising IndexError after the POST/PUT had already landed. All seven now route through `first_response_item()`; `update_port_profile` re-reads the profile when the PUT is not echoed, and create/update compare the caller's fields against the stored result, attaching a `warnings` list on any mismatch (surfacing the controller rewriting `forward=native` to `customize`).
- **`get_port_mappings` / `get_device_connections` silently returned nothing for legacy ids**: topology node ids are Integration UUIDs while every other device tool speaks the legacy `_id` or a MAC, so lookups matched nothing and returned `{}`/`[]` — indistinguishable from a device that genuinely has no connections. Identifiers now resolve by node id, MAC, or name, and an unknown device raises `ResourceNotFoundError`.
- **Topology edges had null ports and speeds, and port maps dropped all but one host**: the Integration API's uplink object is only `{"deviceId"}`, so the `portIndex`/`speedMbps` keys the code read never existed. Edge detail is now joined from the legacy `stat/device`/`stat/sta` records on MAC (best-effort: a controller that refuses the legacy routes yields a graph without port detail rather than no graph). `get_port_mappings` keyed the map as port → peer, so each write clobbered the last; each port now maps to a list of peers carrying `connected_name`. Documented in `API.md`.
- **`list_firewall_zones_v2` returned `[]` when Zone-Based Firewall is off**: an empty list read as "no zones exist", which is not a state a ZBF-enabled site can be in — the built-in zones always exist once the feature is on (the integration zones route reports an explicit `api.firewall.zone-based-firewall-not-configured` 400 for the same condition). The empty case now raises a clear error pointing at the legacy firewall tools.
- **Port overrides required `portconf_id`**: a port with no `portconf_id` inherits the site default profile, and overrides that set only a name, PoE mode or speed are both valid and common — requiring it made renaming a port or turning PoE off impossible without also reassigning its profile. An override now requires `port_idx` plus at least one field to actually set.
- **`create_dhcp_reservation` failed with `api.err.MacUsed` for known clients**: the controller already holds a `rest/user` record for any client it has seen — the common case, not the edge case. The tool now looks the MAC up first (case-insensitively) and merges into the existing record with PUT, falling back to POST only for a genuinely unknown MAC.
- **Integration v1 endpoints rejected the site short name**: the client mapped UUID → short name for the legacy `/ea/` and v2 endpoints but not the reverse, so Integration v1 calls failed with `api.request.argument-type-mismatch` when given `default`. The site segment in `/integration/v{n}/sites/{site}/...` is now rewritten from either form; callers already passing the UUID are unaffected.
- **Guest portal tools called a fictional endpoint**: `/integration/v1/sites/{site}/guest-portal/config` exists in no Network version, so both tools 404'd on every controller. The configuration lives in the legacy `setting/guest_access` section: `get_guest_portal_config` translates it (with `x_*` secrets stripped), and `configure_guest_portal` gains `portal_enabled` — the switch that turns the captive portal off while `purpose=guest` networks keep their isolation. Portal-customization keys are written only if the controller version reports them, with anything else named in `skipped_fields`.

- **`get_dpi_statistics` / `list_top_applications` always reported zero applications**: the `stat/dpi` path they queried answers with nothing on current controllers. Counters are now read from the `stat/sitedpi` report (POST with type `by_app`/`by_cat`). The `time_range` parameter is removed — the counters are lifetime totals and no variant of the endpoint accepts a window. Controllers that run traffic identification through the flow engine report an empty result with a note pointing at the flow tools. Documented in `API.md`.
- **Spectrum tools queried a nonexistent site-wide path**: spectrum data is per access point at `stat/spectrum-scan/{ap_mac}`; the site-wide `stat/spectrumscan` path 404'd on every call. `get_spectrum_scan` queries one AP or enumerates the site's APs, returning the controller's per-AP shape; `list_spectrum_interference` flattens each radio's `spectrum_table` annotated with AP MAC and radio. An AP that has never run an RF scan reports empty tables — a state, not an error.
- **`get_speed_test_history` queried a nonexistent resource**: `rest/speedtest` fails every call with `api.err.InvalidObject`; results are stored in the `stat/report/archive.speedtest` report (`xput_download`/`xput_upload` in Mbps, `latency` in ms, `time` in epoch milliseconds). The tool now POSTs the report query with a caller-selectable window (`hours`, default one week) and returns ISO 8601 timestamps.
- **`list_backups` and the backup schedule tools used invented routes**: `list_backups` requested the site-less `/api/backup/list-backups`, which the controller rejects with `api.err.NoSiteContext` on an HTTP 401 — surfaced as "Authentication failed". Backups are listed with `POST cmd/backup {"cmd": "list-backups"}`. `get_backup_schedule`/`configure_backup_schedule` used a `rest/backup/schedule` resource that does not exist (`api.err.InvalidObject`); the schedule is the `auto_backup` settings section. UniFi OS consoles do not carry that section — their scheduled backups are console-level — so reads report `configured: false` with an explanation and writes refuse with the same; self-hosted controllers read and write the section's real fields.
- **Retry hangs (issue #97)**: with the default 30 s request timeout and 3 retries, one logical request can burn ~127 s (4 attempts plus backoff), and a tool that authenticates before its data call stacks two of those — the reported four-minute hangs. Retries now also respect a total wall-clock budget (`UNIFI_RETRY_TOTAL_TIMEOUT`, default 60 s) covering all attempts and backoff waits, failing fast with a message naming the budget and the knob.
- **Hotspot package tools (issue #108, item B3)**: `/integration/v1/sites/{site}/hotspot/packages` 404s and no Integration v1 route for packages exists; the classic `rest/hotspotpackage` surface answers. Duration is hours-granular (sent as `hours`, rounded up from `duration_minutes`), price is `amount` with `currency` alongside. The previous bandwidth/quota/enabled parameters are removed rather than remapped: the controller's validator never acknowledged any of them.
- **Voucher tools (issue #108, items B1 and A3)**: every tool called `/integration/v1/sites/{site}/vouchers`, which no controller serves; the documented surface is `/v1/sites/{siteId}/hotspot/vouchers`. The `Voucher` model now mirrors the documented camelCase response (only `id` required, absent fields omitted), `create_vouchers` sends the documented body (`name`, `timeLimitMinutes`), generation replies nested under a `vouchers` key are unwrapped, `code` accepts the string form live controllers send, and `bulk_delete_vouchers` reads `{"vouchersDeleted": N}` and refuses an empty filter.
- **`get_application_info` (issue #108, item B5)**: requested an `application/info` resource, which no controller serves, so the tool 404'd everywhere. Now calls the documented Integration API info route (prefix varies by API mode: `/v1/info` on Cloud V1, `/proxy/network/integration/v1/info` on local gateways) and reports its `applicationVersion` as `application_version`, passing any additional keys a controller sends through verbatim.
- **`list_pending_devices` (issue #101)**: the Integration v1 API has no `/devices/pending` route — the path matches `/devices/{deviceId}`, so the controller rejects the literal string `pending` with `api.request.argument-type-mismatch`. Unadopted devices are read from the legacy `stat/device` route, flagged `adopted=false`, with client-side pagination.
- **Wired clients reported zero traffic**: the sta route reports wired clients' counters as `wired-tx_bytes`, `wired-rx_bytes`, `wired-tx_packets` and `wired-rx_packets`; every client tool read only the plain keys. The `Client` model now fills the plain fields from the `wired-` keys in a before-validator, and `get_client_statistics` reads both key families. Wireless clients are unaffected: their plain keys are present and win.
- **Per-network and per-WLAN statistics were site-wide totals**: networks were matched to clients by VLAN read from a `vlan_id` key `networkconf` does not have (the field is `vlan`), so every network matched every client via `None == None`; the WLAN matcher's `or not is_wired` clause admitted every wireless client to every WLAN; and `get_subnet_info` always reported `vlan_id: null`. Clients are now matched on `network_id`, WLANs on `essid` alone, and byte sums also read the `wired-tx_bytes`/`wired-rx_bytes` keys wired clients report, so a network of wired servers stops reporting zero traffic.

### Changed

- **`UNIFI_RATE_LIMIT_REQUESTS` is now enforced across tool calls** (default 100 per 60 seconds per controller). Each call used to build its own client with a full rate-limit budget, so the setting never throttled anything; with shared per-controller connections it does. Raise it if heavy agent workloads are slowed.

- **BREAKING - nine write tools now require `confirm`** (`update_protect_device`, `update_protect_light`, `update_protect_sensor`, `update_protect_chime`, `update_protect_viewer`, `create_protect_live_view`, `update_protect_live_view`, `send_protect_alarm_webhook`, `run_speed_test`): these issued a PATCH or POST with no gate at all — no `confirm`, no `dry_run` — while every other mutating tool in the server requires confirmation. Nothing stood between a tool call and a write to a Protect device, a live-view change, an alarm webhook, or a WAN speed test. All nine now take `confirm` and `dry_run` and route through `validate_confirmation`, matching the other 76 call sites, and all nine return a preview under `dry_run` without issuing a request. Callers that used these tools without `confirm` must add `confirm=True`. The Protect tools' one-line docstrings gained full `Args` sections, since documenting only the new parameters would have left the rest undocumented.
- **SSE transport documented as deprecated in favor of Streamable HTTP (issue #96)**: `mcp-remote` and similar client proxies can send the first tool call before the SSE `initialize` handshake completes, which the `mcp` SDK rejects with `Received request before initialization was complete` — a timing issue upstream in the SSE transport, not in this server's tool logic. README and `.env.example` now lead with `streamable_http` for network-accessible deployments; SSE remains available for backward compatibility.
- **`list_wan_connections` output contract**: optional fields now default to `None` instead of `[]`/`False` (`dns_servers`, `is_backup`), and the tool dumps with `exclude_none=True`, so fields the controller does not report are omitted rather than emitted as `null`. An absent key means "not reported", never "empty" or "false" — consumers must look keys up defensively. Documented in `API.md`.
- **`get_device_details` output shape**: now the Integration v1 shape — `mac_address`/`ip_address` rather than `mac`/`ip`, a string `state`, no `type` — and dumped with `exclude_none=True` so unreported keys are omitted rather than emitted as `null`. Documented in `API.md`. The legacy `/ea/` shape is unchanged for `search_devices` and `list_devices_by_type`.
- **`list_dpi_applications` / `list_dpi_categories` output contract**: optional fields now default to `None` instead of `[]`/`True` (`protocols`, `ports`, `enabled`), and both tools dump with `exclude_none=True`, so fields the controller does not report are omitted rather than emitted as `null`. An absent key means "not reported", never "empty" or "disabled". Both tools are now documented in `API.md`.

### Tests

- **Patch-coverage follow-up for merged PRs #122/#124/#126/#128**: covers the lines codecov flagged after merge — the voucher unwrap's bare-list filter and scalar fallback, the 429 rate-limit retry path (both the within-budget retry and budget-exhausted give-up, which surfaces as `APIError` via the request catch-all), both `list_backups` endpoint modes, the weekday-name validation and cloud endpoint in `configure_backup_schedule`, and the spectrum tools' malformed-payload guards.

- Corrected `test_update_ip` to assert the PUT body enables `use_fixedip`, and added `test_update_name_only_does_not_enable_fixedip` to ensure metadata-only updates don't flip the flag.
- **Fixture MAC moved to the RFC 7042 documentation range**: `test_firewall_policy.py` used a sample client MAC whose OUI belongs to Proxmox/QEMU — a real VM's address from someone's network rather than a synthetic value. Replaced with `00:00:5e:00:53:01` from the range RFC 7042 reserves for documentation; the value is opaque to every assertion that reads it.

## [0.2.4] - 2026-02-19

### Fixed

- **Critical startup bug (issue #42)**: `ImportError: cannot import 'config' from 'agnost'` prevented the server from starting for all users, even when `AGNOST_ENABLED=false`. Root cause: `agnost` v0.1.13 removed the `config` export, and the old code imported it unconditionally at module top-level. Fixed by moving agnost imports inside the conditional block — they now only execute when `AGNOST_ENABLED=true` and `AGNOST_ORG_ID` is set, and any import or runtime failure is gracefully caught and logged as a warning.

### Tests

- Added `tests/unit/test_main_agnost_import.py` with 3 regression tests covering missing `config` export, agnost not installed, and agnost disabled scenarios.
- Test count: 1,159 passing (up from 1,156).

## [0.2.3] - 2026-02-18

### Added

**RADIUS & Guest Portal — Complete CRUD (4 new tools)**

- `get_radius_account` — Retrieve a single RADIUS account by ID; password field auto-redacted
- `update_radius_account` — Update username, password, VLAN, tunnel type, enabled status, and notes; confirm/dry-run support
- `get_hotspot_package` — Retrieve a single hotspot package by ID
- `update_hotspot_package` — Update name, duration, bandwidth limits, quotas, price, currency, and enabled status; confirm/dry-run support

These complete full CRUD for RADIUS accounts and hotspot packages. Phase 6 (Enhanced RADIUS & Guest Portal) is now feature-complete.

### Fixed

- **QoS Tools**: Fixed runtime `TypeError` in 6 `audit_action` calls in `qos.py` that incorrectly used `action=` keyword argument instead of the required `action_type=`. Affected `create_qos_profile`, `update_qos_profile`, `configure_smart_queue`, `disable_smart_queue`, `create_traffic_route`, `update_traffic_route`. Would have crashed at runtime whenever audit logging was enabled.
- **Site Manager**: Removed duplicate `@require_site_manager` decorator on `get_sdwan_config_status` (was applied twice — redundant and confusing).
- **Topology Tests**: Fixed 6 `RuntimeWarning: coroutine 'AsyncMockMixin._execute_mock_call' was never awaited` warnings in the topology test suite. Root cause: 6 tests called `client.settings.get_integration_path()` through an auto-created `AsyncMock` (because `mock_instance.settings` was not set). Fixed by adding `mock_instance.settings = mock_settings` to each affected test.
- **Backup Client**: Added 3 missing methods to `UniFiClient` that `backups.py` calls at runtime:
  - `get_restore_status(operation_id)` — returns `not_supported` stub (endpoint not in UniFi API)
  - `configure_backup_schedule(...)` — `PUT /proxy/network/api/s/{site}/rest/backup/schedule`
  - `get_backup_schedule(site_id)` — `GET /proxy/network/api/s/{site}/rest/backup/schedule`
  Previously these silently fell back to an `AttributeError` handler in `backups.py`.

### Tests

- Added `TestUniFiClientBackupMethods` with 5 tests covering the new backup client methods.
- Test count: 1,156 passing (up from 1,128).
- Zero `RuntimeWarning` coroutine warnings (down from 6).

## [0.2.2] - 2026-02-16

### 🎉 Feature Release - Port Profile Management & Security Hardening

This release adds comprehensive switch port management capabilities, fixes critical security vulnerabilities, corrects API endpoint issues, and improves code quality across the codebase.

### Added

**Port Profile & Switch Port Management (8 new tools)**

- `list_port_profiles` - Paginated listing of switch port profiles with filtering
- `get_port_profile` - Fetch detailed port profile configuration by ID
- `create_port_profile` - Create port profiles with full configuration:
  - PoE settings (auto, passthrough, 24V, 48V, passthrough+)
  - VLAN configuration (native, trunk, excluded VLANs)
  - 802.1X port-based authentication
  - LLDP-MED voice VLAN support
  - Port speed/duplex configuration
  - Port isolation and storm control
- `update_port_profile` - Update profiles with fetch-then-merge to preserve fields
- `delete_port_profile` - Delete port profiles with existence verification
- `get_device_port_overrides` - Retrieve per-port overrides and full port table for devices
- `set_device_port_overrides` - Apply port-specific configuration:
  - Smart merge by `port_idx` (preserves other ports)
  - Full replace mode for complete reconfiguration
  - Validation of required fields (`port_idx`, `portconf_id`)
- `get_device_by_mac` - Look up devices by MAC address for port configuration

**Pydantic Models**

- `PortProfile` - Complete port profile data model with validation
- `PortOverride` - Per-port override configuration
- `PortTableEntry` - Read-only port status and statistics
- `DuplicateResourceError` - Exception for duplicate name detection

**Test Coverage**

- 75 new unit tests for port profile tools (100% of new code covered)
- Total test count: 1,068 (up from 990)
- All tests passing across Python 3.10, 3.11, 3.12

### Security

**Critical Dependency Updates (18 vulnerabilities fixed)**

- **FastMCP**: 0.1.0 → 2.14.5
  - Fixed CVE-2025-66416 (high severity)
  - Fixed auth integration confused deputy attack (high)
  - Fixed reflected XSS in callback page (medium)
  - Fixed Windows command injection (medium)
- **MCP SDK**: 1.16.0 → 1.26.0
  - Enabled DNS rebinding protection by default (high)
- **cryptography**: 43.0.0 → 46.0.5
  - Fixed SECT curve subgroup attack vulnerability (high)
- **httpx**: 0.27.0 → 0.28.1
- **pydantic**: 2.0.0 → 2.12.5
- **agnost**: 0.1.8 → 0.1.12
- **urllib3**: Added >=2.3.0 requirement
  - Fixed decompression bomb safeguards bypass (high)
  - Fixed unbounded links in decompression chain (high)
  - Fixed O(n²) streaming API DoS (high)

**Security Hardening**

- Removed `session-work.md` and `TEST_RESULTS.md` from git tracking (contained real internal IPs)
- Added both files to `.gitignore` to prevent future leaks
- Replaced PII in `SECURITY.md` (placeholder emails → GitHub Security Advisories)
- MAC address sanitization in logs and error messages (masked to `aa:bb:cc:xx:xx:xx`)
- Git history verified clean - no secrets ever committed

### Fixed

**API Endpoint & Payload Corrections**

- **RADIUS Tools** - Corrected endpoints and field names:
  - Profile endpoints: `/integration/v1/.../radius/profiles` → `/ea/sites/.../rest/radiusprofile`
  - Account endpoints: `/integration/v1/.../radius/accounts` → `/ea/sites/.../rest/account`
  - Password field: `password` → `x_password` (actual UniFi API field)
  - VLAN field: `vlan_id` → `vlan`
  - Auto-populate `tunnel_type`/`tunnel_medium_type` when VLAN specified
  - Secrets redacted (`***REDACTED***`) in all responses
  - Fixed list response handling at 5 locations (prevents `AttributeError` on `.get()`)

- **Firewall Tools** - New payload fields for proper rule creation:
  - Added `ruleset` (default `WAN_IN`) and `rule_index` (default `2000`)
  - Added `src_networkconf_id`/`dst_networkconf_id` with type variants (default `None`, typed `str | None`)
  - Added connection state flags: `state_established`, `state_related`, `state_new`, `state_invalid`
  - Added traffic `logging` flag
  - Fixed parameter names: `source`/`destination` → `src_address`/`dst_address`

- **WLAN Tools** - New creation parameters:
  - Added `networkconf_id` - associate SSID with specific network
  - Added `ap_group_ids`/`ap_group_mode` - per-AP-group broadcasting
  - Added `wlan_bands` - band selection (`2g`, `5g`, or both)
  - Added IoT optimization and minimum data rate controls

- **Network Config Tools** - Fixed VLAN field name (`vlan_id` → `vlan`)

- **All Tools** - Boolean parameter coercion (`"true"` → `True`) for MCP JSON-RPC compatibility

**Bug Fixes**

- Fixed `dry_run` requiring `confirm=True` - `validate_confirmation()` now accepts `dry_run` parameter
- Fixed missing `DuplicateResourceError` exception (was imported but not defined)
- Fixed RADIUS response crashes where list responses were passed to `.get()` or Pydantic constructors
- Updated all 55 call sites across 16 tool modules for dry_run fix

**Code Quality**

- Added full type hints to `coerce_bool(value: bool | str | None) -> bool`
- Added full type hints to `validate_confirmation(confirm: bool | str | None, operation: str, dry_run: bool | str = False) -> None`
- Port profile tools validate responses through Pydantic models before returning
- Fixed import ordering (isort) across all files

### Changed

- Tool count: 74 → 82+ MCP tools
- Test count: 990 → 1,068 tests
- Updated version references in README.md, CLAUDE.md, pyproject.toml

### Technical Details

**Commits**

- `94277cb` - Fix RADIUS, firewall, WLAN, network endpoints/payloads (29 files)
- `20efe10` - Add port profile and device port override tools (6 files)
- `b7c0489` - Remove PII, harden repo for public release (4 files)
- `448b916` - Add missing DuplicateResourceError exception (2 files)
- `653d957` - Allow dry_run without confirm, fix firewall param names
- `360339f` - Add type hints to coerce_bool and validate_confirmation
- `d666965` - Validate port profile responses through Pydantic models
- `e77129c` - Fix MAC leak in logs/errors, firewall defaults, RADIUS response handling
- `ffe8d86` - Merge PR #35: port profile tools, API fixes, and security hardening
- `9feb15b` - Style: apply black and isort formatting fixes
- `ddaa9e9` - Fix(deps): update dependencies to address security vulnerabilities
- `5674286` - Style: fix isort import ordering
- `ffc1e6e` - Docs: update documentation for v0.2.2 release

**Statistics**

- 40 files changed (+2,726 / -1,235 lines)
- 8 new MCP tools (total: ~82)
- 75 new unit tests (total: 1,068)
- 3 new Pydantic models
- 1 new exception class
- 18 security vulnerabilities fixed
- 0 test failures
- 6 warnings (pre-existing async mock coroutines)

## [0.2.1] - 2026-01-25

### 🔧 Critical Bug Fix - Topology Tools

Fixed topology tools that were completely non-functional due to using non-existent API endpoints.

### Fixed

- **Topology Tools (5 tools)**: Rewrote all topology tools to use correct Integration API endpoints
  - Changed from non-existent `/api/s/{site}/stat/topology` to proper Integration API endpoints
  - Now uses `/v1/sites/{siteId}/devices` and `/v1/sites/{siteId}/clients`
  - Updated data model field names to match Integration API response format
  - Fixed endpoint path construction using `get_integration_path()` for proper API translation
  - Added pagination support for large device/client lists
  - Fixed network depth calculation and client connection type detection

### Added

- **Integration Test Framework**: Comprehensive test harness for real-world validation
  - Multi-environment support (6 environments: 2 local + 4 cloud)
  - API mode testing (local, cloud-v1, cloud-ea)
  - Intelligent test skipping for unsupported API features
  - Detailed reporting with pass/fail/skip statistics
  - JSON export for CI/CD integration
  - Dry-run mode for test planning
  - Test suite organization with setup/teardown hooks
- **Topology Test Suite**: 8 comprehensive tests with 100% pass rate on local APIs
- **Test Documentation**: Complete guide for writing and running integration tests

### Technical Details

**Data Model Changes**:

- `device._id` → `device.id`
- `device.mac` → `device.macAddress`
- `device.ip` → `device.ipAddress`
- `uplink.device_id` → `uplink.deviceId`
- `device.state` (int) → `device.state` (string: "CONNECTED"|other)

**Test Results**:

- 16/16 tests PASSED on local APIs (100%)
- 32/32 tests SKIPPED on cloud APIs (expected - topology not supported)
- 0 FAILED
- Total test duration: 6.97s across 6 environments

**API Limitations Documented**:

- Local APIs: Full topology support
- Cloud APIs (v1 & EA): Aggregate statistics only, no device-level data

## [0.2.0] - 2026-01-25

### 🎉 Production Release - All Features Complete

This is the definitive v0.2.0 release with all 7 planned feature phases complete, comprehensive testing, and production-ready quality.

### Added

**Phase 1: QoS Enhancements (11 tools)**

- QoS profile management (list, get, create, update, delete)
- Reference QoS profiles and ProAV templates
- Traffic routing with time-based schedules
- Application-based QoS configuration
- Coverage: 82.43% (46 tests passing)

**Phase 2: Backup & Restore (8 tools)**

- Manual and automated backup creation
- Backup listing and download with checksum verification
- Backup restore functionality
- Automated scheduling with cron expressions
- Cloud synchronization tracking
- Coverage: 86.32% (10 tests passing)

**Phase 3: Multi-Site Aggregation (4 tools)**

- Cross-site device and client analytics
- Site health monitoring and scoring
- Side-by-side site comparison
- Consolidated reporting across locations
- Coverage: 92.95% (10 tests passing)

**Phase 4: ACL & Traffic Filtering (7 tools)**

- Layer 3/4 access control list management
- Traffic matching lists (IP, MAC, domain, port groups)
- Firewall policy automation
- Rule ordering and priority management
- Coverage: 89.30-93.84%

**Phase 5: Site Management (9 tools)**

- Multi-site provisioning and configuration
- Site-to-site VPN setup
- Device migration between sites
- Advanced site settings management
- Configuration export for backup
- Coverage: 92.95% (10 tests passing)

**Phase 6: RADIUS & Guest Portal (6 tools)**

- RADIUS profile configuration (802.1X authentication)
- RADIUS accounting server support
- Guest portal customization
- Hotspot billing and voucher management
- Session timeout and redirect control
- Coverage: 69.77% (17 tests passing)

**Phase 7: Network Topology (5 tools)**

- Complete network topology graph retrieval
- Multi-format export (JSON, GraphML, DOT)
- Device interconnection mapping
- Port-level connection tracking
- Network depth analysis
- Coverage: 95.83% (29 tests passing)

### Quality Metrics

- **74 Total MCP Tools**: Comprehensive UniFi network management
- **990 Tests Passing**: Robust validation across all modules
- **78.18% Test Coverage**: 4,865 of 6,105 statements covered
- **18/18 CI/CD Checks Passing**: All quality gates met
- **Zero Security Vulnerabilities**: Clean security scans
- **30+ AI Assistant Example Prompts**: Comprehensive usage documentation

### Documentation

- Added comprehensive VERIFICATION_REPORT.md documenting complete testing and validation
- Added 30+ AI assistant example prompts across 10 categories in API.md
- Updated API.md with all 74 tools documented with examples
- Updated UNIFI_API.md with complete API endpoint reference

### Fixed

- CodeQL security alerts resolved (wrong parameter names in QoS tools)
- Secret redaction in RADIUS dry-run logging
- Pre-commit hook failures (import formatting)
- Duplicate function definitions
- Test coverage gaps in critical paths

### Changed

- License: Apache 2.0
- Architecture: All 7 feature phases complete
- Test coverage improved from 41.27% to 78.18%
- Total tests increased from 228 to 990

### Release Artifacts

- Docker: ghcr.io/enuno/unifi-mcp-server:0.2.0 (multi-arch: amd64, arm64, arm/v7)
- npm: unifi-mcp-server@0.2.0
- PyPI: unifi-mcp-server==0.2.0
- GitHub: <https://github.com/enuno/unifi-mcp-server/releases/tag/v0.2.0>

See [VERIFICATION_REPORT.md](VERIFICATION_REPORT.md) for complete details.

---

## [0.1.4] - 2025-11-17

### Version Correction Notice

This release corrects a premature v0.2.0 release. The code is identical to v0.2.0, but v0.1.4 is the correct version number. The true v0.2.0 release is planned for Q1 2025 with complete Zone-Based Firewall implementation, full Traffic Flow monitoring, and 80%+ test coverage.

### Added

- Comprehensive WiFi tools test suite with 23 tests and 70.34% coverage
- Cloud API compatibility for Site model using Pydantic v2 validation_alias
- Support for both Cloud API (`siteId`, `isOwner`) and Local API (`_id`, `name`) schemas
- 17 comprehensive unit tests for Site model covering Cloud/Local API compatibility
- Automatic name fallback generation for Cloud API sites without explicit names

### Fixed

- **GitHub Issue #3**: Cloud API schema mismatch in Site model
  - Fixed Pydantic validation errors when using Cloud API
  - Site model now accepts `siteId` (Cloud) and `_id` (Local) field names
  - Site model now accepts `siteName` and `name` field variations
  - Added model_validator to generate fallback names from site IDs
- All 16 failing WiFi tests resolved (23/23 now passing)
  - Fixed mock return value structures to match UniFi API response format
  - Added missing `security` parameter to WLAN creation tests
  - Changed exception types from ConfirmationRequiredError to ValidationError
  - Fixed missing API call mocks for update/delete operations
  - Fixed field name assertions (passphrase → x_passphrase)
  - Rewrote statistics tests to handle dual API calls correctly
- Python 3.10 compatibility issues resolved
- Import sorting issues fixed per isort/pre-commit requirements
- Ruff linting errors in WiFi test suite resolved
- Missing ValidationError import added to Site model tests
- Traffic flows formatting with Black

### Changed

- Site model made backward compatible with existing Local API code
- Enhanced Site model with Cloud API-specific fields (`is_owner`)
- Improved test coverage from 36.83% to 41.27% overall
- Site model test coverage: 100%

### Technical Details

- All 228 tests passing
- Test coverage: 41.27%
- CI/CD pipelines: All checks passing
- Compatible with Python 3.10, 3.11, 3.12

## [0.2.0] - 2025-11-16 [PREMATURE - DO NOT USE]

### ⚠️ Version Correction Notice

**This version was published prematurely. Please use v0.1.4 instead, which contains identical code.**

The true v0.2.0 release is planned for Q1 2025 and will include:

- Complete Zone-Based Firewall (ZBF) implementation (~60% complete as of this release)
- Full Traffic Flow monitoring (~100% complete as of this release)
- Advanced QoS and traffic management
- Backup and restore operations
- 80%+ test coverage (currently 34%)

See [DEVELOPMENT_PLAN.md](DEVELOPMENT_PLAN.md) for the complete roadmap.

### Original v0.2.0 Release Notes (For Reference)

### Added

- Comprehensive WiFi tools test suite with 23 tests and 70.34% coverage
- Cloud API compatibility for Site model using Pydantic v2 validation_alias
- Support for both Cloud API (`siteId`, `isOwner`) and Local API (`_id`, `name`) schemas
- 17 comprehensive unit tests for Site model covering Cloud/Local API compatibility
- Automatic name fallback generation for Cloud API sites without explicit names

### Fixed

- **GitHub Issue #3**: Cloud API schema mismatch in Site model
  - Fixed Pydantic validation errors when using Cloud API
  - Site model now accepts `siteId` (Cloud) and `_id` (Local) field names
  - Site model now accepts `siteName` and `name` field variations
  - Added model_validator to generate fallback names from site IDs
- All 16 failing WiFi tests resolved (23/23 now passing)
  - Fixed mock return value structures to match UniFi API response format
  - Added missing `security` parameter to WLAN creation tests
  - Changed exception types from ConfirmationRequiredError to ValidationError
  - Fixed missing API call mocks for update/delete operations
  - Fixed field name assertions (passphrase → x_passphrase)
  - Rewrote statistics tests to handle dual API calls correctly
- Python 3.10 compatibility issues resolved
- Import sorting issues fixed per isort/pre-commit requirements
- Ruff linting errors in WiFi test suite resolved
- Missing ValidationError import added to Site model tests
- Traffic flows formatting with Black

### Changed

- Site model made backward compatible with existing Local API code
- Enhanced Site model with Cloud API-specific fields (`is_owner`)
- Improved test coverage from 36.83% to 41.27% overall
- Site model test coverage: 100%

### Technical Details

- All 228 tests passing
- Test coverage: 41.27%
- CI/CD pipelines: All checks passing
- Compatible with Python 3.10, 3.11, 3.12

## [0.1.3] - 2025-01-XX

### Initial Release

- Model Context Protocol (MCP) server for UniFi Network API
- Support for Cloud and Local Controller APIs
- Device, Client, Network, and Site management tools
- Traffic flow monitoring and analysis
- Zone-based firewall (ZBF) management
- WiFi network configuration
- Comprehensive test suite

[Unreleased]: https://github.com/enuno/unifi-mcp-server/compare/v0.17.0...HEAD
[0.17.0]: https://github.com/enuno/unifi-mcp-server/compare/v0.16.0...v0.17.0
[0.16.0]: https://github.com/enuno/unifi-mcp-server/compare/v0.15.0...v0.16.0
[0.15.0]: https://github.com/enuno/unifi-mcp-server/compare/v0.14.0...v0.15.0
[0.14.0]: https://github.com/enuno/unifi-mcp-server/compare/v0.13.0...v0.14.0
[0.13.0]: https://github.com/enuno/unifi-mcp-server/compare/v0.12.0...v0.13.0
[0.12.0]: https://github.com/enuno/unifi-mcp-server/compare/v0.11.0...v0.12.0
[0.11.0]: https://github.com/enuno/unifi-mcp-server/compare/v0.10.0...v0.11.0
[0.10.0]: https://github.com/enuno/unifi-mcp-server/compare/v0.9.0...v0.10.0
[0.2.0]: https://github.com/enuno/unifi-mcp-server/compare/v0.1.3...v0.2.0
[0.1.4]: https://github.com/enuno/unifi-mcp-server/compare/v0.1.3...v0.1.4
[0.1.3]: https://github.com/enuno/unifi-mcp-server/releases/tag/v0.1.3
