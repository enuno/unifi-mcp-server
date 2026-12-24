# UniFi MCP Server Development Plan

**Document Version:** 2026-12-10 release 0.14.0 (revision basis `main` at `904e89b`; prior revision 2026-11-30 release 0.13.0; prior reconciliation 2026-11-08 `311fce7714bbda5d77b581a381c4e19feacdeb8a`; `pyproject.toml` 0.14.0)
**Historical Source Plan:** `~/INTEGRATION/Unifi-Evolution.md` (not present on this host at reconciliation; see `SPEC.md` and `docs/COMPETITOR_GAP_RECONCILIATION.md` for usable evidence)
**Historical Repository Baseline:** 343 MCP tools / 60 modules / 3,152 passing tests / 93% coverage were earlier receipts, NOT a current run or current count; use the live registry and fresh checks below.
**API Spec Baseline** (audited 2026-09-26, re-audited 2026-10-27, Protect pin refreshed 2026-11-16): UniFi Network **v11.0.97** (endpoint-stable since v10.6.106/v10.3.55), UniFi Protect **v7.4.96** (snapshot `scripts/protect-api-spec-v7.4.96.json`; v7.3.68/v7.3.70 retained for diffs), Site Manager v1.0.0; newly published (2026-09-26, unchanged on re-audit): Mobility v1.0.0, InnerSpace v1.3.23, Carrier Fabric v1.0.0 (artifacts in `scripts/`)
**Release Target Baseline** (audited 2026-10-22, §2.4): UniFi Network **v11.0.83** (requires UniFi OS **6.0.10+**) and UniFi OS **6** — compatible per released documentation, with two platform-level breaks and four items still pending live-controller verification
**Current Phase:** Phase 8 in progress (Phases 0–7 complete; Phase 8's hardware-independent deliverables — the compatibility doc, USG-gating detection, N1's and N3's doc halves — landed 2026-10-27; N3's tool-output half landed 2026-10-29 with the `statistics_note` caveat, and the 10.6.109 live baselines for checklist steps 1–4 plus an early N1 answer were captured 2026-10-29 — `.analysis-reports/live-controller-10.6-baseline-2026-10-29/report.md`; the Network 11 "after" halves, step 5's UI capture, and N5's field name remain open)

---

## 1. Executive Summary

This plan defines the path from the current UniFi Network-centric server to a production-grade, multi-domain MCP platform with Protect, Access, and enterprise-scale operational controls.

The roadmap preserves the current Network and Site Manager baseline while adding the following strategic capabilities:

