"""Unit tests for src/tools/devices.py."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.config import APIType
from src.tools.devices import (
    adopt_device,
    execute_port_action,
    get_device_details,
    get_device_statistics,
    list_devices_by_type,
    list_pending_devices,
    search_devices,
)
from src.utils.exceptions import (
    APIError,
    AuthenticationError,
    ResourceNotFoundError,
    ValidationError,
)


@pytest.fixture
def mock_settings():
    settings = MagicMock()
    settings.log_level = "INFO"
    settings.api_type = MagicMock()
    settings.api_type.value = "cloud-ea"
    settings.base_url = "https://api.ui.com"
    settings.api_key = "test-key"
    return settings


def create_mock_client(mock_response):
    mock_client = AsyncMock()
    mock_client._site_uuid_to_name = {}
    mock_client.device_stats_cache = {}
    mock_client.get = AsyncMock(return_value=mock_response)
    mock_client.post = AsyncMock(return_value=mock_response)
    mock_client.authenticate = AsyncMock()
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=False)
    return mock_client


DEVICE_ID_1 = "507f1f77bcf86cd799439011"
DEVICE_ID_2 = "507f1f77bcf86cd799439022"
DEVICE_ID_3 = "507f1f77bcf86cd799439033"

# The integration API keys devices by UUID, not by the legacy ObjectId above.
DEVICE_UUID_1 = "b12257d4-d910-3b09-bcf9-e842229ac697"
DEVICE_UUID_2 = "c33f1a92-7e41-4a0d-9a55-1de6f0b2c841"


def make_integration_device(device_id=DEVICE_UUID_1, name="Test Device"):
    """Build a device exactly as ``/integration/v1/sites/{site}/devices`` returns it.

    Note the differences from the legacy ``/ea/`` shape in ``make_device``:
    ``macAddress`` instead of ``mac``, a string ``state``, no ``type`` key, and
    ``features`` / ``interfaces`` as objects rather than lists of strings.

    Args:
        device_id: Integration-API UUID to report as ``id``
        name: Device display name

    Returns:
        A device record in the integration API's shape
    """
    return {
        "id": device_id,
        "name": name,
        "model": "U7-Pro-Wall",
        "macAddress": "1c:6a:1b:5b:c7:85",
        "ipAddress": "192.168.1.185",
        "state": "ONLINE",
        "supported": True,
        "firmwareVersion": "8.6.11.18870",
        "firmwareUpdatable": False,
        "adoptedAt": "2025-10-04T10:00:00Z",
        "features": {"accessPoint": {}},
        "interfaces": {
            "ports": [],
            "radios": [{"frequencyGHz": 5, "channelWidthMHz": 320, "channel": 53}],
        },
    }


def make_device(
    device_id=DEVICE_ID_1, name="Test Device", device_type="uap", model="U7-Pro", state=1
):
    return {
        "_id": device_id,
        "name": name,
        "type": device_type,
        "model": model,
        "mac": "00:11:22:33:44:55",
        "ip": "192.168.2.100",
        "state": state,
        "uptime": 86400,
        "cpu": 15.5,
        "mem": 45.2,
        "tx_bytes": 1000000,
        "rx_bytes": 2000000,
        "bytes": 3000000,
        "uplink_depth": 1,
    }


def make_listed_device(
    device_id="ap-1", name="Test Device", model="U7-Pro", capability="accessPoint"
):
    """Build a device as the integration API lists it, with one capability under ``features``."""
    return {
        **make_integration_device(device_id, name),
        "model": model,
        "features": {capability: {}},
    }


class TestGetDeviceDetails:
    @pytest.mark.asyncio
    async def test_get_device_details_success(self, mock_settings):
        mock_response = {"data": [make_integration_device(DEVICE_UUID_1, "AP-Living")]}

        with patch("src.tools.devices.UniFiClient") as mock_client_class:
            mock_client_class.return_value = create_mock_client(mock_response)

            result = await get_device_details("site-1", DEVICE_UUID_1, mock_settings)

            assert result["id"] == DEVICE_UUID_1
            assert result["name"] == "AP-Living"

    @pytest.mark.asyncio
    async def test_get_device_details_list_response(self, mock_settings):
        mock_response = [make_integration_device(DEVICE_UUID_2, "Switch-Main")]

        with patch("src.tools.devices.UniFiClient") as mock_client_class:
            mock_client_class.return_value = create_mock_client(mock_response)

            result = await get_device_details("site-1", DEVICE_UUID_2, mock_settings)

            assert result["id"] == DEVICE_UUID_2
            assert result["name"] == "Switch-Main"

    @pytest.mark.asyncio
    async def test_get_device_details_parses_real_integration_payload(self, mock_settings):
        """The integration API shape must validate — see issue #108.

        It reports ``macAddress`` rather than ``mac``, a string ``state`` rather
        than the legacy integer, no ``type`` at all, and ``features`` /
        ``interfaces`` as objects rather than lists. Every one of those used to
        raise because the response was parsed with the legacy ``Device`` model.
        """
        device = make_integration_device(DEVICE_UUID_1, "2p ap 2")

        with patch("src.tools.devices.UniFiClient") as mock_client_class:
            mock_client_class.return_value = create_mock_client(device)

            result = await get_device_details("site-1", DEVICE_UUID_1, mock_settings)

        assert result["mac_address"] == "1c:6a:1b:5b:c7:85"
        assert result["state"] == "ONLINE"
        assert result["firmware_version"] == "8.6.11.18870"
        assert result["interfaces"]["radios"][0]["channel"] == 53
        assert result["features"] == {"accessPoint": {}}
        # Unmodelled keys survive via extra="allow" rather than being dropped
        assert result["adoptedAt"] == "2025-10-04T10:00:00Z"

    @pytest.mark.asyncio
    async def test_get_device_details_omits_unreported_fields(self, mock_settings):
        """Absent keys are omitted, not returned as null — same rule as #103."""
        sparse = {"id": DEVICE_UUID_1, "name": "Sparse AP"}

        with patch("src.tools.devices.UniFiClient") as mock_client_class:
            mock_client_class.return_value = create_mock_client(sparse)

            result = await get_device_details("site-1", DEVICE_UUID_1, mock_settings)

        assert result == {"id": DEVICE_UUID_1, "name": "Sparse AP"}

    @pytest.mark.asyncio
    async def test_get_device_details_accepts_legacy_id_key(self, mock_settings):
        """A legacy ``_id`` record still resolves, per the documented fallback."""
        legacy = {"_id": DEVICE_ID_1, "name": "Legacy AP", "mac": "00:11:22:33:44:55"}

        with patch("src.tools.devices.UniFiClient") as mock_client_class:
            mock_client_class.return_value = create_mock_client({"data": [legacy]})

            result = await get_device_details("site-1", DEVICE_ID_1, mock_settings)

        assert result["id"] == DEVICE_ID_1
        assert result["mac"] == "00:11:22:33:44:55"

    @pytest.mark.asyncio
    async def test_get_device_details_not_found(self, mock_settings):
        mock_response = {"data": [make_integration_device(DEVICE_UUID_1)]}

        with patch("src.tools.devices.UniFiClient") as mock_client_class:
            mock_client_class.return_value = create_mock_client(mock_response)

            with pytest.raises(ResourceNotFoundError):
                await get_device_details("site-1", DEVICE_ID_3, mock_settings)

    @pytest.mark.asyncio
    async def test_get_device_details_invalid_site_id(self, mock_settings):
        with pytest.raises(ValidationError):
            await get_device_details("", DEVICE_ID_1, mock_settings)

    @pytest.mark.asyncio
    async def test_get_device_details_invalid_device_id(self, mock_settings):
        with pytest.raises(ValidationError):
            await get_device_details("site-1", "", mock_settings)


