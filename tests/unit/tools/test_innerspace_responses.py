"""InnerSpace v1.3.23 wire fixtures; no live console or cloud connection."""

import base64
import json
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from src.api.site_manager_client import SiteManagerClient
from src.tools import innerspace
from src.utils import APIError, AuthenticationError, ResourceNotFoundError

pytestmark = pytest.mark.asyncio
_ID = "00000000-0000-4000-8000-000000000001"
_DEVICE = {"id": _ID, "name": "Fake", "model": "Example", "mac": None, "serial": None}
_PLACED = dict(_DEVICE, floor_plan_id=_ID, x=0, y=2.5, status="offline")
_PLAN = {
    "id": _ID,
    "name": "Fake",
    "floor_number": 0,
    "image_url": "floor.png",
    "ppm": 1.5,
    "width": 10,
    "height": 20,
    "origin_x": -1,
    "origin_y": 0,
    "site_id": "fake-site",
}


@pytest.fixture
def settings():
    config = MagicMock(site_manager_enabled=True, request_timeout=5, log_level="INFO")
    config.get_headers.return_value = {}
    return config


@pytest.mark.parametrize(
    "key,tool,item",
    [
        ("devices", innerspace.list_innerspace_inventory, _DEVICE),
        ("floor_plans", innerspace.list_innerspace_floor_plans, _PLAN),
        ("switches", innerspace.list_innerspace_switches, dict(_PLACED, type="switch")),
        (
            "access_points",
            innerspace.list_innerspace_access_points,
            dict(_PLACED, height=3, azimuth=90, mount="wall"),
        ),
    ],
)
async def test_named_collection(settings, key, tool, item):
    for rows in ([item], []):
        with patch.object(SiteManagerClient, "get", AsyncMock(return_value={key: rows})):
            result = await tool(_ID, settings)
        assert result["data"] == rows
        assert result["count"] == len(rows)
        assert result["console_id"] == _ID


@pytest.mark.parametrize("body", [{}, {"devices": None}, {"devices": [None]}, {"data": {}}])
async def test_malformed_inventory_is_not_empty(settings, body):
    with (
        patch.object(SiteManagerClient, "get", AsyncMock(return_value=body)),
        pytest.raises(APIError),
    ):
        await innerspace.list_innerspace_inventory(_ID, settings)


@pytest.mark.parametrize("item", [{}, {**_DEVICE, "model": 1}, {**_DEVICE, "serial": False}])
async def test_invalid_device_fields(settings, item):
    with patch.object(SiteManagerClient, "get", AsyncMock(return_value={"devices": [item]})):
        with pytest.raises(APIError):
            await innerspace.list_innerspace_inventory(_ID, settings)


async def test_nested_project(settings):
    spec = Path(__file__).resolve().parents[3] / "scripts/innerspace-api-spec-v1.3.23.json"
    content = json.loads(spec.read_text())["paths"]["/v1/project"]["get"]["responses"]["200"][
        "content"
    ]
    fields = content["application/json"]["schema"]["properties"]["data"]["properties"]
    stamps = {"createdAt": "2026-01-01T00:00:00Z", "updatedAt": "2026-01-01T00:00:00Z"}
    kind = {"id": _ID, "name": "Fake", "projectId": _ID}
    data = {
        "shapes": fields["shapes"]["example"],
        "products": [{"id": _ID, "sku": "EXAMPLE"}],
        "project": dict(id=_ID, title="Fake", **stamps),
        "wallTypes": [kind],
        "attenuationObjectTypes": [kind],
        "plans": [
            dict(
                id=_ID,
                title="Fake",
                type="blank",
                projectId=_ID,
                siteId=None,
                ordering=0,
                location=None,
                attenuation=None,
                **stamps,
            )
        ],
    }
    expected = json.loads(json.dumps(data))
    with patch.object(SiteManagerClient, "get", AsyncMock(return_value={"data": data})):
        assert await innerspace.get_innerspace_project(_ID, settings) == expected
        data["project"]["title"] = 0
        with pytest.raises(APIError):
            await innerspace.get_innerspace_project(_ID, settings)


@pytest.mark.parametrize("body", [[], {"data": None}, {"data": {"shapes": "wrong"}}])
async def test_invalid_project(settings, body):
    with (
        patch.object(SiteManagerClient, "get", AsyncMock(return_value=body)),
        pytest.raises(APIError),
    ):
        await innerspace.get_innerspace_project(_ID, settings)


async def test_legacy_json_asset(settings):
    result = await _download(settings, httpx.Response(200, json={"data": {"bytes": "example"}}))
    assert result["content"] == {"bytes": "example"}


async def _download(settings, response):
    async def reply(request):
        assert request.url.path.endswith(f"/v1/assets/{_ID}/example.png")
        return response

    async with httpx.AsyncClient(
        base_url="https://fake.invalid/v1/", transport=httpx.MockTransport(reply)
    ) as http:
        with (
            patch("src.api.site_manager_client.httpx.AsyncClient", return_value=http),
            patch.object(SiteManagerClient, "authenticate", AsyncMock()),
        ):
            return await innerspace.download_innerspace_asset(_ID, _ID, "example.png", settings)


@pytest.mark.parametrize(
    "mime,raw", [("image/png", b"\x89PNG\r\n\x1a\n\xff"), ("image/jpeg", b"\xff\xd8\xff\xd9")]
)
async def test_asset_wire_bytes(settings, mime, raw):
    result = await _download(
        settings, httpx.Response(200, headers={"Content-Type": mime}, content=raw)
    )
    content = json.loads(json.dumps(result))["content"]
    assert content["mime_type"] == mime
    assert base64.b64decode(content["base64"], validate=True) == raw


@pytest.mark.parametrize(
    "status,error", [(401, AuthenticationError), (404, ResourceNotFoundError), (500, APIError)]
)
async def test_asset_http_error(settings, status, error):
    with pytest.raises(error) as caught:
        await _download(settings, httpx.Response(status, text="private body"))
    assert "private body" not in str(caught.value)


@pytest.mark.parametrize(
    "mime,body", [("text/html", b"not an image"), ("image/png", b""), ("image/jpeg", b"x" * 9)]
)
async def test_asset_rejects_bad_content(settings, mime, body):
    with (
        patch("src.api.site_manager_client._MAX_ASSET_BYTES", 8, create=True),
        pytest.raises(APIError),
    ):
        await _download(settings, httpx.Response(200, headers={"Content-Type": mime}, content=body))
