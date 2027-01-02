"""Unit tests for data sanitization utilities."""

import os
from unittest.mock import patch

import pytest

from src.utils.sanitize import (
    _redact_value,
    is_production,
    sanitize_dict,
    sanitize_error_text,
    sanitize_for_logging,
    sanitize_list,
    sanitize_log_message,
    sanitize_sensitive_data,
)


class TestRedactValue:
    """Tests for _redact_value."""

    def test_none_returns_none_string(self):
        """None value returns 'None'."""
        assert _redact_value("ip", None) == "None"

    def test_mac_partial_redaction(self):
        """MAC address shows last octet."""
        result = _redact_value("mac", "AA:BB:CC:DD:EE:FF")
        assert result == "**:**:**:**:**:FF"

    def test_ip_partial_redaction(self):
        """IP address shows last octet."""
        result = _redact_value("ip", "192.168.1.100")
        assert result == "***.***.***.100"

    def test_short_value_full_redaction(self):
        """Values ≤4 chars are fully redacted."""
        assert _redact_value("password", "abc") == "***"

    def test_credential_never_partially_revealed(self):
        """Credentials are fully redacted regardless of length.

        A trailing fragment of a passphrase or shared secret both shrinks the
        search space and confirms guesses, and these values are persisted to
        the audit log. Partial reveal is only for the network identifiers in
        PARTIAL_REDACT_FIELDS.
        """
        assert _redact_value("password", "mysecretpass") == "***"
        assert (
            _redact_value("auth_secret", "SuperSecretRadius2026")
            == "***"  # pragma: allowlist secret
        )
        assert (
            _redact_value("x_passphrase", "MeinWLANPasswort") == "***"  # pragma: allowlist secret
        )

    def test_full_redaction_when_partial_false(self):
        """partial=False forces full redaction."""
        assert _redact_value("password", "mysecretpass", partial=False) == "***"

    def test_key_not_in_partial_fields_gets_full_redaction(self):
        """Key not in PARTIAL_REDACT_FIELDS gets full redaction."""
        result = _redact_value("token", "abcdefghij")
        assert result == "***"


class TestSanitizeDict:
    """Tests for sanitize_dict."""

    def test_sensitive_fields_redacted(self):
        """Sensitive fields are redacted."""
        data = {"mac": "AA:BB:CC:DD:EE:FF", "name": "test-device"}
        result = sanitize_dict(data)
        assert "**" in result["mac"]
        assert "***" in result["name"]

    def test_non_sensitive_fields_preserved(self):
        """Non-sensitive fields pass through unchanged."""
        data = {"port": 8080, "enabled": True}
        result = sanitize_dict(data)
        assert result["port"] == 8080
        assert result["enabled"] is True

    def test_nested_dict_sanitized(self):
        """Nested dicts are sanitized recursively."""
        data = {"config": {"password": "secret123"}}
        result = sanitize_dict(data)
        assert "secret" not in result["config"]["password"]

    def test_list_values_sanitized(self):
        """List values containing dicts are sanitized."""
        data = {"clients": [{"mac": "AA:BB:CC:DD:EE:FF"}]}
        result = sanitize_dict(data)
        assert "**" in result["clients"][0]["mac"]

    def test_non_dict_input_returned_as_is(self):
        """Non-dict input is returned unchanged."""
        assert sanitize_dict("not a dict") == "not a dict"  # type: ignore[arg-type]

    def test_empty_dict(self):
        """Empty dict returns empty dict."""
        assert sanitize_dict({}) == {}


class TestSanitizeList:
    """Tests for sanitize_list."""

    def test_list_of_dicts_sanitized(self):
        """List of dicts gets each dict sanitized."""
        data = [{"mac": "AA:BB:CC:DD:EE:FF"}, {"port": 80}]
        result = sanitize_list(data)
        assert "**" in result[0]["mac"]
        assert result[1]["port"] == 80

    def test_non_dict_items_preserved(self):
        """Non-dict list items are not modified."""
        data = ["item1", 42, None]
        result = sanitize_list(data)
        assert result == ["item1", 42, None]

    def test_non_list_returned_as_is(self):
        """Non-list input is returned unchanged."""
        assert sanitize_list("not a list") == "not a list"  # type: ignore[arg-type]