class TestGetDeviceStatistics:
    @pytest.mark.parametrize(
        ("extra", "expected"),
        [
            ({"system-stats": {"cpu": "12.5", "mem": "61"}}, (12.5, 61)),
            ({"cpu": 0, "mem": None, "system-stats": {"cpu": 33, "mem": 0}}, (0, 0)),
            ({"system-stats": {"cpu": "n/a"}}, (None, None)),
            ({"system-stats": {"cpu": True, "mem": False}}, (None, None)),
            ({"system-stats": {"cpu": -1, "mem": "101"}}, (None, None)),
            ({"system-stats": {"cpu": "NaN", "mem": "inf"}}, (None, None)),
            ({"system-stats": None}, (None, None)),
            ({"cpu": "12.5", "mem": "100"}, (12.5, 100.0)),
            ({"cpu": True, "mem": False, "system-stats": {"cpu": 30}}, (None, None)),
            ({"cpu": -1, "mem": 101}, (None, None)),
            ({"cpu": "NaN", "mem": "inf"}, (None, None)),
            ({"cpu": [], "mem": 10**400}, (None, None)),
        ],
    )
    async def test_legacy_system_stats(self, mock_settings, extra, expected):
        mock_settings.api_type.value = "local"
        client = create_mock_client([{"_id": DEVICE_ID_1, **extra}])
        with patch("src.tools.devices.UniFiClient", return_value=client):
            result = await get_device_statistics("site-1", DEVICE_ID_1, mock_settings)

        client.get.assert_awaited_once_with("/ea/sites/site-1/devices")
        assert (result["cpu"], result["mem"]) == expected
        for key in ("cpu", "mem"):
            assert result[key] is None or isinstance(result[key], float)

    @pytest.mark.asyncio
    async def test_get_device_statistics_success(self, mock_settings):
        device = make_device(DEVICE_ID_1)
        mock_response = {"data": [device]}

        with patch("src.tools.devices.UniFiClient") as mock_client_class:
            mock_client_class.return_value = create_mock_client(mock_response)

            result = await get_device_statistics("site-1", DEVICE_ID_1, mock_settings)

            assert result["device_id"] == DEVICE_ID_1
            assert result["uptime"] == 86400
            assert result["cpu"] == 15.5
            assert result["mem"] == 45.2
            assert result["tx_bytes"] == 1000000
            assert result["rx_bytes"] == 2000000
            assert result["state"] == 1

    @pytest.mark.asyncio
    async def test_get_device_statistics_list_response(self, mock_settings):
        device = make_device(DEVICE_ID_2)
        mock_response = [device]

        with patch("src.tools.devices.UniFiClient") as mock_client_class:
            mock_client_class.return_value = create_mock_client(mock_response)

            result = await get_device_statistics("site-1", DEVICE_ID_2, mock_settings)

            assert result["device_id"] == DEVICE_ID_2

    @pytest.mark.asyncio
    async def test_get_device_statistics_by_integration_uuid(self, mock_settings):
        """The listing reports the device under its integration UUID.

        The tool used to match the legacy ObjectId only, so the UUID the
        listing handed out was refused by the tool that consumes it.
        """
        device = {
            "id": "f1364b54-bdb9-34f8-9f87-35da273426f6",
            "external_id": "f1364b54-bdb9-34f8-9f87-35da273426f6",
            "name": "Home AP",
            "mac": "aa:bb:cc:dd:ee:ff",
            "uptime": 86400,
        }
        mock_response = {"data": [device]}

        with patch("src.tools.devices.UniFiClient") as mock_client_class:
            mock_client_class.return_value = create_mock_client(mock_response)

            result = await get_device_statistics(
                "site-1", "f1364b54-bdb9-34f8-9f87-35da273426f6", mock_settings
            )

            assert result["device_id"] == "f1364b54-bdb9-34f8-9f87-35da273426f6"
            assert result["uptime"] == 86400

    @pytest.mark.asyncio
    async def test_get_device_statistics_not_found(self, mock_settings):
        mock_response = {"data": [make_device(DEVICE_ID_1)]}

        with patch("src.tools.devices.UniFiClient") as mock_client_class:
            mock_client_class.return_value = create_mock_client(mock_response)

            with pytest.raises(ResourceNotFoundError):
                await get_device_statistics("site-1", DEVICE_ID_3, mock_settings)

    @pytest.mark.asyncio
    async def test_get_device_statistics_missing_fields(self, mock_settings):
        device = {"_id": DEVICE_ID_1, "name": "Minimal", "type": "uap", "mac": "aa:bb:cc:dd:ee:ff"}
        mock_response = {"data": [device]}

        with patch("src.tools.devices.UniFiClient") as mock_client_class:
            mock_client_class.return_value = create_mock_client(mock_response)

            result = await get_device_statistics("site-1", DEVICE_ID_1, mock_settings)

            assert result["device_id"] == DEVICE_ID_1
            assert result["uptime"] == 0
            assert result["tx_bytes"] == 0
            assert result["rx_bytes"] == 0


