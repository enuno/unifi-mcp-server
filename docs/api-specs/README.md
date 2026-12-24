# UniFi API references

Received 2026-12-23. The two supplied OpenAPI files match the repository snapshots after JSON parsing, so the links below reuse the canonical copies.

| Product | Source | Reference |
| --- | --- | --- |
| Access through v4.2.16 | [Official Ubiquiti PDF](https://assets.identity.ui.com/unifi-access/api_reference.pdf) | [Sanitized Markdown conversion, 109 operation sections](unifi-access-api-spec.md#operation-index) |
| InnerSpace v1.3.23 | `innerspace_v1.3.23_openapi.json` | [OpenAPI snapshot](../../scripts/innerspace-api-spec-v1.3.23.json) |
| Mobility v1.0.0 | `mobility_v1.0.0_openapi.json` | [OpenAPI snapshot](../../scripts/mobility-api-spec-v1.0.0.json) |

Access example credentials, masked and unmasked Bearer values, webhook signing material and potentially sensitive identifiers were replaced with `<ACCESS_API_TOKEN>`. This is a redaction marker, not an instruction to insert an API token into other fields. PDF line wraps and inconsistent table formatting remain; consult the PDF for ambiguous examples. The section count includes the webhook event catalog and callback contract, not just callable REST endpoints.
