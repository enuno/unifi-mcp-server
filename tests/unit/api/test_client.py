"""Unit tests for UniFi API client."""

import asyncio
from types import MethodType
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from src.api.client import RateLimiter, UniFiClient
from src.config import APIType, Settings
from src.utils.exceptions import (
    APIError,
    AuthenticationError,
    NetworkError,
    RateLimitError,
    ResourceNotFoundError,
    ValidationError,
)


@pytest.fixture
def mock_settings():
    settings = MagicMock()
    settings.log_level = "INFO"
    settings.api_type = APIType.CLOUD_EA
    settings.base_url = "https://api.ui.com"
    settings.api_key = "test-api-key"
    settings.request_timeout = 30.0
    settings.verify_ssl = True
    settings.rate_limit_requests = 100
    settings.rate_limit_period = 60
    settings.max_retries = 3
    settings.retry_backoff_factor = 2
    settings.retry_total_timeout = 60
    settings.log_api_requests = True
    settings.default_site = "default"
    settings.get_headers = MagicMock(return_value={"X-API-Key": "test-api-key"})
    return settings


@pytest.fixture
def mock_settings_local():
    settings = MagicMock()
    settings.log_level = "INFO"
    settings.api_type = APIType.LOCAL
    settings.base_url = "https://192.168.2.1"
    settings.api_key = "test-api-key"
    settings.request_timeout = 30.0
    settings.verify_ssl = False
    settings.rate_limit_requests = 100
    settings.rate_limit_period = 60
    settings.max_retries = 3
    settings.retry_backoff_factor = 2
    settings.retry_total_timeout = 60
    settings.log_api_requests = True
    settings.default_site = "default"
    settings.get_headers = MagicMock(return_value={"X-API-Key": "test-api-key"})
    return settings


class TestRateLimiter:
    @pytest.mark.asyncio
    async def test_acquire_within_limit(self):
        limiter = RateLimiter(requests_per_period=10, period_seconds=60)

        for _ in range(5):
            await limiter.acquire()

        assert limiter.tokens >= 4

    @pytest.mark.asyncio
    async def test_acquire_depletes_tokens(self):
        limiter = RateLimiter(requests_per_period=5, period_seconds=60)
        initial_tokens = limiter.tokens

        await limiter.acquire()
        assert limiter.tokens < initial_tokens

        await limiter.acquire()
        assert limiter.tokens < initial_tokens - 1

    @pytest.mark.asyncio
    async def test_acquire_waits_when_exhausted(self):
        limiter = RateLimiter(requests_per_period=100, period_seconds=1)
        limiter.tokens = 0.0

        start = asyncio.get_event_loop().time()
        await limiter.acquire()
        duration = asyncio.get_event_loop().time() - start

        assert duration >= 0.001


class TestUniFiClientInit:
    @pytest.mark.asyncio
    async def test_client_init(self, mock_settings):
        client = UniFiClient(mock_settings)

        assert client.settings == mock_settings
        assert client._authenticated is False
        assert client._site_id_cache == {}
        await client.close()

    @pytest.mark.asyncio
    async def test_client_context_manager(self, mock_settings):
        async with UniFiClient(mock_settings) as client:
            assert client is not None
            assert isinstance(client, UniFiClient)

    @pytest.mark.asyncio
    async def test_is_authenticated_property(self, mock_settings):
        client = UniFiClient(mock_settings)

        assert client.is_authenticated is False
        client._authenticated = True
        assert client.is_authenticated is True

        await client.close()