class TestListDevicesByType:
    @pytest.fixture(autouse=True)
    def local_inventory(self, mock_settings):
        # The optional legacy ID lookup is only available on local controllers.
        mock_settings.api_type = APIType.LOCAL
        mock_settings.get_site_api_path.side_effect = (
            lambda site, path: f"/proxy/network/api/s/{site}/{path}"
        )

    @pytest.mark.asyncio
    async def test_list_devices_by_type_success(self, mock_settings):
        mock_response = {
            "data": [
                make_listed_device("ap-1", "AP-1"),
                make_listed_device("sw-1", "Switch-1", capability="switching"),
                make_listed_device("ap-2", "AP-2"),
            ]
        }

        with patch("src.tools.devices.UniFiClient") as mock_client_class:
            mock_client_class.return_value = create_mock_client(mock_response)

            result = await list_devices_by_type("site-1", "uap", mock_settings)

            assert [d["id"] for d in result] == ["ap-1", "ap-2"]

    @pytest.mark.asyncio
    async def test_list_devices_by_type_without_an_id(self, mock_settings):
        """A controller that leaves the id out of the list is answered anyway.

        Ubiquiti's specification has the id in the device overview, but a
        console on Network 10.6.109 answers the list without one, and the
        record used to fail the model's validation.
        """
        listed = make_listed_device("ap-1", "AP-1")
        listed.pop("id")
        listed["macAddress"] = "8c:30:66:9c:9b:46"

        with patch("src.tools.devices.UniFiClient") as mock_client_class:
            mock_client = create_mock_client({"data": [listed]})
            mock_client.get = AsyncMock(
                side_effect=[
                    {"data": [listed]},
                    {"data": [{"_id": DEVICE_ID_1, "mac": "8c:30:66:9c:9b:46"}]},
                ]
            )
            mock_client_class.return_value = mock_client

            result = await list_devices_by_type("site-1", "uap", mock_settings)

            assert result[0]["id"] == DEVICE_ID_1
            assert result[0]["name"] == "AP-1"

    @pytest.mark.asyncio
    async def test_list_devices_by_type_does_not_read_the_legacy_list_unless_it_must(
        self, mock_settings
    ):
        """The legacy list is only read when a record has no id."""
        with patch("src.tools.devices.UniFiClient") as mock_client_class:
            mock_client = create_mock_client({"data": [make_listed_device("ap-1")]})
            mock_client_class.return_value = mock_client

            await list_devices_by_type("site-1", "uap", mock_settings)

            mock_client.get.assert_called_once()

    @pytest.mark.asyncio
    async def test_list_devices_by_type_fills_only_the_records_that_need_it(self, mock_settings):
        """A record that already has an id keeps it."""
        with_id = make_listed_device("ap-1", "AP-1")
        without_id = make_listed_device("ap-2", "AP-2")
        without_id.pop("id")
        without_id["macAddress"] = "8c:30:66:9c:9b:46"

        with patch("src.tools.devices.UniFiClient") as mock_client_class:
            mock_client = create_mock_client({"data": [with_id, without_id]})
            mock_client.get = AsyncMock(
                side_effect=[
                    {"data": [with_id, without_id]},
                    {"data": [{"_id": DEVICE_ID_1, "mac": "8c:30:66:9c:9b:46"}]},
                ]
            )
            mock_client_class.return_value = mock_client

            result = await list_devices_by_type("site-1", "uap", mock_settings)

            assert [d["id"] for d in result] == ["ap-1", DEVICE_ID_1]

    @pytest.mark.asyncio
    async def test_list_devices_by_type_keeps_a_record_the_legacy_list_does_not_match(
        self, mock_settings
    ):
        """A device the legacy list does not know is still returned."""
        listed = make_listed_device("ap-1", "AP-1")
        listed.pop("id")
        listed["macAddress"] = "8c:30:66:9c:9b:46"

        with patch("src.tools.devices.UniFiClient") as mock_client_class:
            mock_client = create_mock_client({"data": [listed]})
            mock_client.get = AsyncMock(
                side_effect=[
                    {"data": [listed]},
                    {"data": [{"_id": DEVICE_ID_2, "mac": "00:11:22:33:44:55"}]},
                ]
            )
            mock_client_class.return_value = mock_client

            result = await list_devices_by_type("site-1", "uap", mock_settings)

            assert result[0]["name"] == "AP-1"
            assert "id" not in result[0]

    @pytest.mark.asyncio
    async def test_list_devices_by_type_skips_junk_in_the_legacy_list(self, mock_settings):
        """A legacy list that is not made of records is tolerated."""
        listed = make_listed_device("ap-1", "AP-1")
        listed.pop("id")
        listed["macAddress"] = "8c:30:66:9c:9b:46"

        with patch("src.tools.devices.UniFiClient") as mock_client_class:
            mock_client = create_mock_client({"data": [listed]})
            mock_client.get = AsyncMock(
                side_effect=[
                    {"data": [listed]},
                    {"data": ["junk", {"mac": "8c:30:66:9c:9b:46"}]},
                ]
            )
            mock_client_class.return_value = mock_client

            result = await list_devices_by_type("site-1", "uap", mock_settings)

            assert result[0]["name"] == "AP-1"
            assert "id" not in result[0]

    @pytest.mark.asyncio
    async def test_list_devices_by_type_survives_a_legacy_list_that_cannot_be_read(
        self, mock_settings
    ):
        """A record with no id and no legacy list is still returned."""
        listed = make_listed_device("ap-1")
        listed.pop("id")

        with patch("src.tools.devices.UniFiClient") as mock_client_class:
            mock_client = create_mock_client({"data": [listed]})
            mock_client.get = AsyncMock(
                side_effect=[
                    {"data": [listed]},
                    APIError("stat/device is not readable"),
                ]
            )
            mock_client_class.return_value = mock_client

            result = await list_devices_by_type("site-1", "uap", mock_settings)

            assert result[0]["name"] == "Test Device"
            assert "id" not in result[0]

    @pytest.mark.asyncio
    async def test_list_devices_by_type_survives_a_legacy_list_that_refuses_the_key(
        self, mock_settings
    ):
        """The enrichment is optional: a 401 on it must not fail the call.

        AuthenticationError is not an APIError subclass, and a controller
        may answer the legacy route with 401/403 while the integration
        API works fine.
        """
        listed = make_listed_device("ap-1")
        listed.pop("id")

        with patch("src.tools.devices.UniFiClient") as mock_client_class:
            mock_client = create_mock_client({"data": [listed]})
            mock_client.get = AsyncMock(
                side_effect=[
                    {"data": [listed]},
                    AuthenticationError("stat/device refused the API key"),
                ]
            )
            mock_client_class.return_value = mock_client

            result = await list_devices_by_type("site-1", "uap", mock_settings)

            assert result[0]["name"] == "Test Device"
            assert "id" not in result[0]

    @pytest.mark.asyncio
    async def test_get_device_details_by_mac_survives_a_refused_legacy_list(self, mock_settings):
        """A MAC lookup must not need the legacy list to succeed."""
        listed = make_listed_device("ap-1", "AP-1")
        listed.pop("id")
        listed["macAddress"] = "aa:bb:cc:dd:ee:ff"

        with patch("src.tools.devices.UniFiClient") as mock_client_class:
            mock_client = create_mock_client({"data": [listed]})
            mock_client.get = AsyncMock(
                side_effect=[
                    {"data": [listed]},
                    AuthenticationError("stat/device refused the API key"),
                ]
            )
            mock_client_class.return_value = mock_client

            result = await get_device_details("site-1", "aa:bb:cc:dd:ee:ff", mock_settings)

            assert result["name"] == "AP-1"

    @pytest.mark.asyncio
    async def test_list_devices_by_type_case_insensitive(self, mock_settings):
        mock_response = {"data": [make_listed_device("ap-1")]}

        with patch("src.tools.devices.UniFiClient") as mock_client_class:
            mock_client_class.return_value = create_mock_client(mock_response)

            result = await list_devices_by_type("site-1", "UAP", mock_settings)

            assert len(result) == 1

    @pytest.mark.asyncio
    async def test_list_devices_by_type_match_model(self, mock_settings):
        mock_response = {
            "data": [make_listed_device("sw-1", model="USW-Pro-24", capability="switching")]
        }

        with patch("src.tools.devices.UniFiClient") as mock_client_class:
            mock_client_class.return_value = create_mock_client(mock_response)

            result = await list_devices_by_type("site-1", "pro", mock_settings)

            assert len(result) == 1

    @pytest.mark.asyncio
    async def test_list_devices_by_type_with_pagination(self, mock_settings):
        mock_response = {"data": [make_listed_device(f"ap-{i}") for i in range(10)]}

        with patch("src.tools.devices.UniFiClient") as mock_client_class:
            mock_client_class.return_value = create_mock_client(mock_response)

            result = await list_devices_by_type("site-1", "uap", mock_settings, limit=3, offset=2)

            assert len(result) == 3

    @pytest.mark.asyncio
    async def test_list_devices_by_type_empty(self, mock_settings):
        mock_response = {"data": [make_listed_device("sw-1", capability="switching")]}

        with patch("src.tools.devices.UniFiClient") as mock_client_class:
            mock_client_class.return_value = create_mock_client(mock_response)

            result = await list_devices_by_type("site-1", "uap", mock_settings)

            assert result == []

    @pytest.mark.asyncio
    async def test_list_devices_by_type_reads_the_integration_api(self, mock_settings):
        """Issue #187: use the integration API, local mode rejects keys on the legacy route."""
        mock_settings.get_integration_path.side_effect = (
            lambda endpoint: f"/proxy/network/integration/v1/{endpoint}"
        )
        access_point = make_integration_device(DEVICE_UUID_1, "AP-Living")
        switch = {
            **make_integration_device(DEVICE_UUID_2, "Switch-Main"),
            "model": "USW-Pro-24",
            "features": {"switching": {}},
        }

        with patch("src.tools.devices.UniFiClient") as mock_client_class:
            mock_client = create_mock_client({"data": [access_point, switch]})
            mock_client.resolve_site_id = AsyncMock(return_value="resolved-site")
            mock_client_class.return_value = mock_client

            result = await list_devices_by_type("default", "uap", mock_settings)

        mock_client.get.assert_called_once_with(
            "/proxy/network/integration/v1/sites/resolved-site/devices",
            params={"offset": 0, "limit": 100},
        )
        assert [d["id"] for d in result] == [DEVICE_UUID_1]
        assert result[0]["mac_address"] == "1c:6a:1b:5b:c7:85"

    @pytest.mark.asyncio
    async def test_list_devices_by_type_accepts_feature_name_lists(self, mock_settings):
        """The list endpoint may send capability names instead of feature objects (issue #170)."""
        access_point = {**make_integration_device(DEVICE_UUID_1, "AP"), "features": ["accessPoint"]}
        switch = {**make_integration_device(DEVICE_UUID_2, "Switch"), "features": ["switching"]}

        with patch("src.tools.devices.UniFiClient") as mock_client_class:
            mock_client_class.return_value = create_mock_client({"data": [access_point, switch]})

            result = await list_devices_by_type("site-1", "usw", mock_settings)

        assert [d["id"] for d in result] == [DEVICE_UUID_2]

    @pytest.mark.asyncio
    async def test_list_devices_by_type_reads_every_integration_page(self, mock_settings):
        """The integration API pages 100 devices at a time, so a site can span several pages."""

        def access_point(index):
            return make_integration_device(f"00000000-0000-4000-8000-{index:012d}", f"AP-{index}")

        pages = [
            {"data": [access_point(i) for i in range(100)]},
            {"data": [access_point(i) for i in range(100, 120)]},
        ]

        with patch("src.tools.devices.UniFiClient") as mock_client_class:
            mock_client = create_mock_client(None)
            mock_client.get = AsyncMock(side_effect=pages)
            mock_client_class.return_value = mock_client

            result = await list_devices_by_type("site-1", "uap", mock_settings, limit=200)

        assert len(result) == 120
        assert [c.kwargs["params"] for c in mock_client.get.call_args_list] == [
            {"offset": 0, "limit": 100},
            {"offset": 100, "limit": 100},
        ]