class TestSanitizeLogMessage:
    """Tests for sanitize_log_message."""

    def test_mac_address_redacted(self):
        """MAC addresses in messages are redacted."""
        msg = "Client AA:BB:CC:DD:EE:FF connected"
        result = sanitize_log_message(msg)
        assert "AA:BB:CC:DD:EE:FF" not in result
        assert "**:**:**:**:**:" in result

    @pytest.mark.parametrize(
        "mac",
        [
            "02:11:22:33:44:5F",
            "02-11-22-33-44-5f",
            "02%3A11%3A22%3A33%3A44%3A5F",
            "0211.2233.445f",
            "02112233445F",
        ],
    )
    def test_every_accepted_mac_format_redacted(self, mac):
        """Each form validate_mac_address accepts keeps only its last octet."""
        result = sanitize_log_message(f"Getting DHCP reservation for '{mac}' now")
        assert result.lower() == "getting dhcp reservation for '**:**:**:**:**:5f' now"

    @pytest.mark.parametrize(
        "value",
        [
            "88f7af54-98f8-306a-a1c7-c9349722b1f6",
            "66b2f0c1" * 3,
            "2027-01-02 03:19:29",
        ],
    )
    def test_other_identifiers_kept(self, value):
        """UUIDs, object IDs and timestamps are not mistaken for a MAC address."""
        assert sanitize_log_message(f"site {value}") == f"site {value}"

    def test_ip_address_redacted(self):
        """IP addresses in messages are redacted."""
        msg = "Device at 192.168.1.50 is online"
        result = sanitize_log_message(msg)
        assert "192.168.1.50" not in result
        assert "***.***.***.50" in result

    def test_zero_ip_preserved(self):
        """0.0.0.0 is preserved as a wildcard address."""
        msg = "Binding to 0.0.0.0"
        result = sanitize_log_message(msg)
        assert "0.0.0.0" in result

    def test_context_appended(self):
        """Context dict is sanitized and appended."""
        result = sanitize_log_message("event", context={"port": 443})
        assert "Context:" in result
        assert "443" in result

    def test_no_context(self):
        """No context means no context suffix."""
        result = sanitize_log_message("plain message")
        assert "Context:" not in result


class TestIsProduction:
    """Tests for is_production."""

    def test_production_env(self):
        """Returns True when ENVIRONMENT=production."""
        with patch.dict(os.environ, {"ENVIRONMENT": "production"}):
            assert is_production() is True

    def test_prod_shorthand(self):
        """Returns True when ENVIRONMENT=prod."""
        with patch.dict(os.environ, {"ENVIRONMENT": "prod"}):
            assert is_production() is True

    def test_development_env(self):
        """Returns False for development."""
        with patch.dict(os.environ, {"ENVIRONMENT": "development"}):
            assert is_production() is False

    def test_default_is_not_production(self):
        """Default ENVIRONMENT is development."""
        env = {k: v for k, v in os.environ.items() if k != "ENVIRONMENT"}
        with patch.dict(os.environ, env, clear=True):
            assert is_production() is False