class TestUniFiClientEndpointTranslation:
    @pytest.mark.asyncio
    async def test_translate_cloud_ea_unchanged(self, mock_settings):
        client = UniFiClient(mock_settings)

        result = client._translate_endpoint("/ea/sites")
        assert result == "/ea/sites"

        result = client._translate_endpoint("/ea/sites/default/devices")
        assert result == "/ea/sites/default/devices"

        await client.close()

    @pytest.mark.asyncio
    async def test_translate_cloud_v1_unchanged(self, mock_settings):
        mock_settings.api_type = APIType.CLOUD_V1
        client = UniFiClient(mock_settings)

        result = client._translate_endpoint("/v1/hosts")
        assert result == "/v1/hosts"

        await client.close()

    @pytest.mark.asyncio
    async def test_translate_local_sites(self, mock_settings_local):
        client = UniFiClient(mock_settings_local)

        result = client._translate_endpoint("/ea/sites")
        assert result == "/proxy/network/integration/v1/sites"

        await client.close()

    @pytest.mark.asyncio
    async def test_translate_local_devices(self, mock_settings_local):
        client = UniFiClient(mock_settings_local)

        result = client._translate_endpoint("/ea/sites/default/devices")
        assert result == "/proxy/network/api/s/default/stat/device"

        await client.close()

    @pytest.mark.asyncio
    async def test_translate_local_with_uuid_mapping(self, mock_settings_local):
        client = UniFiClient(mock_settings_local)
        client._site_uuid_to_name = {"abc-123-uuid": "default"}

        result = client._translate_endpoint("/ea/sites/abc-123-uuid/devices")
        assert result == "/proxy/network/api/s/default/stat/device"

        await client.close()

    @pytest.mark.asyncio
    async def test_translate_local_uuid_networkconf_item(self, mock_settings_local):
        """A site UUID with a networkconf item path maps to the site name (site_vpn)."""
        client = UniFiClient(mock_settings_local)
        client._site_uuid_to_name = {"abc-123-uuid": "default"}

        result = client._translate_endpoint("/ea/sites/abc-123-uuid/rest/networkconf/vpn-1")
        assert result == "/proxy/network/api/s/default/rest/networkconf/vpn-1"

        await client.close()

    @pytest.mark.asyncio
    async def test_translate_local_site_detail(self, mock_settings_local):
        client = UniFiClient(mock_settings_local)

        result = client._translate_endpoint("/ea/sites/default")
        assert result == "/proxy/network/api/s/default/self"

        await client.close()

    @pytest.mark.asyncio
    async def test_translate_v2_uuid_to_site_name(self, mock_settings_local):
        """The v2 API rejects UUIDs, so they must be mapped to the short name."""
        client = UniFiClient(mock_settings_local)
        client._site_uuid_to_name = {"abc-123-uuid": "default"}

        result = client._translate_endpoint("/proxy/network/v2/api/site/abc-123-uuid/traffic-flows")
        assert result == "/proxy/network/v2/api/site/default/traffic-flows"

        await client.close()

    @pytest.mark.asyncio
    async def test_translate_v2_nested_path_is_preserved(self, mock_settings_local):
        """Everything after the site segment must survive the rewrite intact."""
        client = UniFiClient(mock_settings_local)
        client._site_uuid_to_name = {"abc-123-uuid": "default"}

        result = client._translate_endpoint(
            "/proxy/network/v2/api/site/abc-123-uuid/firewall-policies/pol-1"
        )
        assert result == "/proxy/network/v2/api/site/default/firewall-policies/pol-1"

        await client.close()

    @pytest.mark.asyncio
    async def test_translate_v2_short_name_is_idempotent(self, mock_settings_local):
        """Callers that already normalize must not be broken by the rewrite."""
        client = UniFiClient(mock_settings_local)
        client._site_uuid_to_name = {"abc-123-uuid": "default"}

        result = client._translate_endpoint("/proxy/network/v2/api/site/default/traffic-flows")
        assert result == "/proxy/network/v2/api/site/default/traffic-flows"

        await client.close()

    @pytest.mark.asyncio
    async def test_translate_v2_unknown_site_passes_through(self, mock_settings_local):
        """An unmapped id is left alone so the API can report the real error."""
        client = UniFiClient(mock_settings_local)
        client._site_uuid_to_name = {}

        result = client._translate_endpoint(
            "/proxy/network/v2/api/site/unmapped-uuid/traffic-flows"
        )
        assert result == "/proxy/network/v2/api/site/unmapped-uuid/traffic-flows"

        await client.close()

    @pytest.mark.asyncio
    async def test_translate_integration_unknown_site_passes_through(self, mock_settings_local):
        """An unmapped integration site id is left alone for the API to reject."""
        client = UniFiClient(mock_settings_local)
        client._site_name_to_uuid = {}

        result = client._translate_endpoint(
            "/proxy/network/integration/v1/sites/abc-123-uuid/devices"
        )
        assert result == "/proxy/network/integration/v1/sites/abc-123-uuid/devices"

        await client.close()

    @pytest.mark.asyncio
    async def test_translate_integration_site_name_to_uuid(self, mock_settings_local):
        """The Integration API rejects short names, so they map to the UUID."""
        client = UniFiClient(mock_settings_local)
        client._site_name_to_uuid = {"default": "abc-123-uuid"}

        result = client._translate_endpoint("/integration/v1/sites/default/wans")
        assert result == "/proxy/network/integration/v1/sites/abc-123-uuid/wans"

        await client.close()

    @pytest.mark.asyncio
    async def test_translate_integration_site_name_when_already_prefixed(self, mock_settings_local):
        """A path that already carries /proxy/network must not gain a second one."""
        client = UniFiClient(mock_settings_local)
        client._site_name_to_uuid = {"default": "abc-123-uuid"}

        result = client._translate_endpoint("/proxy/network/integration/v1/sites/default/wans")
        assert result == "/proxy/network/integration/v1/sites/abc-123-uuid/wans"

        await client.close()

    @pytest.mark.asyncio
    async def test_translate_integration_nested_path_is_preserved(self, mock_settings_local):
        """Everything after the site segment must survive the rewrite intact."""
        client = UniFiClient(mock_settings_local)
        client._site_name_to_uuid = {"default": "abc-123-uuid"}

        result = client._translate_endpoint(
            "/integration/v1/sites/default/devices/dev-1/statistics"
        )
        assert result == "/proxy/network/integration/v1/sites/abc-123-uuid/devices/dev-1/statistics"

        await client.close()

    @pytest.mark.asyncio
    async def test_translate_integration_uuid_is_idempotent(self, mock_settings_local):
        """Callers that already hold the UUID must not be broken by the rewrite."""
        client = UniFiClient(mock_settings_local)
        client._site_name_to_uuid = {"default": "abc-123-uuid"}

        result = client._translate_endpoint("/integration/v1/sites/abc-123-uuid/wans")
        assert result == "/proxy/network/integration/v1/sites/abc-123-uuid/wans"

        await client.close()

    @pytest.mark.asyncio
    async def test_translate_integration_sites_root_unchanged(self, mock_settings_local):
        """The site listing itself has no site segment to translate."""
        client = UniFiClient(mock_settings_local)
        client._site_name_to_uuid = {"default": "abc-123-uuid"}

        result = client._translate_endpoint("/integration/v1/sites")
        assert result == "/proxy/network/integration/v1/sites"

        await client.close()


class TestUniFiClientAuthentication:
    @pytest.mark.asyncio
    async def test_authenticate_success_list_response(self, mock_settings):
        client = UniFiClient(mock_settings)

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.text = '[{"id": "site1"}]'
        mock_response.json = MagicMock(return_value=[{"id": "site1"}])

        with patch.object(client.client, "request", new_callable=AsyncMock) as mock_request:
            mock_request.return_value = mock_response
            await client.authenticate()

        assert client._authenticated is True
        await client.close()

    @pytest.mark.asyncio
    async def test_authenticate_success_dict_response(self, mock_settings):
        client = UniFiClient(mock_settings)

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.text = '{"data": [{"id": "site1"}]}'
        mock_response.json = MagicMock(return_value={"data": [{"id": "site1"}]})

        with patch.object(client.client, "request", new_callable=AsyncMock) as mock_request:
            mock_request.return_value = mock_response
            await client.authenticate()

        assert client._authenticated is True
        await client.close()

    @pytest.mark.asyncio
    async def test_authenticate_builds_site_map_from_dict_response(self, mock_settings_local):
        """A wrapped {"data": [...]} payload must still populate the UUID map."""
        client = UniFiClient(mock_settings_local)
        sites = [{"id": "abc-123-uuid", "internalReference": "default", "name": "Default"}]

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.text = "{}"
        mock_response.json = MagicMock(return_value={"data": sites})

        with patch.object(client.client, "request", new_callable=AsyncMock) as mock_request:
            mock_request.return_value = mock_response
            await client.authenticate()

        assert client._site_uuid_to_name == {"abc-123-uuid": "default"}
        await client.close()

    @pytest.mark.asyncio
    async def test_authenticate_builds_site_map_from_list_response(self, mock_settings_local):
        """The bare-list shape must keep working."""
        client = UniFiClient(mock_settings_local)
        sites = [{"id": "abc-123-uuid", "internalReference": "default", "name": "Default"}]

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.text = "[]"
        mock_response.json = MagicMock(return_value=sites)

        with patch.object(client.client, "request", new_callable=AsyncMock) as mock_request:
            mock_request.return_value = mock_response
            await client.authenticate()

        assert client._site_uuid_to_name == {"abc-123-uuid": "default"}
        await client.close()

    @pytest.mark.asyncio
    async def test_authenticate_failure(self, mock_settings):
        client = UniFiClient(mock_settings)

        with patch.object(client.client, "request", new_callable=AsyncMock) as mock_request:
            mock_request.side_effect = Exception("Connection refused")

            with pytest.raises(AuthenticationError, match="Failed to authenticate"):
                await client.authenticate()

        await client.close()

    @pytest.mark.asyncio
    async def test_build_site_uuid_map(self, mock_settings_local):
        client = UniFiClient(mock_settings_local)

        sites = [
            {"id": "uuid-1", "internalReference": "default"},
            {"id": "uuid-2", "internalReference": "office"},
        ]

        client._build_site_uuid_map(sites)

        assert client._site_uuid_to_name["uuid-1"] == "default"
        assert client._site_uuid_to_name["uuid-2"] == "office"
        await client.close()

    @pytest.mark.asyncio
    async def test_build_site_uuid_map_builds_reverse_mapping(self, mock_settings_local):
        """The Integration API needs name -> UUID, the inverse of the legacy map."""
        client = UniFiClient(mock_settings_local)

        sites = [
            {"id": "uuid-1", "internalReference": "default"},
            {"id": "uuid-2", "internalReference": "office"},
        ]

        client._build_site_uuid_map(sites)

        assert client._site_name_to_uuid == {"default": "uuid-1", "office": "uuid-2"}
        await client.close()

    @pytest.mark.asyncio
    async def test_build_site_uuid_map_clears_stale_reverse_entries(self, mock_settings_local):
        """Rebuilding must not leave a previous run's sites behind."""
        client = UniFiClient(mock_settings_local)
        client._site_name_to_uuid = {"stale": "uuid-gone"}

        client._build_site_uuid_map([{"id": "uuid-1", "internalReference": "default"}])

        assert client._site_name_to_uuid == {"default": "uuid-1"}
        await client.close()

    @pytest.mark.asyncio
    async def test_build_site_uuid_map_skips_unparsable_entries(self, mock_settings_local):
        """A malformed entry must not cost every other site its mapping."""
        client = UniFiClient(mock_settings_local)

        sites = [
            {"id": "uuid-1", "internalReference": "default"},
            "not-a-site",
            {"internalReference": "office"},  # no id
        ]

        client._build_site_uuid_map(sites)

        assert client._site_uuid_to_name == {"uuid-1": "default"}
        await client.close()