class TestSearchDevices:
    @pytest.mark.asyncio
    async def test_search_devices_by_name(self, mock_settings):
        mock_response = {
            "data": [
                make_listed_device("ap-1", "Office AP"),
                make_listed_device("ap-2", "Living Room AP"),
            ]
        }

        with patch("src.tools.devices.UniFiClient") as mock_client_class:
            mock_client_class.return_value = create_mock_client(mock_response)

            result = await search_devices("site-1", "office", mock_settings)

            assert len(result) == 1
            assert result[0]["name"] == "Office AP"

    @pytest.mark.asyncio
    async def test_search_devices_by_mac(self, mock_settings):
        device = make_listed_device("ap-1")
        device["macAddress"] = "aa:bb:cc:dd:ee:ff"
        mock_response = {"data": [device]}

        with patch("src.tools.devices.UniFiClient") as mock_client_class:
            mock_client_class.return_value = create_mock_client(mock_response)

            result = await search_devices("site-1", "aa:bb", mock_settings)

            assert len(result) == 1

    @pytest.mark.asyncio
    async def test_search_devices_by_ip(self, mock_settings):
        device = make_listed_device("ap-1")
        device["ipAddress"] = "192.168.10.50"
        mock_response = {"data": [device]}

        with patch("src.tools.devices.UniFiClient") as mock_client_class:
            mock_client_class.return_value = create_mock_client(mock_response)

            result = await search_devices("site-1", "192.168.10", mock_settings)

            assert len(result) == 1

    @pytest.mark.asyncio
    async def test_search_devices_by_model(self, mock_settings):
        mock_response = {
            "data": [
                make_listed_device("ap-1", model="U7-Pro"),
                make_listed_device("sw-1", model="USW-Lite", capability="switching"),
            ]
        }

        with patch("src.tools.devices.UniFiClient") as mock_client_class:
            mock_client_class.return_value = create_mock_client(mock_response)

            result = await search_devices("site-1", "u7", mock_settings)

            assert len(result) == 1
            assert result[0]["model"] == "U7-Pro"

    @pytest.mark.asyncio
    async def test_search_devices_with_pagination(self, mock_settings):
        mock_response = {"data": [make_listed_device(f"ap-{i}", f"AP-{i}") for i in range(10)]}

        with patch("src.tools.devices.UniFiClient") as mock_client_class:
            mock_client_class.return_value = create_mock_client(mock_response)

            result = await search_devices("site-1", "ap", mock_settings, limit=5)

            assert len(result) == 5

    @pytest.mark.asyncio
    async def test_search_devices_no_match(self, mock_settings):
        mock_response = {"data": [make_listed_device("ap-1", "Office AP")]}

        with patch("src.tools.devices.UniFiClient") as mock_client_class:
            mock_client_class.return_value = create_mock_client(mock_response)

            result = await search_devices("site-1", "nonexistent", mock_settings)

            assert result == []

    @pytest.mark.asyncio
    async def test_search_devices_list_response(self, mock_settings):
        mock_response = [make_listed_device("ap-1", "Test AP")]

        with patch("src.tools.devices.UniFiClient") as mock_client_class:
            mock_client_class.return_value = create_mock_client(mock_response)

            result = await search_devices("site-1", "test", mock_settings)

            assert len(result) == 1

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("query", "expected_id"),
        [
            ("living", DEVICE_UUID_1),
            ("aa:bb:cc", DEVICE_UUID_2),
            ("192.168.1.20", DEVICE_UUID_2),
        ],
    )
    async def test_search_devices_reads_the_integration_api(
        self, mock_settings, query, expected_id
    ):
        """Issue #187: use the integration API and match its macAddress / ipAddress keys."""
        mock_settings.get_integration_path.side_effect = (
            lambda endpoint: f"/proxy/network/integration/v1/{endpoint}"
        )
        switch = {
            **make_integration_device(DEVICE_UUID_2, "Switch-Main"),
            "macAddress": "aa:bb:cc:00:11:22",
            "ipAddress": "192.168.1.20",
        }
        devices = [make_integration_device(DEVICE_UUID_1, "AP-Living"), switch]

        with patch("src.tools.devices.UniFiClient") as mock_client_class:
            mock_client = create_mock_client({"data": devices})
            mock_client.resolve_site_id = AsyncMock(return_value="resolved-site")
            mock_client_class.return_value = mock_client

            result = await search_devices("default", query, mock_settings)

        mock_client.get.assert_called_once_with(
            "/proxy/network/integration/v1/sites/resolved-site/devices",
            params={"offset": 0, "limit": 100},
        )
        assert [d["id"] for d in result] == [expected_id]

    @pytest.mark.asyncio
    async def test_search_devices_ignores_null_fields(self, mock_settings):
        """A device that reports null for its name or model must not break the search."""
        device = {"id": DEVICE_UUID_1, "name": None, "model": None, "macAddress": None}

        with patch("src.tools.devices.UniFiClient") as mock_client_class:
            mock_client_class.return_value = create_mock_client({"data": [device]})

            result = await search_devices("site-1", "ap", mock_settings)

        assert result == []


