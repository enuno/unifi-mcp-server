# Glama maintainer settings

The root [glama.json](../../glama.json) names `enuno` as a maintainer for claiming the listing.
Glama’s [claim schema](https://glama.ai/mcp/schemas/server.json) defines only
`maintainers`. The [FAQ](https://glama.ai/mcp/faq) puts the following settings
in Admin, not in the claim file. These files are templates, not automatic sync.

## Admin → Dockerfile

1. Open the [build editor](https://glama.ai/mcp/servers/enuno/unifi-mcp-server/admin/dockerfile).
   Use the [Dockerfile](Dockerfile) as the build spec. The release PR updates its
   `FROM` version, and the release fails if it doesn't match the tag. Glama does
   not sync this file, so copy it again once that image is on GHCR. Keep the
   environment defaults and the command `python -m src.main`. These defaults
   apply only to this image, not to the general server or Helm deployment.
2. Use [environment.schema.json](environment.schema.json) for the environment
   schema. Values are strings. **UNIFI_API_KEY is required and secret.** Set it
   as a protected runtime input. `writeOnly` documents intent, not encryption;
   verify masking and never bake a key into the image or a build log.
   `UNIFI_LOCAL_HOST` is required only for `UNIFI_API_TYPE=local`. All other
   listed inputs are optional. Keep TLS verification enabled. A hosted runner
   cannot reach a private console unless separately connected to its network.
3. For the build test only, use `offline-placeholder` as the API key placeholder,
   not a deployment default. Select **Deploy**. Verify stdio initialization,
   tool listing and `health_check`. This checks startup, not API credentials or
   controller connectivity. Never send the placeholder to a UniFi API.

The read-only viewer preset uses `cloud-ea`, `minimal` and `direct`. On 0.17.0
it exposes `get_site_details`, `list_sites`, `list_controllers`, `select_controller`,
`get_active_controller` and `health_check`. Local mode also includes client and
device reads. `UNIFI_PROFILE=all` widens the module selection without granting
writes. `UNIFI_TOOL_MODE=discovery` instead loads schemas on demand.

## Admin → Listing and Releases

- Maintainer: `enuno`. Keep **Networking and Infrastructure** and **Security and IAM**.
- Suggested description: “Inspect UniFi sites, network devices and clients through
  cloud or local APIs. The hosted preset starts read-only with a minimal tool list.”
- Suggested search terms: UniFi, Ubiquiti, network monitoring, Wi-Fi, MCP.
  Use relevant terms in listing copy if there is no dedicated tags field.
- Review the synced README against the [GitHub release](https://github.com/enuno/unifi-mcp-server/releases/latest).
  A GitHub release is not a Glama release. After approval, follow the
  [release guide](https://glama.ai/blog/2026-03-15-how-to-make-a-release) to
  publish the successful build with the same version as `health_check`.
  Check the [listing](https://glama.ai/mcp/servers/enuno/unifi-mcp-server)
  and [configuration](https://glama.ai/mcp/servers/enuno/unifi-mcp-server/schema)
  for the release, required key, TLS default and tool list. Retain the prior
  build settings so they can be restored and retested if necessary.

## Local smoke test

From the repository root, with Docker and the project virtual environment:

```bash
docker build -t unifi-glama:smoke docs/glama
.venv/bin/python - <<'PY'
import asyncio
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

async def check():
    params = StdioServerParameters(command="docker", args=[
        "run", "--rm", "--network", "none", "-i",
        "-e", "UNIFI_API_KEY=offline-placeholder", "unifi-glama:smoke",
    ])
    async with asyncio.timeout(60), stdio_client(params) as (reader, writer):
        async with ClientSession(reader, writer) as client:
            await client.initialize()
            names = {tool.name for tool in (await client.list_tools()).tools}
            assert {"health_check", "list_sites"} <= names
            result = await client.call_tool("health_check", {})
            assert not result.isError and result.structuredContent["status"] == "healthy"
            print(sorted(names), result.structuredContent)

asyncio.run(check())
PY
```
