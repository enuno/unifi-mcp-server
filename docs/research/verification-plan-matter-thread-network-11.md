# Live verification plan — Matter and Thread on UniFi Network 11 (coverage items 19, 20)

**Status:** prepared, not executed. No Network 11 console with a Thread
network or a commissioned Matter node is available to this project, so
nothing in this plan has been run. Every step is written to be executed as-is
on the first session with such a console.

**What this covers.** The three read tools added in #334:

| Item | Surface | Tool | Route |
|---|---|---|---|
| 20 | Thread networks | `list_thread_networks` | `GET /proxy/network/v2/api/site/{site}/thread-networks` |
| 19 | Matter nodes | `list_matter_nodes` | `GET /proxy/network/v2/api/site/{site}/matter/nodes` |
| 19, 20 | Matter-over-Thread clients | `list_matter_thread_clients` | `GET /proxy/network/v2/api/site/{site}/clients/active`, filtered to `type == MATTER_THREAD` |

**Evidence class of the code being verified:** *derived*. Neither the
published Network v11.0.97 Integration API nor Site Manager v1.0.0 has a
Matter or Thread path (re-checked against `developer.ui.com` on 2026-11-29).
The routes and field names come from the Network Application 11.0.97 package,
recorded in `matter-thread-network-11-discovery.md`. The tools are typed
(`ThreadNetwork`, `ThreadBorderRouter`, `MatterNode`, `MatterThreadClient` in
`src/models/matter.py`) and mock-tested. This plan supplies what a mock
cannot: the console's own answers.

**Read-only.** Every step below is a GET. The Matter write routes (queue a
pairing code, open a commissioning window, remove a node) are intentionally
not built, and this plan does not exercise them through any other path.

---

## Part 0 — The console you need

| Requirement | Why |
|---|---|
| UniFi Network **11.0.97 or later** on a UniFi OS console, local API reachable | The routes were derived from the 11.0.97 package, so that is the earliest release known to carry them. 10.6.111 answers 404 on both (re-observed 2026-11-29). |
| A device that acts as a **Thread border router** and that this Network application manages | `list_thread_networks` needs at least one network with a border router to show `border_routers` populated. |
| **At least one Matter-over-Thread node, commissioned** through Settings > Matter (status `COMMISSIONED`) | `list_matter_nodes` needs a node, and `list_matter_thread_clients` needs a `MATTER_THREAD` client record to join against. |
| Optionally, a second node left in a non-final state (`QUEUED`, `FAILED`) | It shows how the console reports a node that is not commissioned. |
| The server in **local mode** (`UNIFI_API_TYPE=local`) with the normal API key | The tools refuse every other mode, and #334 found no session requirement on this route family. Step 1.3 settles that question for Network 11. |

Record the console model, the Network application version string from
`GET /proxy/network/integration/v1/info`, and the border router and Matter
node models (vendor, product). Redact serials and MACs.

## Part 1 — Reachability and authentication

### 1.1 The version gate

```
GET /proxy/network/integration/v1/info
```

Expected: `applicationVersion` of `11.0.97` or later. Baseline: `10.6.111` on
the project console, 2026-11-29.

### 1.2 The control route, same session

```
GET /proxy/network/v2/api/site/{site}/trafficroutes
```

Expected: **200**. This is the control from #334: it shares the
`/v2/api/site/{site}/` family and the credential with the Matter routes. If it
does not answer 200, stop. The problem is the connection, not Matter.

### 1.3 The open authentication question

Call both feature routes with the **API key only**:

```
list_thread_networks(site_id="default")
list_matter_nodes(site_id="default")
```

| Answer | Meaning | Action |
|---|---|---|
| 200, `supported: true` | API-key auth works on Network 11 | Continue |
| 401 or 403 | Network 11 gates Matter behind a session or a privilege | Record the verbatim body. The tools need a session path; open an issue and stop |
| 404, with 1.2 = 200 | The route is still absent on this release | Record the version. The derived path is wrong for it |

This is section 6, question 2 of the discovery record, and only this step can
answer it.

## Part 2 — Thread networks (item 20)

### 2.1 Read

```
list_thread_networks(site_id="default")
```

Expected: `supported: true`, `count >= 1`. For each network, record which
`ThreadNetwork` fields arrived populated: `network_name`, `extended_pan_id`,
`channel`, `controller`, `thread_version`, `device_count`, `fabric_count`,
`border_routers[]`.