class TestListPendingDevices:
    """Pending devices come from the legacy stat route (see #101).

    The Integration v1 API has no /devices/pending: the path matches
    /devices/{deviceId} and 400s. Unadopted devices only appear on
    ``stat/device``, flagged ``adopted: false``.
    """

    @pytest.mark.asyncio
    async def test_list_pending_devices_success(self, mock_settings):
        mock_response = {
            "data": [
                {**make_device("pending-1", "New AP"), "adopted": False},
                {**make_device("adopted-1", "Existing AP"), "adopted": True},
                {**make_device("pending-2", "New Switch"), "adopted": False},
            ]
        }

        with patch("src.tools.devices.UniFiClient") as mock_client_class:
            mock_client = create_mock_client(mock_response)
            mock_client_class.return_value = mock_client

            result = await list_pending_devices("site-1", mock_settings)

            assert len(result) == 2
            assert {d["name"] for d in result} == {"New AP", "New Switch"}
            called_url = mock_client.get.call_args[0][0]
            assert called_url == "/ea/sites/site-1/stat/device"

    @pytest.mark.asyncio
    async def test_list_pending_device_without_id(self, mock_settings):
        """An unadopted device has no controller ``_id`` yet; it is keyed by MAC.

        Seen on a UDM Pro running Network 5.1.33: with one device pending
        adoption, the tool failed with ``1 validation error for Device: _id
        Field required``.
        """
        pending = {
            "mac": "74:83:c2:aa:bb:cc",
            "model": "U7PG2",
            "type": "uap",
            "ip": "192.168.2.57",
            "state": 1,
            "adopted": False,
            "version": "6.6.77.15402",
        }
        mock_response = {"data": [pending, {**make_device("adopted-1"), "adopted": True}]}

        with patch("src.tools.devices.UniFiClient") as mock_client_class:
            mock_client_class.return_value = create_mock_client(mock_response)

            result = await list_pending_devices("site-1", mock_settings)

        assert len(result) == 1
        assert result[0]["mac"] == "74:83:c2:aa:bb:cc"
        assert result[0]["id"] is None
        assert result[0]["adopted"] is False

    @pytest.mark.asyncio
    async def test_list_pending_devices_all_adopted(self, mock_settings):
        """A site with every device adopted has nothing pending."""
        mock_response = {"data": [{**make_device(), "adopted": True}]}

        with patch("src.tools.devices.UniFiClient") as mock_client_class:
            mock_client_class.return_value = create_mock_client(mock_response)

            result = await list_pending_devices("site-1", mock_settings)

            assert result == []

    @pytest.mark.asyncio
    async def test_list_pending_devices_empty(self, mock_settings):
        mock_response = {"data": []}

        with patch("src.tools.devices.UniFiClient") as mock_client_class:
            mock_client_class.return_value = create_mock_client(mock_response)

            result = await list_pending_devices("site-1", mock_settings)

            assert result == []

    @pytest.mark.asyncio
    async def test_list_pending_devices_with_pagination(self, mock_settings):
        """Pagination is applied client-side, after the adopted filter."""
        mock_response = {
            "data": [
                {**make_device(f"pending-{i}", f"Device {i}"), "adopted": False}
                for i in range(1, 4)
            ]
        }

        with patch("src.tools.devices.UniFiClient") as mock_client_class:
            mock_client = create_mock_client(mock_response)
            mock_client_class.return_value = mock_client

            result = await list_pending_devices("site-1", mock_settings, limit=1, offset=1)

            assert len(result) == 1
            assert result[0]["name"] == "Device 2"