class TestLocalV2SiteTranslationEndToEnd:
    """The v2 rewrite must hold for a real request, not just the helper."""

    @staticmethod
    def _response(payload, status_code=200):
        """Build a stub httpx response carrying a JSON payload.

        Args:
            payload: Object returned by ``response.json()``
            status_code: HTTP status code to report

        Returns:
            A MagicMock shaped like the httpx response the client expects
        """
        response = MagicMock()
        response.status_code = status_code
        response.text = "{}"
        response.json = MagicMock(return_value=payload)
        response.headers = {}
        return response

    @pytest.fixture
    def local_client(self, mock_settings_local):
        """A local client whose ``get_v2_api_path`` is the real implementation.

        Args:
            mock_settings_local: Local-mode settings fixture

        Returns:
            An un-authenticated UniFiClient in local mode
        """
        mock_settings_local.get_v2_api_path = MethodType(
            Settings.get_v2_api_path, mock_settings_local
        )
        return UniFiClient(mock_settings_local)

    @pytest.mark.asyncio
    async def test_v2_call_with_a_uuid_from_list_sites_hits_the_short_name(self, local_client):
        """A UUID straight out of list_sites must reach the controller as a name."""
        sites = [{"id": "abc-123-uuid", "internalReference": "default", "name": "Default"}]

        with patch.object(local_client.client, "request", new_callable=AsyncMock) as mock_request:
            mock_request.return_value = self._response({"data": sites})
            await local_client.authenticate()

            # Exactly the identifier list_sites hands back to a caller.
            site_id = sites[0]["id"]
            mock_request.return_value = self._response({"data": []})
            await local_client.get(
                f"{local_client.settings.get_v2_api_path(site_id)}/firewall/zone"
            )

        assert (
            mock_request.call_args.kwargs["url"]
            == "https://192.168.2.1/proxy/network/v2/api/site/default/firewall/zone"
        )
        await local_client.close()

    @pytest.mark.asyncio
    async def test_v2_call_with_an_unmapped_site_reports_the_upstream_error(self, local_client):
        """An unknown site is passed through so the controller's 404 surfaces."""
        sites = [{"id": "abc-123-uuid", "internalReference": "default", "name": "Default"}]

        with patch.object(local_client.client, "request", new_callable=AsyncMock) as mock_request:
            mock_request.return_value = self._response({"data": sites})
            await local_client.authenticate()

            mock_request.return_value = self._response({"message": "Site does not exist"}, 404)
            with pytest.raises(ResourceNotFoundError):
                await local_client.get(
                    f"{local_client.settings.get_v2_api_path('unmapped-uuid')}/firewall/zone"
                )

        # Passed through verbatim rather than rewritten to something wrong.
        assert mock_request.call_args.kwargs["url"].endswith(
            "/proxy/network/v2/api/site/unmapped-uuid/firewall/zone"
        )
        await local_client.close()


class TestUniFiClientHttpMethods:
    @pytest.mark.asyncio
    async def test_get_success(self, mock_settings):
        client = UniFiClient(mock_settings)

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.text = '{"data": [{"id": "device1"}]}'
        mock_response.json = MagicMock(return_value={"data": [{"id": "device1"}]})

        with patch.object(client.client, "request", new_callable=AsyncMock) as mock_request:
            mock_request.return_value = mock_response
            result = await client.get("/ea/sites/default/devices")

        assert result == {"data": [{"id": "device1"}]}
        await client.close()

    @pytest.mark.asyncio
    async def test_post_success(self, mock_settings):
        client = UniFiClient(mock_settings)

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.text = '{"data": {"id": "new-resource"}}'
        mock_response.json = MagicMock(return_value={"data": {"id": "new-resource"}})

        with patch.object(client.client, "request", new_callable=AsyncMock) as mock_request:
            mock_request.return_value = mock_response
            result = await client.post("/ea/sites/default/networks", {"name": "test"})

        assert result == {"data": {"id": "new-resource"}}
        await client.close()

    @pytest.mark.asyncio
    async def test_put_success(self, mock_settings):
        client = UniFiClient(mock_settings)

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.text = '{"data": {"id": "updated"}}'
        mock_response.json = MagicMock(return_value={"data": {"id": "updated"}})

        with patch.object(client.client, "request", new_callable=AsyncMock) as mock_request:
            mock_request.return_value = mock_response
            result = await client.put("/ea/sites/default/networks/123", {"name": "updated"})

        assert result == {"data": {"id": "updated"}}
        await client.close()

    @pytest.mark.asyncio
    async def test_delete_success(self, mock_settings):
        client = UniFiClient(mock_settings)

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.text = "{}"
        mock_response.json = MagicMock(return_value={})

        with patch.object(client.client, "request", new_callable=AsyncMock) as mock_request:
            mock_request.return_value = mock_response
            result = await client.delete("/ea/sites/default/networks/123")

        assert result == {}
        await client.close()

    @pytest.mark.asyncio
    @pytest.mark.parametrize("method", ["delete", "put"])
    async def test_empty_204_response_is_success(self, mock_settings, method):
        client = UniFiClient(mock_settings)

        mock_response = MagicMock()
        mock_response.status_code = 204
        mock_response.text = ""
        mock_response.content = b""

        with patch.object(client.client, "request", new_callable=AsyncMock) as mock_request:
            mock_request.return_value = mock_response
            if method == "delete":
                result = await client.delete(
                    "/proxy/network/v2/api/site/default/apgroups/apgroup-test-1"
                )
            else:
                result = await client.put(
                    "/proxy/network/v2/api/site/default/apgroups/apgroup-test-1",
                    {"name": "test-wlan", "device_macs": [], "for_wlanconf": True},
                )

        assert result == {}
        mock_request.assert_awaited_once()
        await client.close()


