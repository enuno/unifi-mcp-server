# UniFi API references

Received 2026-12-23. See the [operation plan](../../DEVELOPMENT_PLAN.md#2026-12-24-product-coverage) for the distinction between source coverage and console verification.

| Product | Source and version | Repository reference |
| --- | --- | --- |
| InnerSpace | Ubiquiti OpenAPI, `innerspace_v1.3.23_openapi.json` (release v1.3.23; `info.version` is `1`) | [Canonical snapshot](../../scripts/innerspace-api-spec-v1.3.23.json) |
| Mobility | Ubiquiti OpenAPI, `mobility_v1.0.0_openapi.json` (v1.0.0) | [Canonical snapshot](../../scripts/mobility-api-spec-v1.0.0.json) |
| Access | [Ubiquiti API reference PDF](https://assets.identity.ui.com/unifi-access/api_reference.pdf), changelog through v4.2.16 | [Sanitized Markdown conversion](unifi-access-api-spec.md#operation-index) |

Both received JSON documents matched the existing `scripts/` snapshots after parsing. Use those files for contract tests and version diffs rather than maintaining duplicate copies.

The Access conversion retains the source section numbers. Example credentials, including masked and unmasked Bearer headers, PINs, NFC tokens, webhook signing material and potentially sensitive identifiers, were replaced with placeholders. Never use the examples as credentials or runnable commands. PDF line wraps, uneven tables and inconsistent URL formatting remain; check the official PDF before implementing an ambiguous operation. In particular, §§9.4–9.5 omit the leading slash. The 109 entries include an event catalog and a callback contract, not 109 callable REST endpoints.