class TestSanitizeForLogging:
    """Tests for sanitize_for_logging."""

    def test_dict_sanitized_in_production(self):
        """Dict is sanitized in production mode."""
        with patch.dict(os.environ, {"ENVIRONMENT": "production"}):
            data = {"mac": "AA:BB:CC:DD:EE:FF"}
            result = sanitize_for_logging(data)
            assert isinstance(result, dict)
            assert "AA:BB:CC:DD:EE:FF" not in str(result)

    def test_list_sanitized_in_production(self):
        """List is sanitized in production mode."""
        with patch.dict(os.environ, {"ENVIRONMENT": "production"}):
            data = [{"password": "secret"}]
            result = sanitize_for_logging(data)
            assert isinstance(result, list)
            assert "secret" not in str(result)

    def test_string_sanitized_in_production(self):
        """String is sanitized in production mode."""
        with patch.dict(os.environ, {"ENVIRONMENT": "production"}):
            result = sanitize_for_logging("client 192.168.1.1 online")
            assert "192.168.1.1" not in str(result)

    def test_not_sanitized_in_development(self):
        """Data is returned as-is in development without force_sanitize."""
        with patch.dict(os.environ, {"ENVIRONMENT": "development"}):
            data = {"mac": "AA:BB:CC:DD:EE:FF"}
            result = sanitize_for_logging(data)
            assert result == data

    def test_force_sanitize_overrides_dev(self):
        """force_sanitize=True sanitizes even in development."""
        with patch.dict(os.environ, {"ENVIRONMENT": "development"}):
            data = {"mac": "AA:BB:CC:DD:EE:FF"}
            result = sanitize_for_logging(data, force_sanitize=True)
            assert isinstance(result, dict)
            assert "AA:BB:CC:DD:EE:FF" not in str(result)


class TestSanitizeSensitiveData:
    """Tests for sanitize_sensitive_data (legacy alias)."""

    def test_dict_input(self):
        """Dict input is sanitized via sanitize_dict."""
        data = {"password": "secret"}
        result = sanitize_sensitive_data(data)
        assert isinstance(result, dict)
        assert "secret" not in str(result)

    def test_list_input(self):
        """List input is sanitized via sanitize_list."""
        data = [{"mac": "AA:BB:CC:DD:EE:FF"}]
        result = sanitize_sensitive_data(data)
        assert isinstance(result, list)

    def test_other_type_returned_as_is(self):
        """Non-dict, non-list input is returned unchanged."""
        result = sanitize_sensitive_data("plain string")  # type: ignore[arg-type]
        assert result == "plain string"


class TestSanitizeCredentials:
    """Tests for sanitize_credentials."""

    def test_credentials_redacted_identifiers_kept(self):
        """Secrets go, identifiers stay."""
        from src.utils.sanitize import sanitize_credentials

        result = sanitize_credentials(
            {
                "site_id": "default",
                "name": "Corp RADIUS",
                "mac": "aa:bb:cc:dd:ee:ff",
                "auth_secret": "SuperSecretRadius2026",  # pragma: allowlist secret
                "x_passphrase": "MeinWLANPasswort",  # pragma: allowlist secret
                "auth_port": 1812,
            }
        )

        assert result["site_id"] == "default"
        assert result["name"] == "Corp RADIUS"
        assert result["mac"] == "aa:bb:cc:dd:ee:ff"
        assert result["auth_port"] == 1812
        assert result["auth_secret"] == "***"
        assert result["x_passphrase"] == "***"

    def test_recurses_into_nested_structures(self):
        """Nested dicts and lists of dicts are covered."""
        from src.utils.sanitize import sanitize_credentials

        result = sanitize_credentials(
            {"outer": {"token": "abc"}, "items": [{"psk": "xyz"}, {"vlan": 10}]}
        )

        assert result["outer"]["token"] == "***"
        assert result["items"][0]["psk"] == "***"
        assert result["items"][1]["vlan"] == 10

    def test_none_stays_none(self):
        """An unset credential is not turned into a redaction marker."""
        from src.utils.sanitize import sanitize_credentials

        assert sanitize_credentials({"password": None})["password"] is None

    def test_non_dict_passthrough(self):
        """Non-dict input is returned unchanged."""
        from src.utils.sanitize import sanitize_credentials

        assert sanitize_credentials("not-a-dict") == "not-a-dict"