class TestUniFiClientErrorHandling:
    @pytest.mark.asyncio
    async def test_rate_limit_error(self, mock_settings):
        mock_settings.max_retries = 0
        client = UniFiClient(mock_settings)

        mock_response = MagicMock()
        mock_response.status_code = 429
        mock_response.headers = {"Retry-After": "30"}

        with patch.object(client.client, "request", new_callable=AsyncMock) as mock_request:
            mock_request.return_value = mock_response

            with pytest.raises(RateLimitError):
                await client.get("/ea/sites")

        await client.close()

    @pytest.mark.asyncio
    async def test_not_found_error(self, mock_settings):
        client = UniFiClient(mock_settings)

        mock_response = MagicMock()
        mock_response.status_code = 404
        mock_response.json.return_value = {
            "code": "api.err.ApGroupDoesNotExist",
            "errorCode": 404,
        }

        with patch.object(client.client, "request", new_callable=AsyncMock) as mock_request:
            mock_request.return_value = mock_response

            with pytest.raises(ResourceNotFoundError) as error:
                await client.get("/ea/sites/nonexistent")

        assert error.value.status_code == 404
        assert error.value.response_data == {
            "code": "api.err.ApGroupDoesNotExist",
            "errorCode": 404,
        }

        await client.close()

    @pytest.mark.asyncio
    async def test_not_found_error_keeps_none_when_body_is_not_json(self, mock_settings):
        client = UniFiClient(mock_settings)

        mock_response = MagicMock()
        mock_response.status_code = 404
        mock_response.json.side_effect = ValueError("No JSON")

        with patch.object(client.client, "request", new_callable=AsyncMock) as mock_request:
            mock_request.return_value = mock_response

            with pytest.raises(ResourceNotFoundError) as error:
                await client.get("/ea/sites/nonexistent")

        assert error.value.status_code == 404
        assert error.value.response_data is None

        await client.close()

    @pytest.mark.asyncio
    async def test_authentication_error_401(self, mock_settings):
        client = UniFiClient(mock_settings)

        mock_response = MagicMock()
        mock_response.status_code = 401
        mock_response.text = "Unauthorized"

        with patch.object(client.client, "request", new_callable=AsyncMock) as mock_request:
            mock_request.return_value = mock_response

            with pytest.raises(AuthenticationError, match="Authentication failed"):
                await client.get("/ea/sites")

        await client.close()

    @pytest.mark.asyncio
    async def test_authentication_error_403(self, mock_settings):
        client = UniFiClient(mock_settings)

        mock_response = MagicMock()
        mock_response.status_code = 403
        mock_response.text = "Forbidden"

        with patch.object(client.client, "request", new_callable=AsyncMock) as mock_request:
            mock_request.return_value = mock_response

            with pytest.raises(AuthenticationError, match="Authentication failed"):
                await client.get("/ea/sites")

        await client.close()

    @pytest.mark.asyncio
    async def test_api_error(self, mock_settings):
        client = UniFiClient(mock_settings)

        mock_response = MagicMock()
        mock_response.status_code = 500
        mock_response.text = "Internal Server Error"
        mock_response.json = MagicMock(return_value={"error": "Server error"})

        with patch.object(client.client, "request", new_callable=AsyncMock) as mock_request:
            mock_request.return_value = mock_response

            with pytest.raises(APIError, match="API request failed"):
                await client.get("/ea/sites")

        await client.close()

    @pytest.mark.asyncio
    async def test_timeout_retry(self, mock_settings):
        mock_settings.max_retries = 2
        mock_settings.retry_backoff_factor = 0.01
        client = UniFiClient(mock_settings)

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.text = '{"data": []}'
        mock_response.json = MagicMock(return_value={"data": []})

        call_count = 0

        async def side_effect(*args, **kwargs):
            nonlocal call_count
            call_count += 1
            if call_count < 2:
                raise httpx.TimeoutException("timeout")
            return mock_response

        with patch.object(client.client, "request", side_effect=side_effect):
            result = await client.get("/ea/sites")

        assert result == {"data": []}
        assert call_count == 2
        await client.close()

    @pytest.mark.asyncio
    async def test_timeout_max_retries_exceeded(self, mock_settings):
        mock_settings.max_retries = 1
        mock_settings.retry_backoff_factor = 0.01
        client = UniFiClient(mock_settings)

        with patch.object(client.client, "request", new_callable=AsyncMock) as mock_request:
            mock_request.side_effect = httpx.TimeoutException("timeout")

            with pytest.raises(NetworkError, match="timeout"):
                await client.get("/ea/sites")

        await client.close()

    @pytest.mark.asyncio
    async def test_retry_budget_bounds_wall_clock(self, mock_settings):
        """Retries stop when the time budget is spent, not just at max_retries.

        Regression for #97: with a 30s request timeout, four attempts plus
        backoff legitimately burn ~127s per request, and a tool that
        authenticates first stacks two of those — a four-minute hang from the
        caller's side. The budget converts that into a fast, explained
        failure.
        """
        mock_settings.max_retries = 10
        mock_settings.retry_backoff_factor = 100  # first backoff alone busts the budget
        mock_settings.retry_total_timeout = 5
        client = UniFiClient(mock_settings)

        with patch.object(client.client, "request", new_callable=AsyncMock) as mock_request:
            mock_request.side_effect = httpx.TimeoutException("timeout")

            with pytest.raises(NetworkError, match="retry budget"):
                await client.get("/ea/sites")

        # Attempt 1 fails, backoff 100**0=1s fits the 5s budget, attempt 2
        # fails, backoff 100**1=100s busts it — the check runs BEFORE the
        # sleep, so the test never actually waits.
        assert mock_request.call_count == 2
        await client.close()

    @pytest.mark.asyncio
    async def test_retry_budget_allows_fast_retries(self, mock_settings):
        """Quick retries inside the budget still happen."""
        mock_settings.max_retries = 2
        mock_settings.retry_backoff_factor = 0.01
        mock_settings.retry_total_timeout = 60
        client = UniFiClient(mock_settings)

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.text = '{"data": []}'
        mock_response.json = MagicMock(return_value={"data": []})

        calls = 0

        async def side_effect(*args, **kwargs):
            nonlocal calls
            calls += 1
            if calls < 3:
                raise httpx.TimeoutException("timeout")
            return mock_response

        with patch.object(client.client, "request", side_effect=side_effect):
            result = await client.get("/ea/sites")

        assert result == {"data": []}
        assert calls == 3
        await client.close()

    @pytest.mark.asyncio
    async def test_network_error_retry(self, mock_settings):
        mock_settings.max_retries = 2
        mock_settings.retry_backoff_factor = 0.01
        client = UniFiClient(mock_settings)

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.text = '{"data": []}'
        mock_response.json = MagicMock(return_value={"data": []})

        call_count = 0

        async def side_effect(*args, **kwargs):
            nonlocal call_count
            call_count += 1
            if call_count < 2:
                raise httpx.NetworkError("connection reset")
            return mock_response

        with patch.object(client.client, "request", side_effect=side_effect):
            result = await client.get("/ea/sites")

        assert result == {"data": []}
        assert call_count == 2
        await client.close()


