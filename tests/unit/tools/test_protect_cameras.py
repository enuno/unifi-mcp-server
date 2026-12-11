"""Unit tests for UniFi Protect camera tools."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.tools.protect_cameras import (
    get_protect_camera,
    goto_protect_camera_preset,
    list_protect_cameras,
    start_protect_camera_patrol,
    stop_protect_camera_patrol,
)
from src.utils.exceptions import APIError, ValidationError

# Realistic 24-hex-char Protect object id.
PTZ_CAM_ID = "5f3e9a1c7b2d4e6f8a0c1d2e"


@pytest.fixture
def mock_settings():
    settings = MagicMock()
    settings.log_level = "INFO"
    settings.get_protect_integration_path = MagicMock(
        side_effect=lambda endpoint: f"/integration/v1/{endpoint.lstrip('/')}"
    )
    return settings


@pytest.fixture
def mock_client():
    client = AsyncMock()
    client.authenticate = AsyncMock()
    client.get = AsyncMock()
    client.__aenter__ = AsyncMock(return_value=client)
    client.__aexit__ = AsyncMock(return_value=False)
    return client


@pytest.mark.asyncio
async def test_list_protect_cameras_success(mock_settings, mock_client):
    mock_response = {
        "offset": 0,
        "limit": 10,
        "count": 2,
        "totalCount": 2,
        "data": [
            {"id": "cam-1", "name": "Front Door", "model": "G4 Pro", "isRecording": True},
            {"id": "cam-2", "name": "Garage", "model": "G5 Bullet", "isRecording": False},
        ],
    }
    mock_client.get = AsyncMock(return_value=mock_response)

    with patch("src.tools.protect_cameras.ProtectClient", return_value=mock_client):
        result = await list_protect_cameras(mock_settings, limit=10, offset=0)

    mock_client.authenticate.assert_awaited_once()
    mock_client.get.assert_awaited_once_with(
        "/integration/v1/cameras", params={"limit": 10, "offset": 0}
    )
    assert result["count"] == 2
    assert result["data"][0]["id"] == "cam-1"
    assert result["data"][0]["name"] == "Front Door"


@pytest.mark.asyncio
async def test_get_protect_camera_success(mock_settings, mock_client):
    mock_response = {"id": "cam-1", "name": "Front Door", "model": "G4 Pro", "isRecording": True}
    mock_client.get = AsyncMock(return_value=mock_response)

    with patch("src.tools.protect_cameras.ProtectClient", return_value=mock_client):
        result = await get_protect_camera("cam-1", mock_settings)

    mock_client.authenticate.assert_awaited_once()
    mock_client.get.assert_awaited_once_with("/integration/v1/cameras/cam-1")
    assert result["id"] == "cam-1"
    assert result["model"] == "G4 Pro"


@pytest.mark.asyncio
async def test_get_protect_camera_empty_id_raises(mock_settings):
    with pytest.raises(ValidationError, match="camera_id"):
        await get_protect_camera("", mock_settings)


@pytest.mark.asyncio
async def test_list_protect_cameras_top_level_array(mock_settings, mock_client):
    mock_client.get = AsyncMock(
        return_value=[{"id": "cam-1", "name": "Front Door", "model": "G4 Pro", "isRecording": True}]
    )

    with patch("src.tools.protect_cameras.ProtectClient", return_value=mock_client):
        result = await list_protect_cameras(mock_settings)

    assert result["count"] == 1
    assert result["totalCount"] == 1
    assert len(result["data"]) == 1


@pytest.mark.asyncio
async def test_list_protect_cameras_unexpected_response_raises(mock_settings, mock_client):
    mock_client.get = AsyncMock(return_value=None)

    with patch("src.tools.protect_cameras.ProtectClient", return_value=mock_client):
        with pytest.raises(ValueError, match="Unexpected Protect inventory response type"):
            await list_protect_cameras(mock_settings)


@pytest.mark.asyncio
async def test_get_protect_camera_surfaces_antiflicker(mock_settings, mock_client):
    mock_client.get = AsyncMock(
        return_value={
            "id": "cam-1",
            "name": "Front Door",
            "videoMode": "antiFlicker",
        }
    )
    with patch("src.tools.protect_cameras.ProtectClient", return_value=mock_client):
        result = await get_protect_camera("cam-1", mock_settings)
    assert result["videoMode"] == "antiFlicker"


def _ptz_camera(**extra):
    """Minimal camera GET body _reject_if_not_ptz can validate."""
    return {"id": PTZ_CAM_ID, "name": "PTZ Cam", **extra}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "tool, kwargs, path_suffix",
    [
        (goto_protect_camera_preset, {"slot": -1}, "ptz/goto/-1"),
        (goto_protect_camera_preset, {"slot": 2}, "ptz/goto/2"),
        (start_protect_camera_patrol, {"slot": 4}, "ptz/patrol/start/4"),
        (stop_protect_camera_patrol, {}, "ptz/patrol/stop"),
    ],
)
async def test_ptz_posts_exact_url(mock_settings, mock_client, tool, kwargs, path_suffix):
    mock_client.get = AsyncMock(return_value=_ptz_camera())
    mock_client.post = AsyncMock(return_value={})

    with patch("src.tools.protect_cameras.ProtectClient", return_value=mock_client):
        result = await tool(PTZ_CAM_ID, settings=mock_settings, confirm=True, **kwargs)

    mock_client.get.assert_awaited_once_with(f"/integration/v1/cameras/{PTZ_CAM_ID}")
    full_path = f"/integration/v1/cameras/{PTZ_CAM_ID}/{path_suffix}"
    mock_client.post.assert_awaited_once_with(full_path)
    assert result["success"] is True
    assert result["camera_id"] == PTZ_CAM_ID


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "tool, kwargs",
    [
        (goto_protect_camera_preset, {"slot": 2}),
        (start_protect_camera_patrol, {"slot": 4}),
        (stop_protect_camera_patrol, {}),
    ],
)
async def test_ptz_requires_confirm(mock_settings, tool, kwargs):
    client_cls = MagicMock()
    with patch("src.tools.protect_cameras.ProtectClient", client_cls):
        with pytest.raises(ValidationError):
            await tool(PTZ_CAM_ID, settings=mock_settings, **kwargs)
    client_cls.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("dry_value", [True, "true"])
@pytest.mark.parametrize(
    "tool, kwargs",
    [
        (goto_protect_camera_preset, {"slot": 2}),
        (start_protect_camera_patrol, {"slot": 4}),
        (stop_protect_camera_patrol, {}),
    ],
)
async def test_ptz_dry_run_previews_without_client(mock_settings, tool, kwargs, dry_value):
    client_cls = MagicMock()
    with patch("src.tools.protect_cameras.ProtectClient", client_cls):
        result = await tool(PTZ_CAM_ID, settings=mock_settings, dry_run=dry_value, **kwargs)

    client_cls.assert_not_called()
    assert result["dry_run"] is True
    assert result["operation"] == tool.__name__
    assert result["camera_id"] == PTZ_CAM_ID


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "tool, slot",
    [
        (goto_protect_camera_preset, -2),
        (goto_protect_camera_preset, True),
        (start_protect_camera_patrol, 5),
        (start_protect_camera_patrol, -1),
        (start_protect_camera_patrol, True),
    ],
)
async def test_ptz_invalid_slot_raises(mock_settings, tool, slot):
    client_cls = MagicMock()
    with patch("src.tools.protect_cameras.ProtectClient", client_cls):
        with pytest.raises(ValidationError, match="slot"):
            await tool(PTZ_CAM_ID, slot, settings=mock_settings, confirm=True)
    client_cls.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_id", ["cam/../secret", ".."])
@pytest.mark.parametrize(
    "tool, kwargs",
    [
        (goto_protect_camera_preset, {"slot": 2}),
        (start_protect_camera_patrol, {"slot": 4}),
        (stop_protect_camera_patrol, {}),
    ],
)
async def test_ptz_bad_camera_id_raises(mock_settings, tool, kwargs, bad_id):
    client_cls = MagicMock()
    with patch("src.tools.protect_cameras.ProtectClient", client_cls):
        with pytest.raises(ValidationError):
            await tool(bad_id, settings=mock_settings, confirm=True, **kwargs)
    client_cls.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "tool, kwargs",
    [
        (goto_protect_camera_preset, {"slot": 2}),
        (start_protect_camera_patrol, {"slot": 4}),
        (stop_protect_camera_patrol, {}),
    ],
)
async def test_ptz_rejected_when_not_ptz_capable(mock_settings, mock_client, tool, kwargs):
    mock_client.get = AsyncMock(return_value=_ptz_camera(canPtz=False))
    mock_client.post = AsyncMock(return_value={})

    with patch("src.tools.protect_cameras.ProtectClient", return_value=mock_client):
        with pytest.raises(ValidationError, match="PTZ"):
            await tool(PTZ_CAM_ID, settings=mock_settings, confirm=True, **kwargs)

    mock_client.post.assert_not_awaited()


@pytest.mark.asyncio
async def test_ptz_posts_when_canptz_absent(mock_settings, mock_client):
    mock_client.get = AsyncMock(return_value=_ptz_camera())  # no canPtz field
    mock_client.post = AsyncMock(return_value={})

    with patch("src.tools.protect_cameras.ProtectClient", return_value=mock_client):
        result = await goto_protect_camera_preset(
            PTZ_CAM_ID, 2, settings=mock_settings, confirm=True
        )

    mock_client.post.assert_awaited_once()
    assert result["success"] is True


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "tool, kwargs",
    [
        (goto_protect_camera_preset, {"slot": 2}),
        (start_protect_camera_patrol, {"slot": 4}),
        (stop_protect_camera_patrol, {}),
    ],
)
async def test_ptz_api_error_propagates(mock_settings, mock_client, tool, kwargs):
    mock_client.get = AsyncMock(return_value=_ptz_camera())
    mock_client.post = AsyncMock(
        side_effect=APIError(
            'Protect API request failed (400): {"error":"Camera is not a type of PTZ '
            f'{PTZ_CAM_ID}","name":"BAD_REQUEST"}}'
        )
    )

    with patch("src.tools.protect_cameras.ProtectClient", return_value=mock_client):
        with pytest.raises(APIError, match="not a type of PTZ"):
            await tool(PTZ_CAM_ID, settings=mock_settings, confirm=True, **kwargs)