- native Protect API coverage — complete through v7.3.68/v7.3.70 (v6-era surface plus the 39-operation v7 expansion, §2.3, §4.5a); write paths await hardware verification
- API-spec alignment: codebase and docs pinned to current official specs (Network v11.0.97, Protect v7.3.70) with a repeatable diff/audit workflow, re-run quarterly (§2.3)
- UniFi Network 11 / UniFi OS 6 compatibility — **in progress** (Phase 8, §4): compatible per released documentation; USG-gating detection, the compatibility doc, and the N1/N3 doc-only halves landed 2026-10-27; two platform-level breaks (USG gateways, the standalone Network Application Server) and four items still need a live-controller test before "full support" can be claimed
- Standalone Access API — [actionable, 0/109 implemented](#2026-12-24-product-coverage)
- multi-controller / multi-site orchestration
- dry-run / change-safe execution
- tool-level RBAC
- append-only audit logging
- Prometheus metrics
- A2A agent discovery
- webhook-driven event bus
- task-specific tool exposure profiles
- new API domains: Mobility, InnerSpace, Carrier Fabric (Phase 6, §4.6)
- AI-readable runbooks and domain skills
- standardized developer workflow and registry support

## 1.1 Operator guidance

### Objective

Describe how to execute the plan without losing sight of the current production baseline.

### Prerequisites

- You know the current stable release and the current development phase.
- You can distinguish implemented baseline, planned gap, and post-phase aspiration.
- You have the companion runbooks for the phase you are touching.

### Procedure

1. Verify the current state in the implementation tables before updating any phase language.
2. Update the narrowest phase that covers the requested work.
3. Keep deliverables, scope, and exit criteria aligned across this plan, the roadmap, and the gap report.
4. If a phase introduces operator-facing behavior, add or update the supporting runbook at the same time.
5. Re-read the affected section after editing to ensure the phase story still reads linearly.

### Verification

- The current state table still matches the repo.
- Each phase has a clear goal, deliverables, and exit criteria.
- New operator behavior is documented in a supporting runbook.

### Rollback

- If a change broadens or narrows scope incorrectly, revert the affected phase paragraph/table and restate the boundary cleanly.

### Common failure modes

- Mixing aspirational work into the implemented baseline table.
- Moving one phase forward without updating the roadmap or gap report.
- Describing supporting docs as optional when the operator workflow depends on them.

---

## 2. Current State

### 2.1 Implemented baseline

| Area | Status | Notes |
|---|---:|---|
| Devices | Complete | CRUD, adoption, port actions, statistics, pending devices |
| Clients | Complete | List, details, search, block/unblock, reconnect, DPI |
| Networks | Complete | VLANs, WAN, corporate, VPN networks; full CRUD |
| WiFi / WLANs | Complete | SSID CRUD, statistics, radio config |
| Firewall Zones | Complete | Zone CRUD, assignment, network references |
| Firewall Policies | Complete | Policy CRUD via v2 API |
| ACL Rules | Complete | CRUD and ordering |
| Firewall Groups | Complete | Address and port group CRUD |
| Traffic Flows | Complete | Real-time flows with documented 50-flow cap |
| DPI | Complete | Statistics, top applications, client DPI |
| QoS / Traffic Routes | Partial | Smart Queue read/configure; Traffic Routes read-only from the v2 endpoint (write tools removed in #178 until verified on hardware) |
| Traffic Matching Lists | Complete | CRUD |
| Port Forwarding | Complete | CRUD |
| Port Profiles | Complete | Profile CRUD and device port overrides |
| Switching | Complete | Stacks, MC-LAG, LAGs |
| RADIUS | Complete | Profile CRUD, account CRUD |
| Guest Portal / Hotspot | Complete | Portal config, packages, vouchers |
| Backups | Complete | Trigger, list, download, delete, restore, schedule, status |
| Topology | Complete | Graph data, connections, exports |
| Site VPN | Complete | Site-to-site tunnels, server list |
| WAN / DNS | Complete | Connections, DNS, content filtering |
| DHCP Reservations | Complete | CRUD |
| Site Manager | Partial | Aggregated sites, health, inventory, ISP metrics, SD-WAN read, hosts, version control |
| Device Control | Complete | Upgrade, restart, locate, LED |
| Cloud Connector | Complete | Network and Protect proxy tools |
| Diagnostics | Complete | Speed test, spectrum scan, historical stats |
| Events / Alarms | Complete | Controller events, alarms, neighboring APs |
| Dynamic DNS | Complete | Full CRUD |
| Tagged MACs | Complete | Device tag CRUD on legacy `rest/tag` (local only) |
| Device Migration | Complete | Move between sites (`move-device`), migrate to another controller (`migrate` / `cancel-migrate`); local only |
| Protect | Complete (v7.3.68, mock-tested) | Cameras, devices, NVR, views, events, MCP resources, plus the v7 surface (Phase 5a): arm profiles/alarm control, sirens, speakers, fobs, relays, bridges, link stations, alarm hubs, users, POS ingestion. Write paths await hardware verification |
| Mobility / InnerSpace / Carrier Fabric | Named tools (mock-tested); InnerSpace parameters partial | Phase 6: 8 + 6 + 11 tools over the Site Manager client and Cloud Connector proxy |
| Fleet | Complete | Per-call `controller` routing, Postgres controller registry, shared connection pool, Redis read cache, several replicas, workers and `fleet_*` tools, hardening (fleet Phases 0–5); cloud-account discovery deferred |
| A2A | Complete | Agent card, discovery, delegation, playbooks; `/a2a/*` served behind bearer auth |
| Access controls | Complete | Bearer auth on network transports, roles over risk tiers with server-issued tokens (fleet Phase 2b), `UNIFI_READ_ONLY`, `UNIFI_DRY_RUN`, `UNIFI_PROFILE` (network, devices, security, system, minimal, protect), `confirm=True` and `dry_run` on every write tool |
| Audit logging | Complete | Wrapper-level records for every mutating call, credential redaction, optional payload encryption, HMAC hash chain, append-only Postgres store with `DATABASE_URL`, SIEM export (syslog/TLS, signed webhook, OTLP) with chain-head anchors, retention for Postgres and for rotated JSONL files (verify, archive, delete); design in `docs/FLEET_SCALING_PLAN.md` §3.7 |

### 2.2 Known limitations

- Traffic flow historical trends and streaming are not feasible under the current v2 cap and remain documented as unsupported.
- Traffic Route writes are not available until the v2 write path is verified on real hardware.
- Access is not implemented. The [official reference](docs/api-specs/README.md) documents standalone console support independently of the developer portal.
- Multi-controller orchestration: fleet Phases 0–5 shipped; discovering the consoles behind a cloud account is deferred until per-console routing exists (`docs/FLEET_SCALING_PLAN.md` Phase 4b).
- The Redis webhook event bus is implemented: verified webhook deliveries on `POST /webhooks/unifi` are published to `unifi:webhooks:v1:events` after local handlers run, with origin deduplication and graceful Redis outage handling (`src/fleet/bus.py`, `src/webhooks/receiver.py`, `WEBHOOK_SETUP.md`).
- Tool profiles exist for network, devices, security, system, minimal, and protect. Access is planned; Talk and Drive remain pending vendor specifications per the 2026-10-27 audit.
- **UniFi Network 11 / UniFi OS 6 support is not yet claimed.** Per the 2026-10-22 audit (§2.4) the server is compatible with Network 11.0.83 per released documentation. USG-gated controllers are now flagged automatically in `fleet_health` (landed 2026-10-27); the standalone-Network-Application-Server break has no API signal to auto-detect and needs operator labelling instead. Four items still need a live-controller test before full support can be claimed. Phase 8 (§4) carries the remaining work; the honest current claim is "compatible per released documentation, with four items pending live verification".

### 2.3 API specification baseline (audited 2026-09-26, re-audited 2026-10-27)

Official UniFi API specs are published at `developer.ui.com/{service}/{version}/` as human-readable pages plus machine-readable artifacts: `openapi.json`, `llms.txt`, and Postman collections. Canonical spec snapshots for this audit are committed under `scripts/` (`scraped-api-spec-v10.6.106.json`, `scraped-api-spec-v11.0.97.json`, `protect-api-spec-v7.3.68.json`, `protect-api-spec-v7.3.70.json`, `mobility-api-spec-v1.0.0.json`, `innerspace-api-spec-v1.3.23.json`, `carrier-fabric-api-spec-v1.0.0.json`). Note: only the *current* version of each spec is hosted; older versions are not retrievable, so version-to-version spec diffs require keeping prior snapshots. One pitfall hit during the 2026-10-27 re-audit: `developer.ui.com/{service}/{old-version}/openapi.json` can 404 while a *different*, also-stale version string still resolves and silently serves non-current content (`info.version` reported `0.0.0` either way for Protect) — always probe a few patch versions above the last-known-good one and cross-check against the service's own blog/changelog before trusting a single fetch as "current".

Findings from the Network v10.6.106 / Protect v7.3.68 audit (2026-09-26):

- **Network Integration API is endpoint-stable**: 73 operations across 44 paths — unchanged in count since v10.3.55, and every spec path is already covered by `docs/UNIFI_API.md`. No new implementation work; the doc needs a version bump (10.3.55 → 10.6.106 header, version history) and cleanup of embedded v10.1.68 artifacts (example blobs ~lines 2697/2845, reference links ~line 3793).
- **Protect shipped a major version (v6.2.83 → v7.3.68)**: 74 operations across 55 paths, of which **39 operations are absent from the docs and implementation**. New surface: arm profiles with alarm enable/disable (7 ops), sirens (6), speakers (4), fobs (3), relays (4), bridges (3), link stations (3), alarm hubs (4), Protect users (2), UniFi Identity/ULP users (2), POS transaction ingestion (1).
- **Three entirely new APIs are now published** and unknown to the codebase: **Mobility v1.0.0** (8 ops: device configuration, workspaces, devices, clients), **InnerSpace v1.3.23** (6 ops via Cloud Connector proxy for indoor-location/analytics), **Carrier Fabric v1.0.0** (11 ops: subscribers, service state, service plans).
- **Scraper tooling**: `scripts/update-api-docs.js` pins were bumped to Network v10.6.106 / Protect v7.3.68 (Site Manager v1.0.0 unchanged). The puppeteer-based scrapers (`scrape-api-docs.js` authenticates to the UniFi portal; `update-api-docs.js` appends "new endpoint" sections) are legacy — the direct-download `openapi.json` artifacts above are the modern path and should replace them (Phase 4 item).

Findings from the Network v11.0.97 / Protect v7.3.70 re-audit (2026-10-27, routine quarterly spec-drift check per the guardrail below):

- **Network Integration API remains endpoint-stable**: still 73 operations across 44 paths, zero added/removed. Two optional fields appeared: `reportFlowEnabled` (boolean, defaults `true`) on the `/v1/sites/{siteId}/firewall/policies` create/read/patch schemas, and a new `DISABLED` enum value on the read-only `Wireless radio overview` schema's `txPowerMode` field. **Neither is implementable right now without a live controller**: this server's firewall-policy CRUD (`src/tools/firewall_policies.py`) and AP radio configuration (`src/tools/device_control.py`'s `set_ap_radio_channel`) deliberately call the v2 local API and the legacy `rest/device` endpoint respectively, not the public Integration API paths these two fields belong to — so the Integration API's own schema addition doesn't confirm the v2/legacy endpoints accept or return the same field. Recorded as a documented, deferred capability (see §2.2) rather than coded blind. `docs/UNIFI_API.md` bumped to v11.0.97 header/version-history; `scripts/update-api-docs.js` pins bumped to match.
- **Protect unchanged**: v7.3.70 vs the pinned v7.3.68 snapshot — same 74 operations, 55 paths, 302 schemas, zero property-level diffs. No doc or pin changes needed beyond recording the reconfirmation.
- No new top-level API products appeared in that portal audit (Mobility/InnerSpace/Carrier Fabric unchanged). The separate Access PDF supersedes the portal finding for Access; see the 2026-12-24 matrix.

### 2.4 UniFi Network 11 / UniFi OS 6 compatibility baseline (audited 2026-10-22)

Source: `~/inbox/unifi-network-11-compatibility-audit.pdf` — "UniFi Network 11 Compatibility Audit", 2026-10-22, covering this repository at commit `b4f4f1dd89f23ea6d9229e6f94cf1ae494556405` (2026-10-19) against UniFi Network **11.0.83** (requires UniFi OS **6.0.10+**) and UniFi OS **6**. The 2026-10-27 Integration API re-audit above (§2.3) found the live surface has advanced to Network 11.0.97 with the API itself endpoint-stable since 10.6.106/11.0.83 (no added/removed operations) — nothing in this compatibility assessment is invalidated by that point-release drift, but the four live-controller-verification items below remain exactly as unverified as before; a version bump alone does not close them.

The audited commit is an ancestor of the current `main`, and `git diff b4f4f1d..HEAD -- src/` is empty: no server code has changed since the audit, so every per-call verdict below still describes the code as it stands. The audit's own repository snapshot is partially stale in ways that do not affect its verdicts — see "Audit caveats" at the end of this section.

**Verdict: compatible, with two platform-level breaks and four items that must be verified on a live Network 11 controller.**

| Status | Count | Meaning |
|---|---:|---|
| Works | 55 | No change found in the released documentation. |
| Changed | 4 | Still usable; behaviour or data changed as noted. |
| Breaks | 2 | Documented removal affecting this call or target. |
| Needs live controller test | 4 | Cannot be confirmed from released documentation — explicitly not a confirmed break. |
| Call groups inventoried | 65 | Across the legacy site API, Integration API v1, the local v2 API and the Cloud APIs. |

**The breaks are deployment-target removals, not endpoint breaks.** No documented endpoint removal or rename affects the server's REST surface, and authentication is untouched: the server authenticates with a static `X-API-KEY` header (`src/config/config.py`, `Settings.get_headers`) and never performs a username/password session login, so UniFi OS 6.0.7's configurable "Remember Me" duration does not apply.

| Break | Affected in this repo | Nature |
|---|---|---|
| USG gateway support removed (10.6 is the last USG release) | Every device, client and stat call for a USG-gated site | The site has no Network 11 target at all. **Landed 2026-10-27**: surfaced as `platform_compat.network_11_capable: false` on `fleet_health` for any controller with a USG in its device inventory (Fix 6 / N6 — `src/fleet/fleet_tools.py`). |
| Standalone Network Application Server removed | `local` mode against a classic server | Replacement is UniFi OS Server, which keeps the `/proxy/network/...` paths the server already uses. A deployment action, not a code change. **Not auto-detectable**: the Integration API's `/v1/info` has no host-type field, so this one break cannot be flagged automatically — operators label the controller instead (`docs/NETWORK_11_COMPATIBILITY.md`). |

**The four "needs live controller test" items.** That status is not a confirmed break — it means the point cannot be settled from released material. These are the real risks, and none of them is an endpoint break:

| # | Item | Surface in this repo |
|---|---|---|
| N1 | Legacy firewall rules (`rest/firewallrule`) after the forced Zone-Based Firewall migration — every site is auto-migrated and legacy rules become zone policies | `src/tools/firewall.py`. **Doc half landed 2026-10-27**: tool docstrings and README now steer callers to `firewall_policies.py` on a migrated site; whether the legacy write itself still takes effect remains unverified. |
| 2 | Legacy firewall groups (`rest/firewallgroup`), same migration exposure | `src/tools/firewall_groups.py`, against the v2 policy tools in `src/tools/firewall_policies.py` |
| 3 | Site-UID stability across the upgrade (a single unverified community report, 2026-10-13 — not in any Ubiquiti material) | `src/api/client.py` (`resolve_site_id`, `_site_id_cache`, `_site_uuid_to_name` / `_site_name_to_uuid`), `src/api/pool.py` (`AuthState`), fleet site records in `src/fleet/db/models.py` and `src/worker/jobs.py` |
| 4 | v2 `traffic-flows` continuity — Live Flows is built on the new telemetry engine and the endpoint's continuity is undocumented | `src/tools/traffic_flows.py` (50-flow cap, `POST /proxy/network/v2/api/site/{site}/traffic-flows`) |

**The four "Changed" items.** The endpoints are unchanged; the behaviour or the data is not. The statistics engine change (PostgreSQL migration, history cleared and accruing fresh) still needs a live capture to confirm the payload shapes, so it is verified in the same pass as the four items above.

| Item | Change | Surface in this repo |
|---|---|---|
| `stat/sitedpi`, `stat/stadpi` | DPI history is cleared on upgrade; the endpoint is unchanged, the payload shape is to be verified live | `src/tools/dpi.py` |
| `stat/report/*` | Historical series return empty post-upgrade until new data accrues | `src/tools/diagnostics.py` (`get_historical_stats`) |
| `traffic-matching-lists` | External (URL-sourced) lists added upstream; the URL-source property is not modelled in the server | `src/tools/traffic_matching_lists.py`, `src/models/traffic_matching_list.py` |
| Statistics semantics overall | Same endpoints, new engine: empty history after an upgrade is expected, not a failure signal | The stats tools' output and docs |

**Everything else is documented as unchanged.** Devices, clients, networks, WLANs, port forwards, port profiles, RADIUS, hotspot packages, tags, dynamic DNS, events, alarms and backups keep their paths and payloads. Where a Network 11 novelty reaches an existing tool, it reaches it as new content through an old pipe: the new client-connection alarm flows through `stat/alarm` (`src/tools/events.py`), subnet-overlap entries flow through the system log, and new WAN-type and VPN-cipher values arrive as pass-through payload values in `rest/networkconf` (`src/tools/network_config.py`) and the VPN resources. The Integration API v1 surface holds across the board.

**New capability the server does not model.** External (URL-sourced) Network Lists, WiFi WAN configuration, Live Flows parity (no streaming, no terminate), Matter and Thread visibility, packet capture on AP radios, UPS self-test and 2U Pro power cycle, SD-WAN policies (Site Manager 5.10.2+), Time Machine topology history, and the console-level backup system UniFi OS 6 adds alongside the network-app backups. Each is scoped in §3.3 and in Phase 8.

**Audit caveats.** The audit is documentation-based by design: "Works" means no change was found in the released documentation, not that a live controller was exercised. Its inventory figures describe a smaller surface than this repository actually has — it reports "v0.2.4, 74 MCP tools, 1,325 tests" and "10 open pull requests, no open issues", while the audited commit `b4f4f1d` carries version `0.6.1`, the project publishes 343 tools in local mode from 60 modules (349 tool declarations across 61 modules in `src/tools/`), the suite holds 3,369 test functions, and the repository now has 11 open pull requests and 2 open issues. Read the audit as a Network-surface audit, not a whole-server inventory; the 65 call groups it covers are a subset of the 349 tool declarations. It also flags that merging the Python 3.14 base-image bump (PR #235) before the live-controller test work is worth sequencing, so the tests run on the current runtime — that PR is still open.

---

## 3. Gap taxonomy

### 3.1 Critical functional gaps

| ID | Gap | Priority | Outcome |
|---|---|---:|---|
| G1 | Protect API | Highest | v6 surface native (cameras, NVR, viewers, events); **v7.3.68 expansion complete** (39 ops, §4.5a) |
| G2 | Access API | Highest | Standalone console support — actionable; client foundation and reads first |
| G3 | Multi-controller orchestration | Highest | Single-server fleet operations across controllers |
| G4 | Protect v7 expansion | High | Arm profiles/alarm control, sirens, speakers, fobs, relays, bridges, link stations, alarm hubs, users, POS ingestion |
| G5 | Mobility API | Medium | Workspace/device/client config for UniFi Mobility |
| G6 | InnerSpace API | Medium | Indoor-location/analytics data via Cloud Connector proxy |
| G7 | Carrier Fabric API | Medium | Subscriber, service-plan, and service-state management for carrier deployments |

### 3.2 Platform gaps

| ID | Gap | Priority | Outcome |
|---|---|---:|---|
| P1 | Dry-run / change-safe mode | High | Preview write actions before execution |
| P2 | Tool-level RBAC | High | Built-in roles over registry-derived risk tiers, server-issued API tokens (`docs/FLEET_SCALING_PLAN.md` §3.6) |
| P3 | Append-only audit log | High | Every write, denial and admin event, hash-chained, in Postgres or JSONL, exported to SIEM (`docs/FLEET_SCALING_PLAN.md` §3.7) |
| P4 | Prometheus metrics | High | Observe server and tool health |
| P5 | A2A agent card | Medium | Enable machine-readable discovery |
| P6 | Webhook event bus | Medium | Convert webhooks into normalized events |
| P7 | Tool exposure profiles | Medium | Reduce context-window bloat |
| P8 | AI skills / runbooks | Medium | Give agents reusable operational knowledge |
| P9 | Developer workflow standardization | Medium | Make local dev, build, and release consistent |
| P10 | Spec-drift guardrail | High | Pin spec snapshots per release, keep scraper pins current, re-audit quarterly against `developer.ui.com` |

### 3.3 Network 11 and UniFi OS 6 gaps (from the 2026-10-22 audit)

Derived from §2.4. These are the items the audit could not close from released documentation, plus the capability the server does not model yet. Priority follows the audit's own ordering: P0 affects every upgraded fleet, P1 affects data correctness, P2 affects operability, P3 is feature work.

N1–N4 correspond to the audit's own Fixes 1–4. Note that the two cuts differ slightly: the audit counts its "needs live controller test" rows as the two legacy firewall endpoints separately, plus site resolution and traffic-flows, while it files the statistics engine under "Changed" because the endpoints are unchanged. Both cuts are carried here — N1 covers both firewall endpoints, and N3 is a "Changed" item that still needs a live capture to confirm its payload shapes.

| ID | Gap | Priority | Outcome | Audit status |
|---|---|---:|---|---|
| N1 | Legacy firewall behaviour after the forced Zone-Based Firewall migration | P0 | Verify `rest/firewallrule` / `rest/firewallgroup` read and write on a migrated site; steer users to the v2 policy tools in tool descriptions and the README if the legacy path errors, no-ops or lands somewhere unexpected | Needs live test (tool-description steering landed 2026-10-27) |
| N2 | Site-UID stability across the upgrade | P0 | Compare `GET /integration/v1/sites` UUIDs before and after the upgrade against `UniFiClient.resolve_site_id`, the `_site_id_cache`, `_site_uuid_to_name` / `_site_name_to_uuid` maps and the fleet registry's site records; add cache invalidation and re-resolution on version change if UIDs do move | Needs live test (unverified community report) |
| N3 | Statistics tools against the new statistics engine | P1 | Confirm the payload shapes of `stat/report/*`, `stat/sitedpi` and `stat/stadpi` on 11.0.83 and fix parsers if fields drifted; surface the "history was reset by the upgrade" caveat in the stats tool output and the docs so empty history is not misread as an outage | Changed |
| N4 | v2 `traffic-flows` continuity | P1 | Confirm the endpoint still returns flow records on 11.0.83 and re-check the documented 50-flow drop behaviour against a 10.6 capture | Needs live test |
| N5 | External (URL-sourced) Network Lists | P2 | Model the URL-source property on the Integration API `traffic-matching-lists` payloads (`src/tools/traffic_matching_lists.py`, `src/models/traffic_matching_list.py`) once the field name is confirmed on a live controller or in the in-app Integrations documentation | Changed |
| N6 | Non-upgradable fleet members are invisible until a call fails | P2 | Mark USG-gated sites and hosts still on the classic Network Application Server as "cannot run Network 11 — stays on 10.6 / migrate to UniFi OS Server" in fleet health output and the README compatibility notes, instead of surfacing per-call errors | USG half landed 2026-10-27 (`fleet_health` `platform_compat` field); classic-server half not auto-detectable (no API signal) — documented as an operator-labelling workaround instead |
| N7 | Live Flows parity | P3 | Discovery on a live 11.0.83 controller: confirm `traffic-flows` continuity, look for a streaming or terminate endpoint (a browser dev-tools capture of the Live Flows UI is the practical route), then add `get_live_flows` and, only if an endpoint exists, `terminate_flow`. Keep the existing block-source / destination-IP rule creation as the fallback enforcement action | Partial (no public API) |
| N8 | WiFi WAN (WiFi Uplink / WISP) configuration | P3 | Discovery on Wi-Fi 7 hardware (UDR7, UDR-5G-Max, Express 7, UCG-Industrial): extend the WAN tools with the uplink fields and read the uplink link state. Upstream Wi-Fi credentials are secrets and must follow the existing secret-handling patterns — never logged or echoed | Partial (reads only) |
| N9 | Matter and Thread visibility | P3 | Run the Small discovery spike first (the version-local Integrations API documentation under Settings, plus a capture of the Topology / Matter UI's network calls). If a surface exists, add a Matter resource family and merge Thread nodes into `src/tools/topology.py`; if not, record it as a documented Gap and re-check each release. Matter pairing codes are credentials | Gap (no documented API) |
| N10 | Console-level backups (UniFi OS 6) | P3 | The OS adds a separate console-level backup system — schedules, multiple destinations — alongside the network-app backups `src/tools/backups.py` already covers. Model it only if the surface is discoverable | Partial (not exposed) |
| N11 | SD-WAN policies (Site Manager 5.10.2+) | P3 | The Site Manager client covers hosts, sites and devices; `src/tools/site_manager.py` exposes SD-WAN *configs* but not Network 11 SD-WAN *policies*. Scope only after the policy surface is identified | Gap |

Items the audit explicitly leaves alone, recorded here so they are not re-litigated: the new client-connection alarm flows through `stat/alarm` with no new code (though a dedicated filter would be a convenience); bulk client editing remains per-client; Channel Plan's country selector does not change the `countries` reference data the server already reads; IPIP WAN and the OpenVPN AES-192/128-CBC options pass through as payload values; packet capture on AP radios, UPS self-test and UPS 2U Pro power cycle have no modelled surface; and Time Machine topology history has no documented data source.

---

## 4. Phased implementation plan

### Phase 3: Protect API integration (complete)

**Goal:** deliver native Protect coverage on top of the existing Network and Site Manager foundation.

> **Superseded in part:** this phase covers the v6-era Protect surface. Protect v7.3.68 (2026) added a 39-operation device/alarm expansion that is *not* part of this phase — it is queued as Phase 5a (§4.5a).

#### Deliverables

- `src/api/protect_client.py`
- Protect models under `src/models/protect_*.py`
- Tool modules for cameras, devices, NVR, views, and events
- Protect MCP resources for cameras and events
- Integration tests with mocked Protect responses and client/tool/resource coverage (completed 2026-08-12)
- API and UniFi endpoint docs updated for Protect (completed 2026-08-12)

#### Scope

- cameras: list, get, update, snapshot, stream, talkback, PTZ
- lights, sensors, chimes
- NVR details and device asset files
- live views and viewer settings
- Protect events and alarm webhooks
- device update messages

#### Exit criteria

- Protect tool coverage matches the documented endpoint set
- Tests cover new models and response shapes
- Documentation clearly separates implemented vs planned surfaces

---

### Phase 4: Testing, polish, minor gaps, and developer experience (active)

**Goal:** harden the server, close remaining small gaps, and ship AI-friendly operational assets.

#### Deliverables

- Full test coverage for new Phase 1–3 modules — done (2026-10-10: every module at 80%+)
- Dynamic DNS full CRUD — done
- Tagged MAC management — done
- Device migration tools — done
- `NETWORK_PLAYBOOK.md` runbook library — done
- `skills/` domain knowledge packs — done
- `Makefile`, `docker-compose.yml`, and `HARBOR_SETUP.md` — done
- Documentation synchronization across README, API, UNIFI_API, and changelog — done (2026-09-27: README tool totals, UNIFI_API.md v10.6.106 + v7.3.68 + Phase 6 mappings, CHANGELOG [0.5.0] fold; API.md spot-checks clean)
- API-spec alignment wave (§2.3) — done:
  - `docs/UNIFI_API.md` version bump 10.3.55 → 10.6.106 + version-history entry + removal of embedded v10.1.68 artifacts — done
  - `docs/UNIFI_API.md` Protect section updated to v7.3.68 with the 39 new operations documented as planned (not yet implemented) — done
  - Replace legacy puppeteer scrapers with direct-download spec artifacts (`openapi.json` / `llms.txt`) — done (`scripts/fetch-specs.sh`; scrapers deprecated in `scripts/README.md`)
  - Field-level verification of existing tool payloads against v10.6.106 schemas (73 ops, endpoint-stable but schemas may drift within versions) — done (`.analysis-reports/api-spec-audit-2026-09-26.md`: 3 latent write-path defects F1-F3 — adopt endpoint non-existent, port-action path drift, client-action legacy shape; hardware verification required before fixes ship)

#### Exit criteria

- Coverage target reached and stable
- Developer workflow is standardized
- Docs reflect the implemented feature set

---

### Phase 5: Enterprise scale and operational excellence (partially started)

**Goal:** turn the server into a multi-site, multi-team operating platform with strong safety and observability controls.

#### Deliverables

- Multi-controller / multi-site orchestration — done (fleet Phases 0–5, `docs/FLEET_SCALING_PLAN.md`; cloud-account discovery deferred)
- Dry-run / change-safe mode — partial
- Tool-level RBAC via roles and API tokens — done for static tokens (`<role>:<token>` on `MCP_AUTH_TOKEN`: `viewer`/`operator`/`admin`/`fleet-admin`, enforced on every tool call and the A2A path) and for fleet-issued tokens (`docs/FLEET_SCALING_PLAN.md` §3.6, Phases 1 and 2b); open: no self-service token management UI beyond the fleet CLI
- Append-only audit log — done (payload encryption, hash chain, Postgres store, SIEM export and anchors, retention for Postgres and JSONL); design in `docs/FLEET_SCALING_PLAN.md` §3.7, Phases 1, 2b and 5
- Prometheus metrics endpoint — done (`GET /metrics`, opt-in via `UNIFI_METRICS_ENABLED`, bearer-gated on network transports; see `src/utils/metrics.py`, `src/main.py:register_metrics_route`)
- A2A agent card and manifest — done
- Webhook event bus with Redis pub/sub — done (Phase 5.5: `unifi:webhooks:v1:events`, origin deduplication, background publish off the HTTP acknowledgement path)
- **Mixed cloud + local-gateway tool exposure — done (Phase 5.6: `UNIFI_MIXED_MODE` registers the cloud and local modules together)**
- Tool exposure profiles for network, protect, access, talk, drive, and read-only sessions — partial (read-only and protect done)
- Access API implementation — open

#### Exit criteria

- Multi-controller routing is isolated and testable
- Write operations are previewable, auditable, and scoped
- Metrics and logs are first-class operational outputs
- Named tool profiles keep per-session context bounded
- Access domain coverage is documented and implemented

---

### Phase 5.6: Mixed cloud + local-gateway deployments (new)

**Goal:** let one server serve the cloud API and one or more local gateways at the same time, and document how that is configured. Today the capability is half-present and undocumented, so an operator cannot tell from the docs whether it works.

#### What already exists

- **Many controllers of mixed kinds, routed per call.** With `DATABASE_URL`, `PostgresRegistry` holds any number of `ControllerProfile` rows, each with its own `api_type` (`local`, `cloud-ea`, `cloud-v1`), `local_host`, `local_port`, `local_verify_ssl`, `default_site` and labels. `register_controller` adds them, every controller-bound tool takes `controller=<name>`, and `select_controller` sets a session default (`src/fleet/registry.py`, `src/fleet/router.py`, fleet Phase 1–2a).
- **Per-controller API keys in the database.** Each key is stored in the `credentials` table as a Fernet ciphertext with a `key_fingerprint`, encrypted with `UNIFI_FLEET_CREDENTIAL_KEY`; `register_cloud_account` shares one cloud key across cloud controllers, and `rotate_fleet_credentials` re-encrypts every stored key under a new one (`src/fleet/credentials.py`, `src/fleet/db/models.py`). **No work needed here** — fleet mode already keeps keys in Postgres, not in the environment.

#### The gap

Tool **modules** are selected once, at import, from the single base `UNIFI_API_TYPE` (`src/main.py`):

- base `cloud-ea`/`cloud-v1` registers only `_CLOUD_TOOL_MODULES` (7 modules);
- base `local` registers `_CLOUD_TOOL_MODULES` + `_LOCAL_TOOL_MODULES` (60 modules).

So a fleet whose base is a cloud type can *route* to a registered local gateway, but roughly 53 local-only modules (firewall zones and policies, MAC tags, switching, QoS, RADIUS, Protect, topology, …) were never registered on the server, and are therefore unreachable on that gateway. The only workaround is to set the base `UNIFI_API_TYPE=local`, which also forces a base `UNIFI_LOCAL_HOST`, misrepresents a cloud-first deployment as local-only, and is documented nowhere.

#### Deliverables

- `UNIFI_MIXED_MODE` (bool, default `false`): register the union of the cloud and local tool modules regardless of the base `UNIFI_API_TYPE`, for a deployment that has both kinds of controller. Profile filtering (`UNIFI_PROFILE`) still applies to the union.
- Mixed mode does not require a base `UNIFI_LOCAL_HOST`: the local gateways come from the registry, and the base settings stay cloud-shaped.
- Mixed mode widens the **tool** surface only. MCP resources take no `controller` argument and are built from the process-wide settings, so they remain gated on the base `UNIFI_API_TYPE`; exposing them on a cloud base would advertise a surface that cannot reach a gateway (`get_traffic_flows` raises `NotImplementedError` outright).
- A startup log line naming the mode and the module count, so the exposed surface is visible in the log rather than inferred.
- An `API.md` section — "Connecting to the cloud API and local gateways together" — setting out the three supported topologies (single controller from the environment; several controllers from Postgres; mixed cloud + local with `UNIFI_MIXED_MODE`), where each controller's API key lives in each, and the two standing limitations (MCP resources always read the default controller; a tool module absent from the registered set cannot be reached on any controller).
- Settings-table and `.env.example` entries (both are enforced by `tests/unit/config/test_config.py`).
- Tests: the union is registered in mixed mode with a cloud base; a cloud base without mixed mode still registers only the cloud modules; mixed mode needs no base `local_host`; profile filtering still narrows the union.

#### Exit criteria

- One server reaches cloud-only tools on a cloud controller and local-only tools on a registered local gateway, in the same process, without setting the base type to `local`.
- The three topologies, and the API-key storage in each, are documented in `API.md`.
- No change in behaviour when `UNIFI_MIXED_MODE` is unset.

---

### Phase 5a: Protect v7 expansion (new — queued after Phase 4 docs alignment)

**Goal:** bring the Protect module from the v6-era surface to full v7.3.68 coverage, per the spec audit in §2.3.

#### Deliverables

- `src/models/protect_v7.py` models for the new v7 device categories — done
- Tool modules for:
  - Arm profiles (list, create, update, delete, set-current) and alarm enable/disable — **write tools must respect `UNIFI_READ_ONLY` and `confirm=True` conventions** — done (`src/tools/protect_alarm.py`)
  - Sirens (CRUD + play/stop/test-sound), speakers (CRUD + test-sound) — done (`protect_sirens.py`, `protect_speakers.py`)
  - Fobs, relays (incl. output activation), bridges, link stations, alarm hubs (incl. output trigger) — done (`protect_fobs.py`, `protect_relays.py`, `protect_bridges.py`, `protect_link_stations.py`, `protect_alarm_hubs.py`)
  - Protect users and UniFi Identity (ULP) users (read) — done (`protect_users.py`)
  - POS transaction ingestion (write; confirm-gated) — done (`protect_pos.py`)
- `docs/UNIFI_API.md` Protect section: 39 new operations documented with request/response shapes from `protect-api-spec-v7.3.68.json` — done (marked implemented with hardware-verification caveat)
- Mocked integration tests mirroring the Phase 3 pattern (no live hardware dependency) — done (+108 unit tests across 10 test modules; suite 2386 passed)
- Optional: alarm state exposed as MCP resources — deferred
- Live-hardware verification of write paths — **open** (mocked tests assert the code's assumptions; same class of risk as audit findings F1–F3)

#### Scope

- 39 new operations (of 74 total in v7.3.68); the other 35 are already covered by the Phase 3 surface — re-verify against the v7 spec for schema drift
- No new transport work: reuse the existing Protect integration API client (`/proxy/protect/integration/v1/...`)

#### Exit criteria

- All 74 v7.3.68 spec operations are either implemented or explicitly documented as out-of-scope
- New write tools are covered by dry-run interception and audit logging
- Mocked tests cover every new tool and model
- Docs mark the new surface as verified-against-spec v7.3.68

---

### Phase 6: New API domains — Mobility, InnerSpace, Carrier Fabric (new)

**Goal:** extend the platform beyond Network/Protect with the three newly published UniFi APIs, each of which is small enough to land as a focused increment (25 operations total).

#### 6.1 Mobility v1.0.0 (8 operations) — **done (2026-09-27)**

- Cloud API against `api.ui.com` (same auth model as the existing Site Manager cloud client)
- Ops: device configuration (3), workspaces (2), devices (2), clients (1)
- Deliverables: ~~`src/api/mobility_client.py`~~ tools reuse `SiteManagerClient` (zero new transport — deviation from plan, recorded here), `src/models/mobility.py`, `src/tools/mobility.py` (8 tools), docs section, 20 mocked tests — done

#### 6.2 InnerSpace v1.3.23 (6 operations) — tools added 2026-09-27; parameter work pending

- Served via the **Cloud Connector proxy** pattern already used for Network/Protect proxying (`/v1/connector/consoles/{consoleId}/proxy/innerspace/integration`)
- Indoor-location/analytics data (per spec tags); read-oriented surface
- Deliverables: `src/models/innerspace.py`, `src/tools/innerspace.py` (6 read-only tools), docs section, 16 mocked tests — done

#### 6.3 Carrier Fabric v1.0.0 (11 operations) — **done (2026-09-27)**

- Cloud API against `api.ui.com`; carrier/ISP domain: subscribers (7), service state (2), service plans (2)
- Highest blast radius of the three (subscriber lifecycle management) — all writes confirm-gated and audited
- Deliverables: ~~`src/api/carrier_fabric_client.py`~~ tools reuse `SiteManagerClient` (same deviation as 6.1), `src/models/carrier.py`, `src/tools/carrier.py` (11 tools), docs section, 30 mocked tests — done

#### Shared exit criteria

- Each domain ships behind its own tool exposure profile (extends P7)
- All writes respect `UNIFI_READ_ONLY`, `confirm=True`, dry-run, and audit
- Docs separate implemented vs planned per domain; spec snapshots pinned in `scripts/`
- Standalone Access follows the [2026-12-24 delivery order](#2026-12-24-product-coverage); do not route it through the cloud client.

---

### Phase 7: Deployment automation (done)

**Goal:** install the server and its fleet stack (Redis, Postgres) repeatably, from a single host to a cluster, without hand-editing compose files. Today the only paths are `docker-compose.yml` (server only), `docker-compose.fleet.yml` (server, Redis, Postgres on one host) and `docker-compose.fleet-scale.yml` (replicas and workers on one host).

#### 7.1 Ansible playbook (Docker hosts)

**Status: done** (`deploy/ansible/`, `deploy/ansible/README.md`). Redis and Postgres run as single containers; for high availability the inventory points at managed endpoints (`unifi_mcp_redis_url`, `unifi_mcp_database_url`) instead of running Sentinel or Patroni itself. The replicas serve plain HTTP on loopback or the private network, with TLS at nginx. A new unauthenticated `GET /healthz` backs the container health check and the load balancer. CI runs `--syntax-check`, `ansible-lint`, and a molecule converge-and-idempotence test against the single-host layout (`deploy/ansible/molecule/default/`): installs Docker, builds the image from the checkout under test, brings up Postgres, Redis, the server, its worker and nginx, waits for every replica to report healthy, converges a second time expecting zero changes, then verifies health, container state and the nginx listener. Testing that converge surfaced and fixed a real race in the `postgres` role: the official Postgres image's first-run temporary server can answer one `pg_isready` moments before it restarts into its real server, so the "Apply the owner password" step now retries instead of trusting a single check.

- A role-based playbook (`deploy/ansible/`) that installs Docker, then the server, Redis and Postgres as containers, driven by an inventory:
  - **Single server:** everything on one host, equivalent to `docker-compose.fleet.yml`.
  - **Multi-server / clustered:** `mcp` hosts running several replicas and workers behind a load balancer with sticky sessions (the Phase 4 session-affinity finding in `docs/FLEET_SCALING_PLAN.md`), a `redis` group (Sentinel or a managed endpoint) and a `postgres` group (primary plus replica, or a managed endpoint).
- Each component optional, so an operator can point at an existing Redis or Postgres.
- Secrets (`UNIFI_API_KEY`, `MCP_AUTH_TOKEN`, `UNIFI_AUDIT_CHAIN_KEY`, `UNIFI_AUDIT_LOG_KEY`, `UNIFI_FLEET_CREDENTIAL_KEY`, database passwords) from Ansible Vault or an external lookup, never written into the repository or templates in clear.
- Runs `python -m src.fleet.cli migrate` once (as `MIGRATION_DATABASE_URL`) and creates the least-privilege runtime role from SECURITY.md.
- Safe defaults carried over: TLS on network transports, bearer auth on, `UNIFI_AUDIT_FAIL_CLOSED=true`, audit log and SIEM buffer on a persistent volume with 0700 permissions.
- Idempotent (a second run changes nothing, proved by `deploy/ansible/molecule/default/` in CI), with `--check` support.

#### 7.2 Kubernetes option (Helm chart)

**Status: done** (`deploy/helm/unifi-mcp/`). Redis and Postgres are external endpoints only, given as URLs in the chart's Secret: bundling third-party database charts would tie releases to theirs, and production clusters run operators or managed services. Without fleet mode the audit file sits on an emptyDir, or on a PersistentVolumeClaim with one replica. Metrics are scraped through a ServiceMonitor that sends the bearer token, rather than annotations, because `/metrics` needs it. The release workflow now also publishes `<version>-fleet` images. CI lints and renders the chart, validates it with kubeconform, and runs a kind smoke test in fleet mode.

- A Helm chart (`deploy/helm/unifi-mcp/`) with the server as a Deployment (replica count, HPA optional), workers as a second Deployment, `/healthz` readiness and liveness probes, and `/metrics` scrape annotations.
- Redis and Postgres either as chart dependencies (off by default for production) or external endpoints via values.
- Secrets from an existing Kubernetes Secret or External Secrets; the chart never templates secret values from `values.yaml` defaults.
- A pre-install/upgrade Job for migrations; a PersistentVolumeClaim (or SIEM export as the durable copy) for the audit log.
- `helm lint` and `helm template` checks in CI, with a kind-based smoke test.

#### 7.3 Pre-canned agent setup prompts

**Status: done** (`docs/deploy-prompts/`), using `/healthz` and an `initialize` call with the bearer token for verification.

Prompts an operator can hand to an AI coding agent (Claude Code or similar) to stand up the infrastructure, kept in `docs/deploy-prompts/`. Each lists what it will ask for, the safety rules it must follow (no secrets in files under version control, confirm before touching existing hosts, verify with `/health` and a read-only tool call) and how to check the result:

1. **MCP server only:** the server with a single UniFi controller, Docker or a Python install, stdio or streamable HTTP with bearer auth.
2. **MCP server with one Redis and one Postgres:** the single-server fleet stack (`docker-compose.fleet.yml` or the Ansible single-server inventory), including migrations and the first API token.
3. **Full clustered environment:** several replicas and workers, Redis and Postgres for high availability, load balancer, SIEM export, via the multi-server Ansible inventory or the Helm chart.

#### Exit criteria

- Each of the three prompts, followed by an agent in a clean environment, produces a working deployment that passes its own verification steps
- The playbook and chart deploy the same settings as the compose files (a test compares the environment variables each one sets)
- No secret value is ever committed, templated from a default or printed in a log
- The fleet verification (`make verify-fleet-scale`) passes against a clustered deployment

---

### Phase 8: UniFi Network 11 and UniFi OS 6 compatibility (new — planned)

**Goal:** turn the 2026-10-22 compatibility audit (§2.4) into a supportable position: settle the four items the audit could not resolve from documentation on a live Network 11 controller, model the capability that is safe to model from documentation alone, and make the two platform-level breaks visible before an operator hits them mid-migration.

This phase is deliberately split. The **verification** work (N1–N4) needs hardware and cannot be closed in this repository. The **code and documentation** work (N3's caveat, N5, N6, and the discovery steps for N7–N9) can land before that hardware exists, and should — a caveat that says "an empty statistics history right after the upgrade is the expected consequence of the engine change, not an outage" is worth shipping even if the payload shapes are still unconfirmed.

> **Naming note:** the audit refers to `UniFiClient._site_names_by_uuid` / `_site_uuids_by_name`. The attributes in this repository are `_site_uuid_to_name` and `_site_name_to_uuid` (`src/api/client.py:79-81`), alongside `_site_id_cache` (line 77). Use the repository's names.

#### Deliverables

- `docs/NETWORK_11_COMPATIBILITY.md` — a compatibility matrix for the published docs: Network 11.0.83 / UniFi OS 6 per surface, the two platform breaks, the four live-test items with their current status, and the "compatible per released documentation, with four items pending live verification" claim wording. Not a claim of full support until the checklist in §4 Phase 8, "Live-controller test checklist" has been run — **done 2026-10-27**
- N6 — fleet health output and README compatibility notes marking USG-gated sites and classic-Network-Application-Server hosts as unable to run Network 11, in place of per-call errors — **USG half done 2026-10-27** (`fleet_health`'s `platform_compat` field, `src/fleet/fleet_tools.py`); the classic-server half is not auto-detectable — no API signal distinguishes it, so operators label those controllers instead (documented in the new compatibility doc)
- N3 — the statistics-reset caveat in the stats tool output (`src/tools/dpi.py`, `src/tools/diagnostics.py`) and in the docs — **docs half done 2026-10-27** (`docs/NETWORK_11_COMPATIBILITY.md`); **tool-output half done 2026-10-29**: `statistics_note` rides every empty response from `get_historical_stats`, `get_speed_test_history`, `get_dpi_statistics`, `list_top_applications` and `get_client_dpi` (shared text `src/utils/helpers.py:STATISTICS_RESET_NOTE`; the three bare-list returns became `{"samples"|"results"|"applications": [...]}` dicts — breaking for list consumers, see CHANGELOG)
- N5 — the URL-source property on the External Network List payloads (`src/models/traffic_matching_list.py`, `src/tools/traffic_matching_lists.py`), after the field name is confirmed
- N1 — a redirect in the legacy firewall tool descriptions and the README toward the v2 policy tools (`src/tools/firewall_policies.py`), plus a deprecation note if the legacy path is confirmed broken on a migrated site — **doc half done 2026-10-27** (`src/tools/firewall.py` docstrings, `README.md` compatibility note); **first live evidence 2026-10-29** on an already-ZBF-migrated 10.6.109 site: legacy rule writes are 400-rejected across all probed `rule_index` bands (loud failure, never a silent no-op) while `rest/firewallgroup` mutations work — the deprecation note itself stays gated on the Network 11 confirmation
- N2 — cache invalidation and site re-resolution on a detected version change (`src/api/client.py`, `src/api/pool.py`), if and only if the live test confirms UIDs move
- A live-controller test report, filed under `.analysis-reports/`, recording the observed responses for each of the five checklist steps — **baseline half done 2026-10-29** (`live-controller-10.6-baseline-2026-10-29/report.md`: steps 1–4 10.6 baselines + early N1 answer + step 5 blocked on console-UI credentials; the Network 11 "after" halves remain)

#### Scope

**In scope**

- The four surfaces the audit inventoried: legacy site API, Integration API v1, local v2 API, Cloud APIs
- The two platform-level deployment breaks and how the server surfaces them
- The four needs-live-test items and the four changed-data items (§2.4), as verification tasks plus the code and docs that make their failure modes legible
- The Network 11 feature set listed in §3.3, at the level of discovery and modelling that the available evidence supports

**Out of scope**

- UniFi Protect. It is a separate application, unaffected by the changes audited here
- Anything requiring a Ubiquiti-published API that does not exist. Where no surface is documented, the outcome is a documented Gap, not a speculative client
- The deployment migration itself. Moving a classic server to UniFi OS Server is an operator action; the server's job is to say the current target cannot be upgraded, and the replacement keeps the `/proxy/network/...` paths already in use
- The `rest/networkconf` and VPN pass-through values (IPIP WAN type, OpenVPN AES-192/128-CBC). They arrive as payload values and need no model change

#### The seven fixes, in the audit's order

**Fix 1 (P0) — legacy firewall after the forced ZBF migration.** Exercise `create_firewall_rule` / `update_firewall_rule` / `delete_firewall_rule` (`src/tools/firewall.py`, `rest/firewallrule`) and the `rest/firewallgroup` rule mutation (`src/tools/firewall_groups.py`) on a migrated site. These writes are safety-sensitive: if they error, no-op, or land somewhere unexpected, steer users to the v2 policy tools (`src/tools/firewall_policies.py`) in the tool descriptions and the README, and consider deprecating the legacy tools. Note that `list_firewall_rules` already falls back to the v2 `firewall-policies` endpoint when the legacy list comes back empty in local mode — that fallback exists for the older ZBF-era controllers and says nothing about write behaviour on a migrated one.

**Fix 2 (P0) — site-ID stability across the upgrade.** Record `GET /integration/v1/sites` UUIDs and site names before the upgrade and again after, and diff them against the server's caches (`_site_id_cache`, `_site_uuid_to_name`, `_site_name_to_uuid` in `src/api/client.py`) and the fleet registry's site records (`sites.site_uuid` in `src/fleet/db/models.py`, synced by `src/worker/jobs.py`). If UIDs do change, add cache invalidation and re-resolution on a detected version change so tools never target a stale UUID. Treat the claim as unverified until the diff is observed: it rests on a single community report.

**Fix 3 (P1) — stats tools against the new statistics engine.** Confirm the payload shapes of `stat/report/*`, `stat/sitedpi` and `stat/stadpi` on 11.0.83 and fix the parsers if fields drifted. Independently of the outcome, surface the "history was reset by the Network 11 upgrade" caveat in the stats tool output and the docs. The endpoints themselves are unchanged, so an empty history immediately after an upgrade is the expected consequence of the engine change — not evidence of an outage or a broken tool.

**Fix 4 (P1) — v2 traffic-flows continuity.** Poll `POST /proxy/network/v2/api/site/{site}/traffic-flows` for five minutes on a busy gateway and compare the record shape and drop behaviour against a 10.6 capture. The module already documents the 50-flow cap and the non-functional server-side filters (`src/tools/traffic_flows.py`); re-check whether either changed.

**Fix 5 (P2) — External Network Lists.** Network 11 lets Network Lists pull entries from an external URL. Add the URL-source property to the Integration API `traffic-matching-lists` payloads after confirming the field name on a live controller or in the version-local Integrations documentation. Do not guess the field name: an unconfirmed key silently produces a list that is not URL-sourced.

**Fix 6 (P2) — flag the fleets that cannot upgrade.** In fleet health output and the README compatibility notes, mark sites gated by a USG and hosts still running the classic Network Application Server as "cannot run Network 11 — stays on 10.6 / migrate to UniFi OS Server". The fleet worker already records the Network version per controller (`capabilities.network_version`, `src/worker/jobs.py`), and the device inventory carries the model (`src/fleet/db/models.py`), so both signals are available to the health snapshot. This is the fix that converts a silent platform break into a visible one.

**Fix 7 (P3) — feature work.** WiFi WAN configuration, Live Flows parity, and Matter / Thread visibility. Each is scoped in full in §3.3 (N7, N8, N9). All three start with discovery on live hardware, and each is blocked on it. For Matter and Thread, run the Small discovery spike before committing to the Large work.

#### Live-controller test checklist

The checklist the audit specifies for whoever runs Fixes 1–4. Until all five steps are run and recorded, the supportable claim is "compatible per released documentation, with four items pending live verification" — not "fully supports Network 11". That distinction is the point of the audit's status vocabulary, and it should survive into the published docs.

1. Record `GET /integration/v1/info` (`applicationVersion`) and all site UUIDs before the upgrade; repeat after; diff.
2. On a migrated site: read a legacy firewall rule, create a throwaway rule, delete it — record the exact responses from `rest/firewallrule` and `rest/firewallgroup`.
3. Pull `stat/report/hourly/site`, `stat/sitedpi` and `stat/stadpi` post-upgrade; compare the field sets against a 10.6 capture.
4. Poll the v2 `traffic-flows` endpoint for five minutes on a busy gateway; compare the record shape and the drop behaviour against 10.6.
5. While doing step 4, capture the Live Flows UI's network calls — the terminate action especially — for the N7 discovery work.

Step 5 is the only route to the Live Flows terminate endpoint: Ubiquiti documents no public API for it, and the UI's own calls are the practical evidence. A browser dev-tools capture of the Live Flows UI is the instrument.

**Sequencing note:** merge the Python 3.14 base-image bump (PR #235) before the live-controller test work, so the tests run on the current runtime.

#### Exit criteria

- The five-step checklist has been run on a live Network 11 controller and the observed responses are recorded in `.analysis-reports/`
- Each of N1–N4 carries a status of verified, changed or broken, and the published compatibility matrix states it — including a verified-broken outcome
- The two platform breaks are visible in fleet health and the README before an operator encounters them
- The statistics-reset caveat ships in the stats tool output regardless of the payload-shape outcome
- Every Network 11 feature gap is either modelled with a documented surface or recorded as a Gap with a re-check trigger, and none is claimed as working
- The compatibility claim wording matches the verification state

---

## 4.9 Phase 8 addendum: eight-category competitor-gap slices (2026-11-08)

Revision basis `311fce7714bbda5d77b581a381c4e19feacdeb8a`. This extends Phase 8 rather than replacing N1–N11 or Phase 5's Access, profile and security work. `SPEC.md` §8 gives stable CG-1–CG-8 requirements; `docs/COMPETITOR_GAP_RECONCILIATION.md` records the PDF conflict and dated source URLs. The PDF's eight dashboard categories stay eight even though capture, UPS and SD-WAN have separate subtasks. Earlier test/tool totals above are historical receipts, not fresh verification.

Common execution contract: implementation owner = a branch-isolated developer; independent reviewer = a different authorized reviewer profile or human, never the implementer; operations owner = Noesis Praxis for evidence and handoff. Each local slice may edit only its listed paths and tests, with no remote writes. Budget ceiling for this task: local tests/edits only, no paid delegation, provisioning, live-controller calls, hardware discovery or consequential spending. If a budget is needed for later paid work, ask Elvis first. Before any capture, export activation, UPS operation, routing change, migration or external write, propose target, revision, exact action, data scope, impact, rollback and evidence destination for target-bound approval. Review and live verification are independent gates.

| Order / slice (issue) | Inputs and output / bounded write scope | Permissions, dependencies, acceptance evidence and escalation |
|---|---|---|
| 1. CG-8 SD-WAN reads audit/repair ([#292](https://github.com/enuno/unifi-mcp-server/issues/292)) | Official Site Manager v1.0.0 OpenAPI and `src/api/site_manager_client.py`, `src/models/site_manager.py`, `src/tools/site_manager.py`, focused tests, API/endpoint docs and skills. Output: correct complete URL, preserved nullable/unknown fields, distinct errors and registration checks. | Local read-only test fixture is permitted. First red then green, focused/full checks, independent review, *then* approved feature-enabled cloud account for live interoperability. Escalate public tool-contract change and authentication anomalies; do not claim a live pass from mocks. |
| 2. CG-8 policy visibility then authoring discovery (#292) | Inputs: sanctioned detail/status examples and versioned schema; output: a field map for destination routes, performance steering, hubs, WAN priority, loss/latency/jitter. Code only if fields unambiguously map to typed policy read capability; otherwise discovery notes only. | Depends on slice 1 and sanitized evidence. No mutation in this task; no local Traffic Route write reintroduction. Escalate ambiguous policy semantics or new API key scope for separate design/security review. |
| 3. CG-6 AP radio and CG-1 console capture discovery ([#293](https://github.com/enuno/unifi-mcp-server/issues/293)) | Inputs: approved device/controller versions, UI flow and sanitized request metadata; output: `docs/COMPETITOR_GAP_RECONCILIATION.md` capture discovery contract. Tool/test writes only after exact endpoint, lifecycle and risk evidence. | No live capture, HAR/PCAP movement or controller calls now. Require separate privacy/target/artifact approval before capture; stop on unknown async lifecycle or missing limits. |
| 4. CG-1 NetFlow/sFlow/IPFIX discovery (#293) | Inputs: gateway/switch firmware, protocol, collector and exporter requirements; output: separate flow-export evidence. | No activation without approved collector, data scope, rate and rollback. Do not use Insights Flows/port mirror as proof. |
| 5. CG-7 UPS discovery then any verified safe read (#293) | Inputs: UPS model/firmware and response; output: separate inventory, battery/health, test/schedule and unit cycle/off contracts. Code/tests/docs only for a proven surface. | No power mutation in this task. Self-test/schedule needs target-bound approval; cycle/off additionally needs destructive-tier review, recovery and dry-run/audit evidence. |
| 6. CG-2 standalone assessment (#293 adjacent) | Inputs: classic-server X-API-KEY/version/path-family evidence and `docs/NETWORK_11_COMPATIBILITY.md`; output: truthful config/metadata and migration guidance. Early documentation-only work may proceed in parallel with slice 1. Any code scoped to Settings/fleet capability reporting and tests, not auth changes by default. | Unknown host type remains unknown. 401/403 are not absence; TLS/redirect failure is explicit. No automatic path stripping, password fallback, migration or upgrade. Any new auth scheme needs separate design/security approval. Network 11 N1–N4 remain open. |
| 7. CG-3 Matter, CG-4 Thread, CG-5 Time Machine watch (#293) | Inputs: quarterly Network/spec drift snapshots plus version-local docs; output: three separate backlog statuses and re-open triggers, with shared IoT discovery where useful. | No invented resource or local-history parity. Reopen only on published/observed versioned endpoint, schema and permission evidence. Existing spec-drift cadence is owner, not a new watcher. |

No order serializes independent cheap documentation: slice 6 can run with slice 1. Review and test budgets are limited to available local tooling; hardware/credential blockers are explicit. Preserve issue #290 bulk client and alarm work, #291 URL-sourced list discovery, and Phase 8 N1–N11 independently; no issue is closed by a planning change.

---

## 4.10 Phase 8 addendum: 2026-11-15 competitor matrix (Protect 7.4.96 + Network 11 stats)

Source: `~/inbox/unifi-competitor-gap-matrix-2026-11-15.md`. Elvis's coverage map is unchanged at 6 covered / 17 partial / 10 gaps until this addendum's code lands. Rival columns are claimed/documented, not live-verified. Close-next ranking from that matrix:

| Rank | Item | This addendum |
|---|---|---|
| 1 | Protect external arm profiles | Implemented (mock-tested): `src/tools/protect_external_arm.py` against `/v1/external/arm-profiles`. Prerequisite NVR `featureFlags.useExternalAlarmManager` is now modelled. Arm/disarm/create/update/delete are not live-verified. |
| 2 | Protect model additions (NVR featureFlags, sensor `isMountedIncorrectly`, camera `antiFlicker`) | Implemented (mock-tested). |
| 3 | Protect `subscribe/updates` + speaker `stop-siren` | Implemented (mock-tested). Subscribe is a polling GET matching existing device/event subscribe tools, not a live websocket. |
| 4 | Network 11 MODERN statistics engine | Implemented as local v2 reads (`get_statistics_source`, `get_recent_statistics_series`). Not in the Integration API 11.0.97 spec. Not live-verified. |
| 5 | SD-WAN policy authoring | Still discovery. Both rivals match the read side; nobody authors typed policies. Issue #292. |
| 6 | Standalone Network Application Server | Documentation/config parity only. No code in this addendum. |
| 7 | OON objects | Rivals lead; not in this addendum. |
| 8–14 | Capture, UPS, Live Flows, Matter/Thread/Topology, WiFi WAN, external lists, backups/ZBF/USG, 8.x docs | Discovery, watch, or leave as partials. Issues #290–#293. |

Protect spec pin: `scripts/protect-api-spec-v7.4.96.json` (61 paths). New operations versus v7.3.70: `/v1/external/arm-profiles` family, `/v1/subscribe/updates`, `/v1/speakers/{id}/stop-siren`.

Live-hardware verification of Protect 7.4.96 writes and Network 11 stats payloads remains open, same class as Phase 5a.

---

## 5. Version roadmap

| Version | Scope | Notes |
|---|---|---|
| v0.6.4 | Patch | **Release candidate 2026-10-25**: dependency/security maintenance, trusted PyPI publishing, and release metadata synchronization |
| v0.6.1 | Patch | **Released 2026-10-14**: publishes the wheel, sdist and SBOM missing from v0.6.0 (immutable-release asset upload fixed), Supermemory v5 client |
| v0.6.0 | Fleet Phases 0–5 + Phase 7 | **Released 2026-10-12**: multi-controller fleet stack (`docs/FLEET_SCALING_PLAN.md`), SIEM export and audit retention, Ansible playbook, Helm chart and `-fleet` images, agent setup prompts |
| v0.5.0 | Phases 3 + 4 + 5a + 6 | **Tagged 2026-09-28, not published** (see the note below): 343 tools / 60 modules, Network v10.6.106 + Protect v7.3.68 + Mobility/InnerSpace/Carrier Fabric, transport auth hardening, spec-audit baseline. Folds the never-tagged `[0.4.0]` changelog entries |
| v0.2.5 | Earlier release | Tag `v0.2.5`; `v0.2.6` exists only on `batch2-review*` branches, not `main` |
| v1.0.0 | Phase 5 | Enterprise scale & operational excellence |
| v0.7.0 | Post-release increments | **Released 2026-10-29**: Phase 8 code/doc halves (N3 caveat in the stats tool output, N1 doc steering, N6 USG gating), the 10.6.109 live-controller baseline evidence and the early N1 answer (`.analysis-reports/live-controller-10.6-baseline-2026-10-29/`), local-build deployment paths, native MCP prompts, live A2A capabilities, Redis webhook event bus, `UNIFI_MIXED_MODE`, and the converge-and-idempotence playbook test. Breaking: `list_top_applications` / `get_speed_test_history` / `get_historical_stats` return dicts |
| v0.7.1+ | Later increments | Standalone Access API per the 2026-12-24 plan; remaining Phase 5 items; Phase 8's verification half (N1–N4 on a Network 11 controller, checklist step 5's UI capture, N5's URL-source field name, N1's deprecation decision) |

---

> **Versioning reconciled 2026-09-27 (release prep).** The next release is **v0.5.0**: `pyproject.toml` bumped 0.2.5 → 0.5.0, `CHANGELOG.md` folds `[0.4.0]` + `[Unreleased]` into `[0.5.0]`. The roadmap's earlier v1.1.0/v1.2.0 rows for Phases 5a/6 are superseded — both shipped before the first release cut and ride in v0.5.0. The `v0.2.6` tag remains a branch-only historical artifact and does not conflict. `v0.5.0` was tagged on 2026-09-28 after hardware verification but never published: its release workflow could not start (an account billing lock), and the re-run on 2026-10-12 failed because the job installed unpinned dev tools and a newer black rejected the tagged code. The release job now installs the locked versions (`uv sync --locked`). Everything in v0.5.0 plus fleet Phases 0–5 and Phase 7 ships as **v0.6.0**, the first release published since v0.2.6. The v0.6.0 release page has no assets: the repository has immutable releases on, and the workflow published before uploading the wheel, sdist and SBOM. The workflow now uploads to a draft and then publishes, and **v0.6.1** (2026-10-14) is the first release with its assets attached.

## 6. Required downstream docs

After each phase, keep these synchronized:

- `README.md`
- `API.md`
- `docs/UNIFI_API.md`
- `CHANGELOG.md`
- `GAP_REPORT.md`
- `TEST_STRATEGY.md`
- `RELEASE_CHECKLIST.md`
- `MAINTENANCE_POLICY.md`
- `ROADMAP.md`

New documents introduced by the roadmap:

- `SPEC.md`
- `NETWORK_PLAYBOOK.md`
- `HARBOR_SETUP.md`
- `MULTI_CONTROLLER.md`
- `METRICS.md`
- `WEBHOOK_SETUP.md`
- `A2A.md`
- `agent-card.json`
- `docs/NETWORK_11_COMPATIBILITY.md` (Phase 8)

---

## 7. Risk register

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Protect endpoints differ from docs | Medium | High | Verify against live hardware early |
| Multi-controller context leaks | Medium | High | Enforce async context isolation and tests |
| Dry-run interception is inconsistent | Medium | Medium | Decorator-based enforcement and CI checks |
| Redis unavailable for webhook bus | Low | Medium | Graceful single-instance fallback |
| RBAC misconfiguration grants too much access | Low | High | Default deny and explicit scope mapping |
| Metrics cardinality grows too large | Low | Medium | Cap label cardinality and keep labels stable |
| API/documentation drift returns | Medium | Medium | Phase gates require docs and implementation sync; spec snapshots pinned per release (P10) |
| Spec snapshots rot (pins drift again, as v10.1.68 did) | Medium | Medium | Quarterly re-audit against `developer.ui.com` index; keep `openapi.json` artifacts in-repo; legacy scrapers replaced with direct-download path |
| Latent Integration API write defects (audit 2026-09-26: adopt, port-action, client-action paths) | Resolved 2026-09-27 | High | Hardware probes confirmed all three (spec endpoints live, legacy routes 404); fixes shipped with spec-verified mocked tests — see `.analysis-reports/api-spec-audit-2026-09-26.md` addendum |
| Legacy firewall writes land wrongly or no-op after the forced ZBF migration (Network 11) | Medium — undocumented, affects every upgraded fleet | High | Live-controller test before claiming support (Phase 8, Fix 1); steer to the v2 policy tools in the tool descriptions and README; treat a silent no-op as a write failure, never a success |
| Site UIDs change on upgrade, leaving cached UUIDs and fleet site records stale (Network 11) | Low — a single unverified community report | High | Compare site UUIDs before and after an upgrade (Phase 8, Fix 2); add cache invalidation and re-resolution on a detected version change; keep fleet site records keyed on something stable if UIDs are confirmed to move |
| Empty statistics history after a Network 11 upgrade is misread as an outage or a broken tool | High if unsurfaced | Medium | Ship the statistics-reset caveat in the stats tool output and the docs (Phase 8, N3) independent of the payload-shape outcome |
| A tool claims to support a Network 11 feature with no documented API behind it | Medium | Medium | Model only what a live controller or the version-local Integrations documentation shows; record everything else as a documented Gap with a re-check trigger |
| The 2026-10-22 audit's repository snapshot is read as a current inventory | Medium | Low | The audit's counts (74 tools, 1,325 tests, 10 open PRs) describe a smaller surface than this repository; §2.4 records the discrepancy and every carried-forward claim is re-derived from the tree at `main` |

---

## 8. Maintenance rule

The development plan is not complete until documentation and implementation tell the same story. When a new capability is added, update the spec, roadmap, endpoint docs, and test strategy in the same change set.

The same rule applies to release support: a compatibility claim is only as good as the evidence behind it. The Network 11 position in §2.4 and §3.3 must be re-checked against each UniFi Network release — Ubiquiti publishes no Integration API changelog, so a release that changes the surface shows up as a live-controller observation, not as a notification. Each gap recorded in §3.3 carries either a status or a re-check trigger, and none may be promoted to "supported" without the evidence named in the Phase 8 exit criteria.

## 9. Evidence-backed context expansion (EV series, after Phase 8)

Input: `~/inbox/unifi-mcp-improvement.md`, a source-inspection report at `445ec3691d48d3c1113f205e3e256f48aa829e46`, not live or independent evidence. The local `main`, `origin/main` tracking ref, and this feature worktree HEAD matched that commit at the start of this work; no remote freshness check was performed. Relevant code and tests were inspected rather than treating the report as authority. This section appends IDs without renumbering the existing CG/N/phase work. SPEC §9 defines invariants; TODO tracks execution. Local tests, independent review, approved lab checks and live/deployment validation are distinct gates.

### Decision record

| Report recommendation | Decision and evidence/boundary |
|---|---|
| Add a separate capability manifest (T1) | Accepted with modification (EV-01): tool registry, prompt registry and generated agent card already derive availability; reconcile stale prose and test discovery instead of a second maintained registry. |
| Replace all resource strings with structured JSON (T2/T3) | Rejected as a silent breaking change; accept additive versioned evidence (EV-02/03). Existing text URIs remain byte-contract compatible. Expensive, parameter-rich collection is a read-only tool, not a controller-URI template without routing/auth. |
| Fleet/mixed controller resource URIs (F1/F2) | Deferred: current resources use process-wide settings; a URI parameter supplies neither routing nor authorization. EV-03 starts with one environment controller only and rejects DB/mixed modes until scope isolation is independently reviewed. |
| Inventory/topology prompt and bounded collection (T2/T3) | Accepted with modification (EV-02/03/04): reuse the client resolver and integration read paths, no unbounded topology wrapper or claims of atomicity. Explicit links only; source observation time/freshness unknown when absent. |
| Security audit/incident prompts (T4/T5) | Accepted for milestone 2 (EV-05/06), not evidence that reachability or complete telemetry exists. |
| Baseline and drift storage (T6) | Deferred (EV-07) pending persistence owner, retention, redaction, canonicalization and authorization; do not add migrations merely for a resource. |
| Plan-only scan prompt (T7) | Accepted with modification (EV-08); execution rejected in this scope. Future executor needs explicit target/privilege/exclusion/cancel/budget policy and separate approval. |
| Approval-bound change planning (T8) | Deferred (EV-09) pending ownership of policy revision, expiry, replay protection, exact diff and state reconciliation; existing confirm/dry-run is not an approval object. |
| Operations review and verification records (T9) | Deferred (EV-10) pending durable owner and scheduling boundary; MCP reads never schedule jobs. T10 independent review/lab remains a mandatory gate, not a feature claimed complete. |

### Dependency-aware milestones

| ID / priority / milestone | Scope and non-goals; dependencies / likely areas | Acceptance and required local tests; status |
|---|---|---|
| EV-01 P0 / M1 | Reconcile tool/prompt/resource advertising from live registries; `CLAUDE.md`, `README.md`, `docs/SKILLS.md`, `docs/PROMPTS.md`, generated card. No second registry. | Locally verified: reference counts removed, generated card and drift tests passed. Independent source review completed; live profile verification pending. |
| EV-02 P0 / M1 | Typed, additive envelope in `src/models/evidence.py`; provenance, status, freshness, completeness, bounds, redaction. No rewrite of legacy resources. | Locally verified model and mocked minimization tests; independent source review completed. Unknown source time remains unknown; no live semantics proven. |
| EV-03 P0 / M1 | Bounded local-only inventory/topology via `src/tools/`; existing UniFiClient/site resolver; no fleet/mixed resource URI, scans, writes or durable records. | Full offline suite passed (7,435 tests; 95.96% coverage); independent source review confirmed prior P1 repairs under the cooperative deadline. Strict bound remains EV-11; fleet/mixed routing deferred, lab pending. |
| EV-04 P0 / M1 | `inventory_topology_review` in `src/prompts/catalog.py`; reference docs and generated card. Depends on EV-03 registration. | Locally verified prompt availability, validation and pure FastMCP retrieval; independent source review completed. Lab gate pending. |
| EV-05 P1 / M2 | Security-configuration audit prompt; use existing firewall/ACL/VPN tools, no reachability claim. | Mock/prompt tests separate configuration from observed traffic; planned. |
| EV-06 P1 / M2 | Evidence-led incident prompt; depends on EV-02, bounded event/flow semantics. No packet capture. | Time-window/coverage and missing/failed source tests; planned. |
| EV-07 P1 / M3 | Baseline/drift design then implementation; storage owner and retention approval, scope policy, canonicalization, redaction. No migration yet. | Explicit ownership decision, compare added/removed/changed/unknown tests before drift prompt; deferred. |
| EV-08 P1 / M4 | Planning-only scan contract; external executor/approval boundary. No active scanner. | Validate allowlist, exclusions, rate, duration, cancellation and no-execution tests; planned after EV-02. |
| EV-09 P1 / M5 | Exact-target change-plan binding, state fingerprint, expiry, replay, outcome reconciliation; separate authorization for execution. | Negative binding/stale/replay/ambiguous-result tests and independent security review; deferred. |
| EV-10 P2 / M6 | Operational review, durable verification ownership and approved lab gate; no background schedule on resource reads. | Independent source review, SDK protocol tests, lab controller validation and deployment approval recorded separately; deferred. |
| EV-11 P1 / M1 follow-up | Decide strict hard-deadline semantics versus draining/cancelling in-flight reads; existing cooperative timer cannot force a non-cooperative cleanup to finish on time. No detached reads or new execution privileges. | Offline cancellation-delay test, explicit failure semantics, independent architecture/security review and lab timing test before any strict-SLA claim; blocked pending design. |

The server owns code/MCP contracts; noesis-ansible owns provisioning, noesis-command-and-control owns operator interfaces/policy, noesis-agent-stack owns orchestration/approval contracts. These are handoffs only: this work changes none of those repositories. Milestone 1 does not imply a deployable or live-verified release. No report recommendation authorizes a controller read, scan, mutation or external push.

Local EV-01–04 evidence: focused MCP/profile/resource/prompt/model/tool/fleet-tier
run passed 298 tests on an offline documentation-address fixture; `make lint`
and `make typecheck` passed. A broader unit run reached 1,710 passes but
stopped on two mixed-mode tests whose old equality assumption conflicted with
the deliberate EV-03 isolation. Those assertions were changed to require
preservation of every old tool and exclusion of only the new read; targeted
rerun passed. Independent review then found a real device-list shape with no
`id`, a pre-collection deadline gap and a reference-doc schema mismatch. The
first two have targeted regression tests and local repairs; the documentation
now locates `source` per section. The revised focused suite, independent
post-repair review, lab and broad-suite gates must be recorded separately;
no controller observation is claimed from these local results.

Subsequent full offline unit + coverage run (before review repairs): 7,429
passed, coverage 95.94% against the 80% gate, one existing Starlette/httpx
deprecation warning. Independent review of that revision failed on two P1
findings: ID normalization could misattribute an uplink, and slow cancellation
could overrun the stated deadline. Exact-ID matching now has a red-before-green
regression test. Slow cancellation now fails closed rather than returning late
evidence, but cannot guarantee strict wall-clock completion while also draining
the reads; EV-11 is an explicit gate. Four offline FastMCP discovery/call and
authorization tests cover mode/profile exposure, serialized read results,
other-controller refusal and module-scoped denial. No lab or deployment proof.

After regenerating `agent-card.json` from the updated tool docstring, the
final offline unit/coverage run passed 7,435 tests, 95.96% coverage, with one
Starlette/httpx deprecation warning. `make lint`, `make typecheck`, `make
security` and `git diff --check` passed on the modified source before that
run. The reviewer's two P1 findings were not acceptance: exact-ID matching
and slow-cancel fail-closed behavior require fresh independent re-review.
Strict wall-clock completion remains EV-11, not a claim for EV-03.

A subsequent independent read-only review matched the source hashes and ran
29 focused offline tests (44 deselected). It confirmed the two earlier P1
repairs within the documented cooperative contract, found no new blocker in
mode/profile discovery, wrapper authorization, prompt purity or resource
compatibility, and retained EV-11 as a P1 hard-deadline design gap. This is
review evidence, not lab interoperability or a release approval.

## 2026-12-24 product coverage

Basis: v0.14.0 (`e7029eb2`), [vendor references](docs/api-specs/README.md) received 2026-12-23. Counts below compare named tools with documented operations, not live behavior, active profiles or full schema compatibility. No runtime changes. [COVERAGE_MATRIX.csv](COVERAGE_MATRIX.csv) tracks these products by operation, replacing the old Access path-only inventory. Do not count planned, design or excluded rows as tools.

### Mobility v1.0.0 — 8/8 in source

[Mobility tools](src/tools/mobility.py) use the Site Manager cloud API key. Paths below follow `/v1/mobility/workspaces`; `W` in the path denotes `{workspaceID}` and `D` denotes `{deviceID}`. All three PUT tools require confirmation for execution and support `dry_run`.

| Method and suffix | Kind | Existing tool | Inputs beyond IDs |
| --- | --- | --- | --- |
| GET (base) | Read | `list_mobility_workspaces` | None |
| GET /W/admins | Read | `list_mobility_workspace_admins` | None |
| GET /W/devices | Read | `list_mobility_devices` | limit, offset |
| GET /W/devices/D | Read | `get_mobility_device` | None |
| GET /W/devices/D/clients | Read | `list_mobility_device_clients` | limit, offset |
| PUT /W/devices/D | Write | `update_mobility_device` | name |
| PUT /W/devices/D/network | Write | `update_mobility_device_network` | LAN and DHCP settings |
| PUT /W/devices/D/wireless | Write | `update_mobility_device_wireless` | SSID and secret input |

The direct deployment reportedly lists only five reads. [Registration](src/tool_registry.py) skips mutating tools when `settings.read_only` is true; that is a hypothesis, not a deployment finding. Record the image revision, API mode, `UNIFI_PROFILE`, effective `UNIFI_READ_ONLY`, caller role and any gateway allowlist without dumping environment values. Compare all pages of authenticated `tools/list` directly and through the gateway with an isolated same-revision registration test in both modes. Verify the three write schemas and mocked dry runs, not real changes. Elvis decides whether to expose writes; do not relax policy to test discovery.

Quarterly and before each release or vendor update, diff both cloud snapshots against Ubiquiti's current specifications by method, path, arguments, required fields, media types and response envelopes. Retain versioned pins, test drift and update this matrix in the same PR.

### InnerSpace v1.3.23 — 6/6 GET tools, four parameter gaps

[InnerSpace tools](src/tools/innerspace.py) use the cloud key and Cloud Connector console ID. These read paths follow `/v1/connector/consoles/{consoleId}/proxy/innerspace/integration/v1/`.

| GET suffix | Existing tool | Query or path coverage |
| --- | --- | --- |
| `access_points` | `list_innerspace_access_points` | Missing optional `siteId` |
| `floor_plans` | `list_innerspace_floor_plans` | Missing optional `siteId` |
| `inventory` | `list_innerspace_inventory` | Missing optional `siteId` |
| `switches` | `list_innerspace_switches` | `site_id` → `siteId` present |
| `project` | `get_innerspace_project` | Missing optional `mode` (vendor default `3D`) |
| `assets/{planId}/{filename}` | `download_innerspace_asset` | Both path inputs present |

Next PR: mirror switches with `site_id: str | None = None` on the three lists and `mode: Literal["3D", "2D"] | None = None` on project. Omit unset keys, reject invalid modes before I/O, and test both modes, exact `siteId` serialization, omission and unchanged paths in `tests/unit/tools/test_innerspace.py`. Update descriptions and parameter coverage, not the tool count.

Separate contract tests are needed: `_extract_collection` accepts lists or `data`, but the spec uses `access_points`, `floor_plans`, `devices` and `switches`. A valid result may look empty. [Models](src/models/innerspace.py) permit extras and do not type the project’s nested shapes, plans, products, wall types, attenuation types and project data. [SiteManagerClient.get](src/api/site_manager_client.py) parses JSON while assets specify JPEG/PNG. Test named envelopes, empty vs malformed responses, nested data and bounded binary handling before calling this schema-complete.

### Standalone Access — actionable, 0/109 implemented

The [official PDF](https://assets.identity.ui.com/unifi-access/api_reference.pdf) and [sanitized conversion](docs/api-specs/unifi-access-api-spec.md#operation-index) supersede the portal-only assessment. No generic proxy, Network access control or role check counts as Access coverage. Site Manager v1.0 lacks the Fabric/People/Roles/Identity endpoints needed for Fabric/ZTNA orchestration; that remains upstream-blocked, distinct from Carrier Fabric. SCIM provisioning is a separate slice, not an Access endpoint.

| Reference group | Sections counted |
| --- | ---: |
| §3 Users and groups | 29 |
| §4 Visitors | 13 |
| §5 Policies, holidays and schedules | 15 |
| §6 Credentials (omit schema and flowchart sections) | 16 |
| §7 Spaces and doors | 13 |
| §8 Devices | 4 |
| §9 System logs | 4 |
| §10 UniFi Identity resources | 6 |
| §11 Notifications and webhooks | 7 |
| §12 API-server certificates | 2 |
| Total | 109 |

#### Delivery order and acceptance

Estimates are engineering days before hardware scheduling. Phase A underpins every tool. B precedes C within each resource group. D is design only; X is excluded by design.

1. A — client and auth (0 operations, 3–5 days). Add opt-in Access settings, a secret token from Access Settings and a `Settings` path helper for `https://<console>:12445/api/v1/developer/`. Send Bearer auth only to that console. Follow [TLS policy](src/config/config.py): verify by default, support a trusted local CA for self-signed consoles, never silently downgrade or follow cross-host redirects. Require the listed permission key even for reads using edit scope. Mock TLS, absent configuration, scope failures, timeouts and application errors before registration.
2. B — 40 reads (10–15 days). Start with users/groups and visitors, then policies, schedules and holidays; credentials metadata; spaces, devices, logs and Identity resources. Test each group against sanitized examples, sparse responses, empty pages, boundaries and permission failures. Treat §§9.2–9.3 as read-only POST queries; cap export sizes and return only approved, redacted data. No arbitrary paths, URLs or credential material.
3. C — 57 writes (20–30 days). Follow B's resource order, leaving physical actions until last. Test confirmed, denied, ambiguous, dry-run, duplicate and partial-result cases for each tool. Mock physical operations; require separate human approval for each live action. Document reversal or irreversibility before enabling writes.
4. D — 7 design entries (3–5 days). Design bounded, cancellable WebSocket reads (§11.1), the event catalog (§11.2), webhook management (§§11.3–11.6) and inbound delivery (§11.7). No listener or endpoint registration in this phase. Elvis must choose an isolated receiver versus an existing trusted ingress. Require signature verification, timestamp/replay checks, rate and size limits, deduplication, destination allowlisting and secret isolation. The catalog and callback are not outbound tools.
5. X — 5 excluded sections. No PIN generation returning a secret, QR credential download, Touch Pass purchase/payment or API-server certificate upload/delete. Never export credential secrets through related reads, logs, resources or previews.

For every phase, run targeted mocked tests and sanitized contract fixtures, then `pytest tests/ -m "not integration" --cov=src --cov-fail-under=80`, `make lint`, `make typecheck`, `make docs-coverage` and `git diff --check`. Check registration, read-only filtering and tier snapshots. Update the API reference, skills, agent card, matrix and verified tool counts with each implementation; PRs must list covered, deferred and excluded sections and test evidence. No count increase for foundations or design. Mark implemented tools **implemented-needs-verification** until Elvis provides an approved standalone lab console. Record version, TLS and least-privilege scope, compare sanitized responses with fixtures, check pagination and denial paths, preview writes, then independently verify and reverse only explicitly approved test changes. Never test unlock or emergency actions on occupied sites.

#### Rules for every Access matrix row

Use the method and path suffix below with the Phase A prefix. Section numbers key the exact request and response tables in the conversion. R/W means semantic read/write, not HTTP verb. The last column names proposals, not registered tools. Use only the cited vendor sources; discovery indexes are not endpoint evidence.

- Define operation-specific Pydantic v2 request and result models (`extra="forbid"`), explicit aliases and constrained enums/IDs, typed envelopes and lists. Project safe response fields before serialization; fail closed on incompatible shapes. No raw dict dispatch. Use opaque local references for credential inputs, including `:token`, and never log the resolved URL. Do not expose raw secrets, PINs, webhook headers, QR images or tokens in outputs, errors, fixtures, commits or audit logs. Use obviously fake fixtures.
- Only §§3.5, 3.24, 4.4, 6.8, 6.12 and 9.2 expose `page_num`/`page_size`. Respect each section's bounds and query/body placement. Preserve documented filters (user keyword/status/admin, visitor status/keyword, pass status or search condition, log topic/time/actor); omit unset values. Do not invent paging for other rows. Limit batches and binary responses.
- Check HTTP status and vendor `code` even on HTTP success. Distinguish invalid input, authentication, missing scope, not found, conflict, rate limit and transient failure. Map `CODE_OTHERS_UID_ADOPTED_NOT_SUPPORTED` to a non-retryable message: Identity Enterprise upgrade disables this standalone API; use the separate SCIM provisioning path. Never retry a mutation after an uncertain outcome.
- Every write uses `@write_tool`, `confirm` and `dry_run`; preview without mutation. Resolve all targets before execution; on any missing, partial or ambiguous match stop and list safe candidates. Compare current state before updates, avoid duplicate assignments, reconcile per-target successes and failures before any retry. Audit actor, operation, safe target IDs and outcome only.
- Remote unlock, temporary unlock rules, emergency, evacuation and lockdown changes require a second action-specific confirmation bound to the console, current state and explicit affected door IDs. Never permit wildcard or implicit bulk unlock. Reject stale previews and any console-wide operation whose affected doors cannot be enumerated and confirmed individually.

#### Access operation matrix

| § | Phase/kind | Method and suffix | Permission key | Proposed tool or reason |
| --- | --- | --- | --- | --- |
| 3.2 | C/W | `POST /users` | `edit:user` | `create_access_user` |
| 3.3 | C/W | `PUT /users/:id` | `edit:user` | `update_access_user` |
| 3.4 | B/R | `GET /users/:id` | `view:user` | `get_access_user` |
| 3.5 | B/R | `GET /users` | `view:user` | `list_access_users` |
| 3.6 | C/W | `PUT /users/:id/access_policies` | `edit:user` | `assign_access_user_policy` |
| 3.7 | C/W | `PUT /users/:id/nfc_cards` | `edit:user` | `assign_access_user_nfc_card` |
| 3.8 | C/W | `PUT /users/:id/nfc_cards/delete` | `edit:user` | `unassign_access_user_nfc_card` |
| 3.9 | C/W | `PUT /users/:id/pin_codes` | `edit:user` | `assign_access_user_pin` |
| 3.10 | C/W | `DELETE /users/:id/pin_codes` | `edit:user` | `unassign_access_user_pin` |
| 3.11 | C/W | `POST /user_groups` | `edit:user` | `create_access_user_group` |
| 3.12 | B/R | `GET /user_groups` | `view:user` | `list_access_user_groups` |
| 3.13 | B/R | `GET /user_groups/:id` | `view:user` | `get_access_user_group` |
| 3.14 | C/W | `PUT /user_groups/:id` | `edit:user` | `update_access_user_group` |
| 3.15 | C/W | `DELETE /user_groups/:id` | `edit:user` | `delete_access_user_group` |
| 3.16 | C/W | `POST /user_groups/:id/users` | `edit:user` | `assign_access_group_user` |
| 3.17 | C/W | `POST /user_groups/:id/users/delete` | `edit:user` | `unassign_access_group_user` |
| 3.18 | B/R | `GET /user_groups/:id/users` | `view:user` | `list_access_group_users` |
| 3.19 | B/R | `GET /user_groups/:id/users/all` | `view:user` | `list_access_all_group_users` |
| 3.20 | B/R | `GET /users/:id/access_policies` | `view:user` | `list_access_user_policies` |
| 3.21 | C/W | `PUT /user_groups/:id/access_policies` | `edit:user` | `assign_access_group_policy` |
| 3.22 | B/R | `GET /user_groups/:id/access_policies` | `view:user` | `list_access_group_policies` |
| 3.23 | C/W | `DELETE /users/:id` | `edit:user` | `delete_access_user` |
| 3.24 | B/R | `GET /users/search` | `view:user` | `search_access_users` |
| 3.25 | C/W | `PUT /users/:user_id/touch_passes/:touch_pass_id` | `edit:user` | `assign_access_user_touch_pass` |
| 3.26 | C/W | `DELETE /users/:user_id/touch_passes/:touch_pass_id` | `edit:user` | `unassign_access_user_touch_pass` |
| 3.27 | C/W | `PUT /users/touch_passes/assign` | `edit:user` | `batch_access_assign_touch_passes` |
| 3.28 | C/W | `PUT /users/:id/license_plates` | `edit:user` | `assign_access_user_plates` |
| 3.29 | C/W | `DELETE /users/:user_id/license_plates/:license_plate_id` | `edit:user` | `unassign_access_user_plates` |
| 3.30 | C/W | `POST /users/:id/avatar` | `edit:user` | `upload_access_user_picture` |
| 4.2 | C/W | `POST /visitors` | `edit:visitor` | `create_access_visitor` |
| 4.3 | B/R | `GET /visitors/:id` | `view:visitor` | `get_access_visitor` |
| 4.4 | B/R | `GET /visitors` | `view:visitor` | `list_access_visitors` |
| 4.5 | C/W | `PUT /visitors/:id` | `edit:visitor` | `update_access_visitor` |
| 4.6 | C/W | `DELETE /visitors/:id` | `edit:visitor` | `delete_access_visitor` |
| 4.7 | C/W | `PUT /visitors/:id/nfc_cards` | `edit:visitor` | `assign_access_visitor_nfc_card` |
| 4.8 | C/W | `PUT /visitors/:id/nfc_cards/delete` | `edit:visitor` | `unassign_access_visitor_nfc_card` |
| 4.9 | C/W | `PUT /visitors/:id/pin_codes` | `edit:visitor` | `assign_access_visitor_pin` |
| 4.10 | C/W | `DELETE /visitors/:id/pin_codes` | `edit:visitor` | `unassign_access_visitor_pin` |
| 4.11 | C/W | `PUT /visitors/:id/qr_codes` | `edit:visitor` | `assign_access_visitor_qr` |
| 4.12 | C/W | `DELETE /visitors/:id/qr_codes` | `edit:visitor` | `unassign_access_visitor_qr` |
| 4.13 | C/W | `PUT /visitors/:id/license_plates` | `edit:visitor` | `assign_access_visitor_plates` |
| 4.14 | C/W | `DELETE /visitors/:visitor_id/license_plates/:license_plate_id` | `edit:visitor` | `unassign_access_visitor_plate` |
| 5.2 | C/W | `POST /access_policies` | `edit:policy` | `create_access_policy` |
| 5.3 | C/W | `PUT /access_policies/:id` | `edit:policy` | `update_access_policy` |
| 5.4 | C/W | `DELETE /access_policies/:id` | `edit:policy` | `delete_access_policy` |
| 5.5 | B/R | `GET /access_policies/:id` | `view:policy` | `get_access_policy` |
| 5.6 | B/R | `GET /access_policies` | `view:policy` | `list_access_policies` |
| 5.8 | C/W | `POST /access_policies/holiday_groups` | `edit:policy` | `create_access_holiday_group` |
| 5.9 | C/W | `PUT /access_policies/holiday_groups/:id` | `edit:policy` | `update_access_holiday_group` |
| 5.10 | C/W | `DELETE /access_policies/holiday_groups/:id` | `edit:policy` | `delete_access_holiday_group` |
| 5.11 | B/R | `GET /access_policies/holiday_groups/:id` | `view:policy` | `get_access_holiday_group` |
| 5.12 | B/R | `GET /access_policies/holiday_groups` | `view:policy` | `list_access_holiday_groups` |
| 5.14 | C/W | `POST /access_policies/schedules` | `edit:policy` | `create_access_schedule` |
| 5.15 | C/W | `PUT /access_policies/schedules/:id` | `edit:policy` | `update_access_schedule` |
| 5.16 | B/R | `GET /access_policies/schedules/:id` | `view:policy` | `get_access_schedule` |
| 5.17 | B/R | `GET /access_policies/schedules` | `view:policy` | `list_access_schedules` |
| 5.18 | C/W | `DELETE /access_policies/schedules/:id` | `edit:policy` | `delete_access_schedule` |
| 6.1 | X/W | `POST /credentials/pin_codes` | `view:credential` | PIN generation returns a secret |
| 6.2 | C/W | `POST /credentials/nfc_cards/sessions` | `edit:credential` | `enroll_access_nfc_card` |
| 6.3 | B/R | `GET /credentials/nfc_cards/sessions/:id` | `edit:credential` | `get_access_nfc_enrollment` |
| 6.4 | C/W | `DELETE /credentials/nfc_cards/sessions/:id` | `edit:credential` | `delete_access_nfc_enrollment` |
| 6.7 | B/R | `GET /credentials/nfc_cards/tokens/:token` | `view:credential` | `get_access_nfc_card` |
| 6.8 | B/R | `GET /credentials/nfc_cards/tokens` | `view:credential` | `list_access_nfc_cards` |
| 6.9 | C/W | `DELETE /credentials/nfc_cards/tokens/:token` | `edit:credential` | `delete_access_nfc_card` |
| 6.10 | C/W | `PUT /credentials/nfc_cards/tokens/:token` | `edit:credential` | `update_access_nfc_card` |
| 6.12 | B/R | `GET /credentials/touch_passes` | `view:credential` | `list_access_touch_passes` |
| 6.13 | B/R | `GET /credentials/touch_passes/search` | `view:credential` | `search_access_touch_passes` |
| 6.14 | B/R | `GET /credentials/touch_passes/assignable` | `view:credential` | `list_access_assignable_touch_passes` |
| 6.15 | C/W | `PUT /credentials/touch_passes/:id` | `edit:credential` | `update_access_touch_pass` |
| 6.16 | B/R | `GET /credentials/touch_passes/:id` | `view:credential` | `get_access_touch_pass` |
| 6.17 | X/W | `POST /credentials/touch_passes` | `edit:credential` | Touch Pass purchase/payment |
| 6.18 | X/R | `GET /credentials/qr_codes/download/:visitor_id` | `view:credential` | QR credential export |
| 6.19 | C/W | `POST /credentials/nfc_cards/import` | `edit:credential` | `import_access_nfc_cards` |
| 7.1 | B/R | `GET /door_groups/topology` | `view:space` | `get_access_door_group_topology` |
| 7.2 | C/W | `POST /door_groups` | `edit:space` | `create_access_door_group` |
| 7.3 | B/R | `GET /door_groups/:id` | `view:space` | `get_access_door_group` |
| 7.4 | C/W | `PUT /door_groups/:id` | `edit:space` | `update_access_door_group` |
| 7.5 | B/R | `GET /door_groups` | `view:space` | `list_access_door_groups` |
| 7.6 | C/W | `DELETE /door_groups/:id` | `edit:space` | `delete_access_door_group` |
| 7.7 | B/R | `GET /doors/:id` | `view:space` | `get_access_door` |
| 7.8 | B/R | `GET /doors` | `view:space` | `list_access_doors` |
| 7.9 | C/W | `PUT /doors/:id/unlock` | `edit:space` | `unlock_access_door` |
| 7.10 | C/W | `PUT /doors/:id/lock_rule` | `edit:space` | `set_access_door_lock_rule` |
| 7.11 | B/R | `GET /doors/:id/lock_rule` | `view:space` | `get_access_door_lock_rule` |
| 7.12 | C/W | `PUT /doors/settings/emergency` | `edit:space` | `set_access_door_emergency_status` |
| 7.13 | B/R | `GET /doors/settings/emergency` | `view:space` | `get_access_door_emergency_status` |
| 8.1 | B/R | `GET /devices` | `view:device` | `list_access_devices` |
| 8.2 | B/R | `GET /devices/:device_id/settings` | `view:device` | `get_access_device_methods` |
| 8.3 | C/W | `PUT /devices/:device_id/settings` | `edit:device` | `update_access_device_methods` |
| 8.4 | C/W | `POST /devices/:device_id/doorbell` | `edit:device` | `trigger_access_doorbells` |
| 9.2 | B/R | `POST /system/logs` | `view:system_log` | `list_access_system_logs` |
| 9.3 | B/R | `POST /system/logs/export` | `view:system_log` | `export_access_system_logs` |
| 9.4 | B/R | `GET /system/logs/resource/:id` | `view:system_log` | `get_access_log_resource` |
| 9.5 | B/R | `GET /system/static/:path` | `view:system_log` | `get_access_log_static_resource` |
| 10.1 | C/W | `POST /users/identity/invitations` | `edit:user` | `send_access_identity_invitations` |
| 10.2 | B/R | `GET /users/identity/assignments` | `view:user` | `list_access_available_resources` |
| 10.3 | C/W | `POST /users/:id/identity/assignments` | `edit:user` | `assign_access_user_resources` |
| 10.4 | B/R | `GET /users/:id/identity/assignments` | `view:user` | `list_access_user_resources` |
| 10.5 | C/W | `POST /user_groups/:id/identity/assignments` | `edit:user` | `assign_access_group_resources` |
| 10.6 | B/R | `GET /user_groups/:id/identity/assignments` | `view:user` | `list_access_group_resources` |
| 11.1 | D/R | `GET /devices/notifications` | `view:device` | `watch_access_notifications` |
| 11.2 | D | `—` | `—` | event catalog, no request |
| 11.3 | D/R | `GET /webhooks/endpoints` | `view:webhook` | `list_access_webhooks` |
| 11.4 | D/W | `POST /webhooks/endpoints` | `edit:webhook` | `create_access_webhook` |
| 11.5 | D/W | `PUT /webhooks/endpoints/:id` | `edit:webhook` | `update_access_webhook` |
| 11.6 | D/W | `DELETE /webhooks/endpoints/:id` | `edit:webhook` | `delete_access_webhook` |
| 11.7 | D | `POST Your webhook endpoint` | `—` | inbound callback, not a console tool |
| 12.1 | X/W | `POST /api_server/certificates` | `edit:api_server` | certificate upload changes trust |
| 12.2 | X/W | `DELETE /api_server/certificates` | `edit:api_server` | certificate deletion changes trust |