class TestUniFiClientResponseParsing:
    @pytest.mark.asyncio
    async def test_parse_empty_response(self, mock_settings):
        client = UniFiClient(mock_settings)

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.text = ""
        mock_response.json = MagicMock(return_value={})

        with patch.object(client.client, "request", new_callable=AsyncMock) as mock_request:
            mock_request.return_value = mock_response
            result = await client.get("/ea/sites/default/some-endpoint")

        assert result == {}
        await client.close()

    @pytest.mark.asyncio
    async def test_parse_invalid_json(self, mock_settings):
        client = UniFiClient(mock_settings)

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.text = "not json"
        mock_response.json = MagicMock(side_effect=ValueError("Invalid JSON"))

        with patch.object(client.client, "request", new_callable=AsyncMock) as mock_request:
            mock_request.return_value = mock_response
            result = await client.get("/ea/sites")

        assert result == {}
        await client.close()

    @pytest.mark.asyncio
    async def test_https_force_correction(self, mock_settings):
        mock_settings.base_url = "http://api.ui.com"
        client = UniFiClient(mock_settings)

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.text = '{"data": []}'
        mock_response.json = MagicMock(return_value={"data": []})

        with patch.object(client.client, "request", new_callable=AsyncMock) as mock_request:
            mock_request.return_value = mock_response
            await client.get("/ea/sites")

            call_args = mock_request.call_args
            assert call_args[1]["url"].startswith("https://")

        await client.close()