class TestAdoptDevice:
    @pytest.mark.asyncio
    async def test_adopt_device_success(self, mock_settings):
        mock_response = {"data": {"macAddress": "00:11:22:33:44:55", "state": "ADOPTING"}}

        with patch("src.tools.devices.UniFiClient") as mock_client_class:
            with patch("src.tools.devices.audit_action", new_callable=AsyncMock) as mock_audit:
                mock_client = create_mock_client(mock_response)
                mock_client_class.return_value = mock_client

                result = await adopt_device(
                    "site-1", "00:11:22:33:44:55", mock_settings, confirm=True
                )

                assert result["success"] is True
                call_args = mock_client.post.call_args
                assert call_args[0][0] == "/integration/v1/sites/site-1/devices"
                assert call_args[1]["json_data"] == {
                    "macAddress": "00:11:22:33:44:55",
                    "ignoreDeviceLimit": False,
                }
                mock_audit.assert_called_once()

    @pytest.mark.asyncio
    async def test_adopt_device_dry_run(self, mock_settings):
        with patch("src.tools.devices.UniFiClient") as mock_client_class:
            mock_client = create_mock_client({})
            mock_client_class.return_value = mock_client

            result = await adopt_device(
                "site-1", "00:11:22:33:44:55", mock_settings, confirm=True, dry_run=True
            )

            assert result["dry_run"] is True
            assert result["mac"] == "00:11:22:33:44:55"
            assert result["payload"] == {
                "macAddress": "00:11:22:33:44:55",
                "ignoreDeviceLimit": False,
            }
            mock_client.post.assert_not_called()

    @pytest.mark.asyncio
    async def test_adopt_device_no_confirm(self, mock_settings):
        with pytest.raises(ValidationError, match="requires confirmation"):
            await adopt_device("site-1", DEVICE_ID_1, mock_settings)

    @pytest.mark.asyncio
    async def test_adopt_device_ignore_device_limit(self, mock_settings):
        mock_response = {"data": {"macAddress": "00:11:22:33:44:55"}}

        with patch("src.tools.devices.UniFiClient") as mock_client_class:
            with patch("src.tools.devices.audit_action", new_callable=AsyncMock):
                mock_client = create_mock_client(mock_response)
                mock_client_class.return_value = mock_client

                await adopt_device(
                    "site-1",
                    "00:11:22:33:44:55",
                    mock_settings,
                    ignore_device_limit=True,
                    confirm=True,
                )

                call_args = mock_client.post.call_args
                assert call_args[1]["json_data"]["ignoreDeviceLimit"] is True

    @pytest.mark.asyncio
    async def test_adopt_device_invalid_mac(self, mock_settings):
        with pytest.raises(ValidationError, match="MAC"):
            await adopt_device("site-1", "not-a-mac", mock_settings, confirm=True)


