"""Application logs must not duplicate target identifiers from tool results."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.api.protect_client import ProtectClient
from src.tools import client_management, device_control, devices
from src.utils import log_api_request
from src.webhooks.handlers import WebhookEventHandler

MAC = "02:11:22:33:44:55"


@pytest.mark.parametrize(
    "mac",
    [MAC, "02-11-22-33-44-5F", "02%3A11%3A22%3A33%3A44%3A55", "0211.2233.4455", "021122334455"],
)
@pytest.mark.parametrize("status", [200, 404])
def test_request_log_hides_mac_in_path(mac, status):
    logger = MagicMock()
    log_api_request(logger, "GET", f"/ea/sites/default/stat/stadpi/{mac}", status)
    logged = str(logger.mock_calls)
    assert mac not in logged
    assert "/ea/sites/default/stat/stadpi/<mac>" in logged


def test_request_log_keeps_other_identifiers():
    logger = MagicMock()
    url = "/integration/v1/sites/88f7af54-98f8-306a-a1c7-c9349722b1f6/devices"
    log_api_request(logger, "GET", url, 200)
    assert url in str(logger.mock_calls)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("module", "tool"),
    [
        (client_management, client_management.block_client),
        (client_management, client_management.unblock_client),
        (client_management, client_management.reconnect_client),
        (device_control, device_control.restart_device),
        (device_control, device_control.locate_device),
        (device_control, device_control.upgrade_device),
        (devices, devices.adopt_device),
    ],
)
async def test_preview_logs_action_without_target(module, tool):
    with (
        patch.object(module, "get_logger") as get_logger,
        patch.object(module, "UniFiClient"),
        # Exercise the log boundary without relying on last-octet masking.
        patch.object(module, "sanitize_log_message", side_effect=str),
        patch.object(module, "log_audit", create=True),
    ):
        preview = await tool("default", MAC, MagicMock(), dry_run=True)
    assert MAC in str(preview)
    calls = str(get_logger.return_value.info.call_args_list)
    assert "DRY RUN" in calls
    assert MAC not in calls


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "handler",
    [
        "handle_device_online",
        "handle_device_offline",
        "handle_client_connected",
        "handle_client_disconnected",
        "handle_alert_raised",
        "handle_event_occurred",
    ],
)
async def test_webhook_log_masks_mac(handler):
    data = {"mac": MAC, "message": f"{MAC} roamed", "msg": f"{MAC} roamed"}
    with patch("src.webhooks.handlers.get_logger") as get_logger:
        handlers = WebhookEventHandler(MagicMock())
        await getattr(handlers, handler)(MagicMock(site_id="default", data=data))
    logged = str(get_logger.return_value.mock_calls)
    assert MAC not in logged
    assert "**:**:**:**:**:55" in logged


@pytest.mark.asyncio
async def test_protect_request_log_masks_mac():
    client = ProtectClient.__new__(ProtectClient)
    client.logger = MagicMock()
    client.client = MagicMock(
        request=AsyncMock(return_value=MagicMock(status_code=204, content=b""))
    )
    client._build_url = MagicMock(return_value=f"https://console/v1/files/{MAC}")
    await client._request("GET", "files")
    logged = str(client.logger.mock_calls)
    assert MAC not in logged
    assert "/v1/files/<mac>" in logged