class TestUniFiClientBackupMethods:
    """Tests for backup-related client methods."""

    @pytest.mark.asyncio
    async def test_translate_endpoint_passes_through_unrecognised_paths(
        self, mock_settings_local, caplog
    ):
        """The no-match fall-through returns the endpoint and names no identifier."""
        import logging

        client = UniFiClient(mock_settings_local)
        odd = "/some/unknown/route/aa:bb:cc:dd:ee:ff"

        with caplog.at_level(logging.DEBUG):
            assert client._translate_endpoint(odd) == odd

        assert "does not match known translation patterns" in caplog.text
        assert "aa:bb:cc:dd:ee:ff" not in caplog.text
        await client.close()

    @pytest.mark.asyncio
    async def test_translate_endpoint_prefixes_integration_and_v1_paths(self, mock_settings_local):
        client = UniFiClient(mock_settings_local)
        assert (
            client._translate_endpoint("/integration/v1/sites")
            == "/proxy/network/integration/v1/sites"
        )
        assert client._translate_endpoint("/v1/devices") == "/proxy/network/v1/devices"
        # An already-local path is returned untouched.
        assert (
            client._translate_endpoint("/proxy/network/api/s/default/stat/device")
            == "/proxy/network/api/s/default/stat/device"
        )
        await client.close()

    @pytest.mark.asyncio
    async def test_endpoint_logging_never_emits_a_mac_in_clear_text(
        self, mock_settings_local, caplog
    ):
        """A device MAC in a URL path must not reach the logs unmasked.

        CodeQL (py/clear-text-logging-sensitive-data) treats a MAC as private
        data, and the capture tools necessarily put one in the request path.
        This file's own convention is that identifiers are either masked by
        sanitize_log_message or not logged at all, so assert on what the
        handler actually emits rather than on the formatter.
        """
        import logging

        client = UniFiClient(mock_settings_local)
        mac = "aa:bb:cc:dd:ee:ff"
        endpoint = f"/proxy/network/v2/api/site/site-uuid/pcap-status/{mac}"
        client._site_uuid_to_name = {"site-uuid": "default"}

        with caplog.at_level(logging.DEBUG):
            translated = client._translate_endpoint(endpoint)

        assert mac not in caplog.text
        assert "site-uuid" not in caplog.text
        # The translation still happened, it just is not narrated with the ids.
        assert translated.endswith(f"/pcap-status/{mac}")
        assert "/site/default/" in translated
        await client.close()

    @pytest.mark.asyncio
    async def test_download_bytes_uses_authenticated_controller_origin(self, mock_settings_local):
        client = UniFiClient(mock_settings_local)
        response = MagicMock(content=b"capture")

        with patch.object(client.client, "get", new_callable=AsyncMock) as request:
            request.return_value = response
            content = await client.download_bytes("/proxy/network/v2/api/site/default/pcap-get/mac")

        request.assert_awaited_once_with(
            "https://192.168.2.1/proxy/network/v2/api/site/default/pcap-get/mac",
            headers=None,
        )
        response.raise_for_status.assert_called_once_with()
        assert content == b"capture"
        await client.close()

    @pytest.mark.asyncio
    async def test_download_bytes_sends_no_accept_header_by_default(self, mock_settings_local):
        """The binary capture route is not content-negotiated."""
        client = UniFiClient(mock_settings_local)

        with patch.object(client.client, "get", new_callable=AsyncMock) as request:
            request.return_value = MagicMock(content=b"capture")
            await client.download_bytes("/proxy/network/v2/api/site/default/pcap-get/mac")

        request.assert_awaited_once_with(
            "https://192.168.2.1/proxy/network/v2/api/site/default/pcap-get/mac",
            headers=None,
        )
        await client.close()

    @pytest.mark.asyncio
    async def test_download_bytes_sends_the_requested_accept_header(self, mock_settings_local):
        """A content-negotiated route needs the media type named explicitly.

        The console answers 406 Not Acceptable for the text rendering unless
        the request asks for text/plain.
        """
        client = UniFiClient(mock_settings_local)

        with patch.object(client.client, "get", new_callable=AsyncMock) as request:
            request.return_value = MagicMock(content=b"===== BEGIN br3.pcap =====\n")
            content = await client.download_bytes(
                "/proxy/network/v2/api/site/default/pcap-get/mac/txt",
                accept="text/plain",
            )

        request.assert_awaited_once_with(
            "https://192.168.2.1/proxy/network/v2/api/site/default/pcap-get/mac/txt",
            headers={"Accept": "text/plain"},
        )
        assert content.startswith(b"===== BEGIN")
        await client.close()

    @pytest.mark.asyncio
    async def test_download_bytes_translates_a_site_uuid_for_v2(self, mock_settings_local):
        """A v2 route rejects the UUID callers hold, so translate it centrally."""
        client = UniFiClient(mock_settings_local)
        client._site_uuid_to_name = {"site-uuid": "default"}

        with patch.object(client.client, "get", new_callable=AsyncMock) as request:
            request.return_value = MagicMock(content=b"capture")
            await client.download_bytes("/proxy/network/v2/api/site/site-uuid/pcap-get/mac")

        assert "/site/default/pcap-get/mac" in request.call_args[0][0]
        assert "site-uuid" not in request.call_args[0][0]
        await client.close()

    @pytest.mark.asyncio
    async def test_download_backup_uses_the_dl_autobackup_path(self, mock_settings_local):
        """Autobackups are served from /dl/autobackup/ on a UniFi OS console.

        Regression (issue #281): the old path /proxy/network/data/backup/
        404s for every backup on a console, so download_backup failed for
        the automatic backups list-backups reports. Verified live against a
        UniFi OS console on Network 10.6.109.
        """
        client = UniFiClient(mock_settings_local)
        client._site_uuid_to_name = {"default": "default"}
        filename = "autobackup_10.6.109_20261105_0515_1793514600049.unf"

        with patch.object(client, "resolve_site_id", new=AsyncMock(return_value="default")):
            mock_response = MagicMock()
            mock_response.status_code = 200
            mock_response.content = b"\xe4}Z\x01backup-bytes"

            with patch.object(client.client, "get", new_callable=AsyncMock) as mock_get:
                mock_get.return_value = mock_response
                content = await client.download_backup("default", filename)

        assert content == b"\xe4}Z\x01backup-bytes"
        url = mock_get.call_args[0][0]
        assert f"/proxy/network/dl/autobackup/{filename}" in url
        assert "/data/backup/" not in url
        await client.close()

    @pytest.mark.asyncio
    async def test_download_backup_uses_the_dl_backup_path_for_manual_backups(
        self, mock_settings_local
    ):
        """A manually created backup is served from /dl/backup/."""
        client = UniFiClient(mock_settings_local)
        client._site_uuid_to_name = {"default": "default"}
        filename = "backup_2026-11-06_12-34-56.unf"

        with patch.object(client, "resolve_site_id", new=AsyncMock(return_value="default")):
            mock_response = MagicMock()
            mock_response.status_code = 200
            mock_response.content = b"manual-backup"

            with patch.object(client.client, "get", new_callable=AsyncMock) as mock_get:
                mock_get.return_value = mock_response
                content = await client.download_backup("default", filename)

        assert content == b"manual-backup"
        url = mock_get.call_args[0][0]
        assert f"/proxy/network/dl/backup/{filename}" in url
        await client.close()

    @pytest.mark.asyncio
    async def test_delete_backup_uses_the_backup_command(self, mock_settings_local):
        """A backup is deleted by the command that lists the backups.

        The old route, DELETE /proxy/network/api/backup/delete-backup/{filename},
        answered api.err.NoSiteContext on a UniFi OS console: it needs a site
        context it never carried.
        """
        client = UniFiClient(mock_settings_local)
        client._site_uuid_to_name = {"default": "default"}
        filename = "autobackup_10.6.109_20261105_0515_1793514600049.unf"

        with patch.object(client, "resolve_site_id", new=AsyncMock(return_value="default")):
            with patch.object(client, "post", new_callable=AsyncMock) as mock_post:
                mock_post.return_value = {"meta": {"rc": "ok"}, "data": []}
                result = await client.delete_backup("default", filename)

        assert result["meta"]["rc"] == "ok"
        endpoint = mock_post.call_args[0][0]
        payload = mock_post.call_args.kwargs["json_data"]
        assert endpoint == "/proxy/network/api/s/default/cmd/backup"
        assert payload == {"cmd": "delete-backup", "filename": filename}
        await client.close()

    @pytest.mark.asyncio
    async def test_delete_backup_names_the_backup_it_cannot_find(self, mock_settings_local):
        """A backup the controller does not know is named in the error."""
        client = UniFiClient(mock_settings_local)
        client._site_uuid_to_name = {"default": "default"}
        filename = "autobackup_gone.unf"

        with patch.object(client, "resolve_site_id", new=AsyncMock(return_value="default")):
            with patch.object(
                client,
                "post",
                new_callable=AsyncMock,
                side_effect=ResourceNotFoundError("resource", "/endpoint"),
            ):
                with pytest.raises(ResourceNotFoundError) as excinfo:
                    await client.delete_backup("default", filename)

        assert filename in str(excinfo.value)
        await client.close()

    @pytest.mark.asyncio
    async def test_delete_backup_refuses_a_path_in_the_filename(self, mock_settings_local):
        """The filename is checked before it reaches the controller."""
        client = UniFiClient(mock_settings_local)
        client._site_uuid_to_name = {"default": "default"}

        with patch.object(client, "resolve_site_id", new=AsyncMock(return_value="default")):
            with pytest.raises(ValidationError):
                await client.delete_backup("default", "../../etc/passwd")

        await client.close()

    @pytest.mark.asyncio
    async def test_delete_backup_uses_the_cloud_route(self, mock_settings):
        """The cloud API keeps its own route."""
        client = UniFiClient(mock_settings)
        filename = "backup_2026-11-06_12-34-56.unf"

        with patch.object(client, "resolve_site_id", new=AsyncMock(return_value="site-uuid")):
            with patch.object(client, "delete", new_callable=AsyncMock) as mock_delete:
                mock_delete.return_value = {"meta": {"rc": "ok"}}
                await client.delete_backup("default", filename)

        endpoint = mock_delete.call_args[0][0]
        assert endpoint == "/ea/sites/site-uuid/backups/backup_2026-11-06_12-34-56.unf"
        await client.close()

    @pytest.mark.asyncio
    async def test_get_restore_status_returns_not_supported(self, mock_settings):
        """get_restore_status returns a not_supported status (endpoint not in UniFi API)."""
        client = UniFiClient(mock_settings)
        result = await client.get_restore_status(operation_id="op-123")
        assert result["status"] == "not_supported"
        assert result["operation_id"] == "op-123"
        assert "message" in result
        await client.close()

    @pytest.mark.asyncio
    async def test_configure_backup_schedule_local(self, mock_settings_local):
        """configure_backup_schedule calls PUT on the local endpoint."""
        client = UniFiClient(mock_settings_local)
        client._site_uuid_to_name = {"default": "default"}

        schedule = {"_id": "ab-1", "key": "auto_backup", "auto_backup_enabled": False}
        with patch.object(client, "resolve_site_id", new=AsyncMock(return_value="default")):
            mock_response = MagicMock()
            mock_response.status_code = 200
            mock_response.text = '{"data": [{"_id": "ab-1"}]}'
            mock_response.json = MagicMock(return_value={"data": [schedule]})

            with patch.object(client.client, "request", new_callable=AsyncMock) as mock_req:
                mock_req.return_value = mock_response
                await client.configure_backup_schedule(
                    site_id="default",
                    backup_type="network",
                    frequency="daily",
                    time_of_day="02:00",
                    enabled=True,
                    retention_days=30,
                    max_backups=10,
                )

        # Read of the section, then the settings write onto its _id.
        put_call = mock_req.call_args_list[-1]
        assert "/proxy/network/api/s/default/set/setting/auto_backup/ab-1" in put_call[1]["url"]
        body = put_call[1]["json"]
        assert body["auto_backup_enabled"] is True
        assert body["auto_backup_cron_expr"] == "00 02 * * *"
        assert body["auto_backup_max_files"] == 10
        await client.close()

    @pytest.mark.asyncio
    async def test_configure_backup_schedule_weekly_day_mapping(self, mock_settings_local):
        """Weekly schedules translate 0=Monday..6=Sunday into cron day names.

        Regression: the cron expression used the integer directly, where 0 is
        both falsy (Monday silently became the fallback day) and, in cron's
        own numbering, Sunday.
        """
        client = UniFiClient(mock_settings_local)
        client._site_uuid_to_name = {"default": "default"}

        schedule = {"_id": "ab-1", "key": "auto_backup", "auto_backup_enabled": False}
        for day, expected in [(0, "mon"), (5, "sat"), (6, "sun"), ("Monday", "mon")]:
            with patch.object(client, "resolve_site_id", new=AsyncMock(return_value="default")):
                mock_response = MagicMock()
                mock_response.status_code = 200
                mock_response.text = '{"data": [{"_id": "ab-1"}]}'
                mock_response.json = MagicMock(return_value={"data": [schedule]})

                with patch.object(client.client, "request", new_callable=AsyncMock) as mock_req:
                    mock_req.return_value = mock_response
                    await client.configure_backup_schedule(
                        site_id="default",
                        frequency="weekly",
                        time_of_day="03:30",
                        day_of_week=day,
                    )

            body = mock_req.call_args_list[-1][1]["json"]
            assert body["auto_backup_cron_expr"] == f"30 03 * * {expected}"

        with pytest.raises(APIError, match="day_of_week"):
            await client.configure_backup_schedule(
                site_id="default", frequency="weekly", day_of_week=7
            )
        await client.close()

    @pytest.mark.asyncio
    async def test_get_backup_schedule_reraises_real_errors(self, mock_settings_local):
        """Only not-found style APIErrors mean absence; others must surface."""
        client = UniFiClient(mock_settings_local)
        client._site_uuid_to_name = {"default": "default"}

        with patch.object(client, "resolve_site_id", new=AsyncMock(return_value="default")):
            with patch.object(
                client, "get", new=AsyncMock(side_effect=APIError("api.err.Invalid"))
            ):
                assert await client.get_backup_schedule("default") == {}

            with patch.object(
                client, "get", new=AsyncMock(side_effect=APIError("HTTP 500: server exploded"))
            ):
                with pytest.raises(APIError, match="500"):
                    await client.get_backup_schedule("default")
        await client.close()

    @pytest.mark.asyncio
    async def test_configure_backup_schedule_cloud(self, mock_settings):
        """configure_backup_schedule calls PUT on the cloud endpoint."""
        client = UniFiClient(mock_settings)

        with patch.object(client, "resolve_site_id", new=AsyncMock(return_value="site-uuid")):
            mock_response = MagicMock()
            mock_response.status_code = 200
            mock_response.text = '{"data": []}'
            mock_response.json = MagicMock(return_value={"data": []})

            with patch.object(client.client, "request", new_callable=AsyncMock) as mock_req:
                mock_req.return_value = mock_response
                with pytest.raises(APIError, match="auto_backup"):
                    await client.configure_backup_schedule(
                        site_id="site-uuid",
                        backup_type="network",
                        frequency="weekly",
                        time_of_day="03:00",
                        enabled=True,
                        retention_days=14,
                        max_backups=5,
                        day_of_week="monday",
                    )

        # A controller with no auto_backup section (UniFi OS consoles) is
        # told so; nothing is written.
        assert mock_req.call_count == 1
        await client.close()

    @pytest.mark.asyncio
    async def test_get_backup_schedule_local_returns_dict(self, mock_settings_local):
        """get_backup_schedule returns a dict for a configured schedule."""
        client = UniFiClient(mock_settings_local)
        client._site_uuid_to_name = {"default": "default"}

        with patch.object(client, "resolve_site_id", new=AsyncMock(return_value="default")):
            mock_response = MagicMock()
            mock_response.status_code = 200
            mock_response.text = '{"data": {"schedule_id": "sched-1", "enabled": true}}'
            mock_response.json = MagicMock(
                return_value={"data": {"schedule_id": "sched-1", "enabled": True}}
            )

            with patch.object(client.client, "request", new_callable=AsyncMock) as mock_req:
                mock_req.return_value = mock_response
                result = await client.get_backup_schedule(site_id="default")

        assert isinstance(result, dict)
        await client.close()

    @pytest.mark.asyncio
    async def test_get_backup_schedule_empty_list_returns_empty_dict(self, mock_settings):
        """get_backup_schedule returns empty dict when API returns empty list."""
        client = UniFiClient(mock_settings)

        with patch.object(client, "resolve_site_id", new=AsyncMock(return_value="site-uuid")):
            mock_response = MagicMock()
            mock_response.status_code = 200
            mock_response.text = "[]"
            mock_response.json = MagicMock(return_value=[])

            with patch.object(client.client, "request", new_callable=AsyncMock) as mock_req:
                mock_req.return_value = mock_response
                result = await client.get_backup_schedule(site_id="site-uuid")

        assert result == {}
        await client.close()

    @pytest.mark.asyncio
    async def test_get_backup_schedule_super_mgmt_fallback(self, mock_settings_local):
        """UniFi OS consoles: schedule is read from super_mgmt when auto_backup is absent."""
        client = UniFiClient(mock_settings_local)
        client._site_uuid_to_name = {"default": "default"}

        super_mgmt = {
            "_id": "sm-1",
            "autobackup_enabled": True,
            "autobackup_cron_expr": "30 0 1 * *",
            "autobackup_timezone": "America/Denver",
            "autobackup_days": 30,
            "autobackup_max_files": 10,
        }

        with patch.object(client, "resolve_site_id", new=AsyncMock(return_value="default")):
            with patch.object(
                client,
                "get",
                new=AsyncMock(side_effect=[APIError("api.err.Invalid"), {"data": [super_mgmt]}]),
            ) as mock_get:
                result = await client.get_backup_schedule("default")

        assert result == {
            "key": "auto_backup",
            "_id": "sm-1",
            "auto_backup_enabled": True,
            "auto_backup_cron_expr": "30 0 1 * *",
            "auto_backup_timezone": "America/Denver",
            "auto_backup_days": 30,
            "auto_backup_max_files": 10,
        }
        # Two GETs: auto_backup (failed), then super_mgmt
        assert mock_get.await_count == 2
        assert "super_mgmt" in mock_get.await_args_list[1].args[0]
        await client.close()

    @pytest.mark.asyncio
    async def test_get_backup_schedule_super_mgmt_absent(self, mock_settings_local):
        """No autobackup fields in super_mgmt means console-managed; report {}."""
        client = UniFiClient(mock_settings_local)
        client._site_uuid_to_name = {"default": "default"}

        with patch.object(client, "resolve_site_id", new=AsyncMock(return_value="default")):
            with patch.object(
                client,
                "get",
                new=AsyncMock(
                    side_effect=[APIError("api.err.Invalid"), {"data": [{"_id": "sm-1"}]}]
                ),
            ):
                result = await client.get_backup_schedule("default")

        assert result == {}
        await client.close()

    @pytest.mark.asyncio
    async def test_get_backup_schedule_super_mgmt_real_error_reraises(self, mock_settings_local):
        """A real error from the super_mgmt fallback must surface, not be swallowed."""
        client = UniFiClient(mock_settings_local)
        client._site_uuid_to_name = {"default": "default"}

        with patch.object(client, "resolve_site_id", new=AsyncMock(return_value="default")):
            with patch.object(
                client,
                "get",
                new=AsyncMock(
                    side_effect=[APIError("api.err.Invalid"), APIError("HTTP 500: boom")]
                ),
            ):
                with pytest.raises(APIError, match="500"):
                    await client.get_backup_schedule("default")
        await client.close()

    @pytest.mark.asyncio
    async def test_get_backup_schedule_cloud_skips_super_mgmt(self, mock_settings):
        """Cloud mode keeps the old behavior: absence is {}, with no second GET."""
        client = UniFiClient(mock_settings)

        with patch.object(client, "resolve_site_id", new=AsyncMock(return_value="site-uuid")):
            with patch.object(
                client, "get", new=AsyncMock(side_effect=APIError("api.err.Invalid"))
            ) as mock_get:
                result = await client.get_backup_schedule("site-uuid")

        assert result == {}
        assert mock_get.await_count == 1
        await client.close()


