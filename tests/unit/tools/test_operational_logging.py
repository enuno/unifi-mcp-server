"""Application logs must not duplicate target identifiers from tool results."""

from unittest.mock import MagicMock, patch

import pytest

from src.tools import client_management, device_control, devices
from src.utils import log_api_request

MAC = "02:11:22:33:44:55"


@pytest.mark.parametrize("mac", [MAC, "02-11-22-33-44-5F", "02%3A11%3A22%3A33%3A44%3A55"])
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
