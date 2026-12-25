# InnerSpace v1.3.23 response audit (2026-12-24)

Compared the [pinned OpenAPI document](../../scripts/innerspace-api-spec-v1.3.23.json) with [tools](../../src/tools/innerspace.py), [models](../../src/models/innerspace.py) and the [client](../../src/api/site_manager_client.py) at `5c6391c`. Evidence: [offline contract tests](../../tests/unit/tools/test_innerspace_responses.py), not hardware.

## Findings and compatibility

All paths below are GET under `/v1/`. The old list extractor recognized only bare arrays and `data` arrays. Every named array below therefore became a successful empty list. The old permissive models typed optional string `id`, `name` and `siteId`, accepted other fields as extras and added absent keys as null. The fix validates named arrays and returns the original rows without renaming, rounding or adding defaults. Bare arrays and legacy `data` arrays retain their old models.

| Path and tool | Severity | Wire fields and behavior |
| --- | --- | --- |
| `inventory` / `list_innerspace_inventory` | High | `devices[]`: string `id`, `name`, `model`; required nullable strings `mac`, `serial`. No placement or site fields required. |
| `access_points` / `list_innerspace_access_points` | High | `access_points[]`: inventory fields plus string `floor_plan_id`, numeric `x`, `y`, `height`, `azimuth`, nullable `mount` and `online`/`offline` status. |
| `switches` / `list_innerspace_switches` | High | `switches[]`: inventory fields plus `type: switch`, string `floor_plan_id`, numeric `x`, `y` and `online`/`offline` status. The outer `site_id` remains the request filter. |
| `floor_plans` / `list_innerspace_floor_plans` | High | `floor_plans[]`: string `id`, `name`; optional numeric `floor_number`, `ppm`, `width`, `height`, `origin_x`, `origin_y` and strings `image_url`, `site_id`. Preserve `site_id`, not the legacy alias `siteId`. |
| `project` / `get_innerspace_project` | Medium | The old model unwrapped `data` and retained nested values as untyped extras but injected top-level `id`/`name` nulls. Keep unwrapping, remove synthetic nulls for spec replies and validate the sections below. Flat legacy projects still use the old model. |
| `assets/{planId}/{filename}` / `download_innerspace_asset` | High | The JSON-only GET could not decode JPEG/PNG. Keep `plan_id`, `filename`, `content`. Read `content.mime_type` and decode `content.base64`; the former mocked `content.raw` bytes are not JSON-safe. Legacy JSON objects remain supported. |

## Project detail

`data.project` has string `id`, `title`, `createdAt`, `updatedAt`. `plans[]` adds `type`, `projectId`, optional nullable `siteId`, numeric `ordering`, nullable numeric `attenuation` and nullable `location` with numeric longitude, latitude and zoom. `products[]` contains `id` and optional `sku`. Both `wallTypes[]` and `attenuationObjectTypes[]` carry `id`, `name`, `projectId` strings.

`shapes[]` checks string IDs, nullable `planId`, string `type`, numeric `status` and arrays of numeric XYZ points. Tests compare all six example variants, including map scale and URLs, device base/POV rotations and rack data, scale defaults, wall geometry, calibration video coordinates and attenuation polygons. Variant-specific fields and extensions pass through unchanged. This is not exhaustive validation of geometry, UUIDs, timestamps or every enum constraint.

## Envelopes, limits and errors

The four MCP list wrappers still return `console_id`, computed `count` and `data`. No operation specifies pagination, metadata or non-200 error schemas. No cursor is inferred. Unknown outer metadata is not forwarded. Malformed collections and invalid nested project sections now raise `APIError` rather than reporting an empty success. A valid empty array still succeeds.

The five JSON operations retain Site Manager mapping: 401 authentication, 404 resource not found, other HTTP failures API error, HTTPX network errors network error, other exceptions generic API error. The shared JSON client can include upstream error text; this change does not alter that cross-service policy. The asset path maps 401/404 similarly, other non-200 statuses to API errors without body text, and transport errors to network errors. It requests identity encoding, rejects encoded, unsupported, empty or oversized bodies and caps the stream at 8 MiB before base64. This is a local limit, not a vendor guarantee. Media type is checked; image contents are not decoded or rendered.