class TestExecutePortAction:
    @pytest.mark.asyncio
    async def test_execute_port_action_success(self, mock_settings):
        mock_response = {"data": {"status": "ok"}}

        with patch("src.tools.devices.UniFiClient") as mock_client_class:
            with patch("src.tools.devices.audit_action", new_callable=AsyncMock) as mock_audit:
                mock_client = create_mock_client(mock_response)
                mock_client_class.return_value = mock_client

                result = await execute_port_action(
                    "site-1", DEVICE_ID_1, 1, "power-cycle", mock_settings, confirm=True
                )

                assert result["success"] is True
                assert result["action"] == "POWER_CYCLE"
                assert result["port_idx"] == 1
                call_args = mock_client.post.call_args
                assert call_args[0][0] == (
                    f"/integration/v1/sites/site-1/devices/{DEVICE_ID_1}"
                    "/interfaces/ports/1/actions"
                )
                assert call_args[1]["json_data"] == {"action": "POWER_CYCLE"}
                mock_audit.assert_called_once()

    @pytest.mark.asyncio
    async def test_execute_port_action_dry_run(self, mock_settings):
        with patch("src.tools.devices.UniFiClient") as mock_client_class:
            mock_client = create_mock_client({})
            mock_client_class.return_value = mock_client

            result = await execute_port_action(
                "site-1", DEVICE_ID_1, 2, "power_cycle", mock_settings, confirm=True, dry_run=True
            )

            assert result["dry_run"] is True
            assert result["port_idx"] == 2
            assert result["payload"] == {"action": "POWER_CYCLE"}
            mock_client.post.assert_not_called()

    @pytest.mark.asyncio
    async def test_execute_port_action_no_confirm(self, mock_settings):
        with pytest.raises(ValidationError, match="requires confirmation"):
            await execute_port_action("site-1", DEVICE_ID_1, 1, "enable", mock_settings)

    @pytest.mark.asyncio
    async def test_execute_port_action_unsupported_action(self, mock_settings):
        with pytest.raises(ValidationError, match="unsupported port action"):
            await execute_port_action(
                "site-1", DEVICE_ID_1, 1, "disable", mock_settings, confirm=True
            )

    @pytest.mark.asyncio
    async def test_execute_port_action_params_ignored(self, mock_settings):
        """params is deprecated and never sent (no spec carrier)."""
        mock_response = {"data": {"status": "ok"}}

        with patch("src.tools.devices.UniFiClient") as mock_client_class:
            with patch("src.tools.devices.audit_action", new_callable=AsyncMock):
                mock_client = create_mock_client(mock_response)
                mock_client_class.return_value = mock_client

                await execute_port_action(
                    "site-1",
                    DEVICE_ID_1,
                    3,
                    "POWER_CYCLE",
                    mock_settings,
                    params={"delay": 5},
                    confirm=True,
                )

                json_data = mock_client.post.call_args[1]["json_data"]
                assert json_data == {"action": "POWER_CYCLE"}
                assert "params" not in json_data