class TestUniFiClientHelpers:
    def test_looks_like_uuid_valid(self):
        assert UniFiClient._looks_like_uuid("550e8400-e29b-41d4-a716-446655440000") is True

    def test_looks_like_uuid_invalid(self):
        assert UniFiClient._looks_like_uuid("default") is False
        assert UniFiClient._looks_like_uuid("not-a-uuid") is False

    def test_looks_like_uuid_none(self):
        assert UniFiClient._looks_like_uuid(None) is False

    def test_looks_like_uuid_empty(self):
        assert UniFiClient._looks_like_uuid("") is False


class TestMergedPatchCoverage:
    """Close the codecov gaps reported on merged PRs #124 and #126."""

    @pytest.mark.asyncio
    async def test_rate_limited_retry_succeeds_within_budget(self, mock_settings):
        """A 429 with budget remaining sleeps and retries to success (#124)."""
        mock_settings.max_retries = 2
        mock_settings.retry_total_timeout = 300
        client = UniFiClient(mock_settings)

        limited = MagicMock()
        limited.status_code = 429
        limited.headers = {"Retry-After": "0"}
        ok = MagicMock()
        ok.status_code = 200
        ok.text = '{"data": []}'
        ok.json = MagicMock(return_value={"data": []})

        with patch.object(client.client, "request", new_callable=AsyncMock) as mock_request:
            mock_request.side_effect = [limited, ok]
            result = await client.get("/ea/sites")

        assert result == {"data": []}
        assert mock_request.call_count == 2
        await client.close()

    @pytest.mark.asyncio
    async def test_rate_limited_retry_gives_up_when_budget_spent(self, mock_settings):
        """A 429 whose wait cannot fit the wall-clock budget raises (#124)."""
        mock_settings.max_retries = 5
        mock_settings.retry_total_timeout = 0
        client = UniFiClient(mock_settings)

        limited = MagicMock()
        limited.status_code = 429
        limited.headers = {"Retry-After": "30"}

        with patch.object(client.client, "request", new_callable=AsyncMock) as mock_request:
            mock_request.return_value = limited
            # The budget NetworkError is re-wrapped by the request
            # catch-all, so it surfaces as APIError at the API boundary;
            # the budget message survives the wrap.
            with pytest.raises(APIError, match="retry budget"):
                await client.get("/ea/sites")

        assert mock_request.call_count == 1
        await client.close()

    @pytest.mark.asyncio
    async def test_list_backups_local_uses_site_scoped_cmd(self, mock_settings_local):
        """Local mode lists backups via the site-scoped backup command (#126)."""
        client = UniFiClient(mock_settings_local)
        client._site_uuid_to_name = {"default": "default"}

        response = MagicMock()
        response.status_code = 200
        response.text = '{"data": []}'
        response.json = MagicMock(return_value={"data": [{"filename": "b.unf"}]})

        with patch.object(client, "resolve_site_id", new=AsyncMock(return_value="default")):
            with patch.object(client.client, "request", new_callable=AsyncMock) as mock_req:
                mock_req.return_value = response
                result = await client.list_backups("default")

        call = mock_req.call_args
        assert "/proxy/network/api/s/default/cmd/backup" in call[1]["url"]
        assert call[1]["json"] == {"cmd": "list-backups"}
        assert result == [{"filename": "b.unf"}]
        await client.close()

    @pytest.mark.asyncio
    async def test_list_backups_cloud_uses_ea_route(self, mock_settings):
        """Cloud mode lists backups via the /ea/ command route (#126)."""
        client = UniFiClient(mock_settings)

        response = MagicMock()
        response.status_code = 200
        response.text = '{"data": []}'
        response.json = MagicMock(return_value={"data": []})

        with patch.object(client, "resolve_site_id", new=AsyncMock(return_value="site-1")):
            with patch.object(client.client, "request", new_callable=AsyncMock) as mock_req:
                mock_req.return_value = response
                await client.list_backups("site-1")

        assert "/ea/sites/site-1/cmd/backup" in mock_req.call_args[1]["url"]
        await client.close()

    @pytest.mark.asyncio
    async def test_configure_backup_schedule_rejects_bad_weekday_name(self, mock_settings_local):
        """A non-weekday string raises before any network traffic (#126)."""
        client = UniFiClient(mock_settings_local)
        with pytest.raises(APIError, match="weekday name"):
            await client.configure_backup_schedule(
                site_id="default",
                backup_type="network",
                frequency="weekly",
                time_of_day="02:00",
                enabled=True,
                day_of_week="noday",
            )
        await client.close()

    @pytest.mark.asyncio
    async def test_configure_backup_schedule_cloud_endpoint(self, mock_settings):
        """Cloud mode writes the schedule via the /ea/ settings route (#126)."""
        client = UniFiClient(mock_settings)

        schedule = {"_id": "ab-1", "key": "auto_backup"}
        response = MagicMock()
        response.status_code = 200
        response.text = '{"data": []}'
        response.json = MagicMock(return_value={"data": [schedule]})

        with patch.object(client, "resolve_site_id", new=AsyncMock(return_value="site-1")):
            with patch.object(client.client, "request", new_callable=AsyncMock) as mock_req:
                mock_req.return_value = response
                await client.configure_backup_schedule(
                    site_id="site-1",
                    backup_type="network",
                    frequency="daily",
                    time_of_day="03:00",
                    enabled=True,
                )

        put_call = mock_req.call_args_list[-1]
        assert "/ea/sites/site-1/set/setting/auto_backup/ab-1" in put_call[1]["url"]
        await client.close()