class TestSanitizeErrorText:
    """Controller and HTTP error strings lose credentials, keep identifiers (AC-531)."""

    def test_identifiers_survive(self):
        text = "api.err.MacUsed for aa:bb:cc:dd:ee:ff on site default (192.168.1.20)"
        assert sanitize_error_text(text) == text

    def test_controller_echo_of_a_wlan_payload(self):
        text = (
            'api.err.InvalidPayload: {"name": "Guest", '
            '"x_passphrase": "hunter22", "security": "wpapsk"}'  # pragma: allowlist secret
        )
        result = sanitize_error_text(text)
        assert "hunter22" not in result
        assert '"x_passphrase": "***"' in result
        assert '"name": "Guest"' in result

    def test_python_repr_of_a_radius_profile(self):
        text = (
            "Failed to create RADIUS profile {'name': 'corp', "
            "'x_secret': 'r4dius', 'auth_servers': [{'ip': '10.0.0.5'}]}"  # pragma: allowlist secret
        )
        result = sanitize_error_text(text)
        assert "r4dius" not in result
        assert "'x_secret': '***'" in result
        assert "10.0.0.5" in result

    def test_api_key_in_a_request_url(self):
        text = (
            "Client error '401 Unauthorized' for url "
            "'https://10.0.0.1/proxy/network/integration/v1/sites?apikey=abc123&limit=5'"
        )
        result = sanitize_error_text(text)
        assert "abc123" not in result
        assert "apikey=***&limit=5" in result

    def test_header_and_bearer(self):
        assert sanitize_error_text("X-API-KEY: abc123 rejected") == "X-API-KEY: *** rejected"
        assert (
            sanitize_error_text("Authorization: Bearer eyJhbGciOi.abc-def")
            == "Authorization: Bearer ***"
        )

    def test_url_userinfo(self):
        text = "connect to https://admin:pa55@10.0.0.1:8443/api failed"  # pragma: allowlist secret
        result = sanitize_error_text(text)
        assert result == "connect to https://***@10.0.0.1:8443/api failed"

    def test_ipsec_psk_key_value(self):
        result = sanitize_error_text("x_psk=presharedvalue, site_id=default")
        assert result == "x_psk=***, site_id=default"

    def test_word_without_a_value_is_kept(self):
        assert sanitize_error_text("Invalid token") == "Invalid token"

    def test_non_string_is_returned_unchanged(self):
        assert sanitize_error_text(None) is None  # type: ignore[arg-type]


class TestSanitizeErrorTextEdgeCases:
    """Review follow-ups for #233: no partial leaks, fewer false positives."""

    @pytest.mark.parametrize(
        ("text", "secret"),
        [
            ('"x_passphrase": "a\\"b c"', "b c"),
            ('x_passphrase=zq\\"z9 next', "z9"),
            ("redis://:secretpw@redis:6379/0", "secretpw"),  # pragma: allowlist secret
            ("https://user:p@ss@host/x", "ss@"),  # pragma: allowlist secret
            ("Authorization: Bearer abc123", "abc123"),
            ("Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6", "eyJhbGci"),
            ("password2=xyz", "xyz"),
        ],
    )
    def test_secret_is_fully_removed(self, text, secret):
        assert secret not in sanitize_error_text(text)

    @pytest.mark.parametrize(
        "text",
        [
            "Token expired for user bob",
            "Basic auth failed",
            'Bearer realm="unifi"',
            "keyboard: qwerty",
            "tokenizer=fast",
            "https://host:8443/x",
            "api.err.MacUsed aa:bb:cc:dd:ee:ff",
        ],
    )
    def test_ordinary_text_is_left_alone(self, text):
        assert sanitize_error_text(text) == text

    def test_escaped_quote_keeps_the_quotes_balanced(self):
        assert sanitize_error_text('"x_passphrase": "a\\"b c"') == '"x_passphrase": "***"'