class TestGetDeviceDetailsIdentifierResolution:
    """Issue #183: get_device_details must resolve all three UniFi ID spaces.

    The integration API only keys device records by UUID, so callers passing
    a legacy ``_id`` (or a MAC) got "device not found" for devices that
    existed. UUID, ObjectId, and MAC inputs must all resolve.
    """

    @pytest.mark.asyncio
    async def test_mac_input_resolves_via_mac_address(self, mock_settings):
        device = make_integration_device(DEVICE_UUID_1, "AP-Living")

        with patch("src.tools.devices.UniFiClient") as mock_client_class:
            client = create_mock_client({"data": [device]})
            mock_client_class.return_value = client

            result = await get_device_details("site-1", "1C:6A:1B:5B:C7:85", mock_settings)

        assert result["id"] == DEVICE_UUID_1
        # MAC input must skip both the detail route and the legacy ObjectId
        # mapping — a single integration-list call is the whole conversation.
        assert len(client.get.call_args_list) == 1

    @pytest.mark.asyncio
    async def test_objectid_input_resolves_via_legacy_mapping(self, mock_settings):
        from src.utils import APIError

        legacy_id = "689d9f9ef4061b1ea839a6ec"
        device = make_integration_device(DEVICE_UUID_1, "Gateway")

        async def fake_get(endpoint, **kwargs):
            # Integration endpoints come through as MagicMock on the mocked
            # settings — only the legacy f-string path is a real string.
            endpoint = str(endpoint)
            if endpoint.startswith("/ea/sites/"):
                return {"data": [{"_id": legacy_id, "mac": "1c:6a:1b:5b:c7:85"}]}
            if endpoint.rstrip("/").endswith(f"devices/{legacy_id}"):
                raise APIError("not found", status_code=400)
            return {"data": [device]}

        with patch("src.tools.devices.UniFiClient") as mock_client_class:
            client = create_mock_client({})
            client.get = AsyncMock(side_effect=fake_get)
            mock_client_class.return_value = client

            result = await get_device_details("site-1", legacy_id, mock_settings)

        assert result["id"] == DEVICE_UUID_1
        assert result["name"] == "Gateway"

    @pytest.mark.asyncio
    async def test_invalid_identifier_raises(self, mock_settings):
        from src.utils import ValidationError

        with pytest.raises(ValidationError):
            await get_device_details("site-1", "not-a-real-id", mock_settings)

    @pytest.mark.asyncio
    async def test_unknown_mac_raises_not_found(self, mock_settings):
        from src.utils import ResourceNotFoundError

        device = make_integration_device(DEVICE_UUID_1, "AP-Living")

        with patch("src.tools.devices.UniFiClient") as mock_client_class:
            mock_client_class.return_value = create_mock_client({"data": [device]})

            with pytest.raises(ResourceNotFoundError):
                await get_device_details("site-1", "aa:bb:cc:dd:ee:ff", mock_settings)