### 2.2 The raw shape

The tool result is normalised by the model, so it cannot show the wire
shape. Capture the raw body of the same GET once (client instrumentation or a
direct request with the same key) and record:

- envelope: bare array or `{"data": [...]}`? The tool accepts both.
- the **exact key spelling and casing** of every field the model maps. These
  are derived, not observed. A mismatch is a finding: the model field stays
  `None` while the raw body carries the value.
- that `fingerprint`, `host`, `domainName`, `stateBitmap`, `sequenceNumber`
  and `backboneRouterPort` are **absent from the tool result**, whether or
  not the raw body carries them.
- that no Matter fabric identifier appears in the tool result. Only
  `fabric_count` may.

### 2.3 A neighbouring network

If the site detects a Thread network it does not run (a neighbour's), record
how it appears: no border routers, `controller` empty or foreign. The tool
treats that as normal, and this step confirms that is the right reading.

## Part 3 — Matter nodes (item 19)

### 3.1 Read

```
list_matter_nodes(site_id="default")
```

Expected: `supported: true`, one record per node. Record `node_id`, `name`,
`status`, `online`, `device_type_name`, `vendor_name`, `product_name`,
`model`, `software_version_string`, `thread_client_id`, `last_online_at`,
`error_code`.

### 3.2 Commissioning states

The model passes `status` through as a string. Record every value observed
and compare it with the UI-bundle list: `QUEUED`, `COMMISSIONING`,
`PROVISIONING`, `COMMISSIONED`, `FAILED`, `UNVERIFIED`, `REMOVED`. A value
outside the list is a finding to add to the discovery record, not a failure.

### 3.3 The setup code never leaves

From the raw body (2.2 method), record whether the node carries a
`setupCode`. Then confirm the **tool result** has no `setupCode`, in any
casing, whether or not the raw body has one. This is the security property
the allowlist in `MatterNode.from_api` exists for. If the raw body does carry
it, commit nothing from that capture.

## Part 4 — The client join (items 19 and 20)

### 4.1 Read

```
list_matter_thread_clients(site_id="default")
```

Expected: one `MATTER_THREAD` record per online Matter-over-Thread node.
Baseline on 10.6.111 (2026-11-29): `clients/active` answered 200 with six
records, all `type: WIRELESS`, so the filter returned nothing there.

### 4.2 The join key

For each node from 3.1 with a `thread_client_id`, find the client from 4.1
whose `client_id` matches. Record:

- whether every commissioned, online node has a matching client;
- whether `client_id` is present on `MATTER_THREAD` records. On 10.6.111 the
  `WIRELESS` records carried no `client_id` key;
- whether the values match exactly, or only after normalisation (case, MAC
  separators).

This is section 6, question 3 of the discovery record. If the join does not
hold, the tool docstrings that promise it are wrong and must change.

## Part 5 — Negative paths on the same console

| Step | Call | Expected |
|---|---|---|
| 5.1 | `list_matter_nodes(site_id="no-such-site-xyz")` | **Raises** (unknown site), not `supported: false`. The control-route disambiguation exists for this case |
| 5.2 | Any of the three in cloud mode (`UNIFI_API_TYPE=cloud-ea`) | `NotImplementedError` naming local mode, and no request sent |
| 5.3 | `list_matter_thread_clients` on a site with no Matter devices | `count: 0` and `supported: true`, never an error |

## Part 6 — Record and close

For every step, record the tool call, the status code and the **verbatim**
body. Redact controller addresses, site identifiers, MACs, serials, Thread
network keys and any `setupCode`; never commit them.

Then answer, per item:

- **20 (Thread)**: did the route answer 200 under API-key auth? Do the
  recorded field names match `ThreadNetwork`/`ThreadBorderRouter`? Are the
  excluded internals absent from the result?
- **19 (Matter)**: did the route answer 200? Which `status` values occurred?
  Is `setupCode` absent from the result? Does the node-to-client join hold?

Where the console disagrees with the derived contract, **the console wins**.
Correct the model's field mapping, update the discovery record, and add the
recorded body (redacted) as a fixture to `tests/unit/tools/test_matter_tools.py`, so
the mock tests run against an observed shape rather than a derived one.
