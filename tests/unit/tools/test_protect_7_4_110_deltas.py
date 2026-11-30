"""Protect 7.4.110 deltas: external arm profile PINs and fob keypad indicators.

Every shape here is taken from the pinned specification
``scripts/protect-api-spec-v7.4.110.json``. Mock-tested only; no Protect
7.4.110 console was available.
"""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.models import ProtectExternalArmProfile, ProtectFob
from src.tools.protect_external_arm import (
    create_protect_external_arm_profile,
    get_protect_external_arm_profile,
    list_protect_external_arm_profiles,
    update_protect_external_arm_profile,
)
from src.tools.protect_fobs import get_protect_fob, list_protect_fobs, update_protect_fob
from src.utils.exceptions import ValidationError
from src.utils.sanitize import sanitize_credentials, sanitize_error_text

# Test-only PINs; they never leave the mocks.
PIN_A = "4821"  # pragma: allowlist secret
PIN_B = "9035"  # pragma: allowlist secret
LEGACY_PIN = "620417"  # pragma: allowlist secret

PROFILE_7_4_110 = {
    "id": "ext-1",
    "title": "Night",
    "alarm_ids": ["a1"],
    "created_at": "2026-11-29T00:00:00Z",
    "state": "disarmed",
    "has_pin": True,
    "arms_without_pin": False,
    "skips_pin_lockout": True,
}

FOB_7_4_110 = {
    "id": "fob-1",
    "modelKey": "fob",
    "name": "Hall keypad",
    "keypadSettings": {
        "beepEnabled": True,
        "beepVolume": 40,
        "armIndicatorEnabled": True,
        "nightIndicatorEnabled": False,
    },
}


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
    client.post = AsyncMock()
    client.patch = AsyncMock()
    client.__aenter__ = AsyncMock(return_value=client)
    client.__aexit__ = AsyncMock(return_value=False)
    return client


def _pins(*codes: str) -> list[dict[str, str]]:
    return [{"title": f"PIN {i}", "code": code} for i, code in enumerate(codes, start=1)]


# --- External arm profile read booleans -------------------------------------


def test_profile_model_carries_the_7_4_110_read_booleans():
    profile = ProtectExternalArmProfile.model_validate(PROFILE_7_4_110)
    assert profile.arms_without_pin is False
    assert profile.skips_pin_lockout is True


def test_profile_model_still_parses_a_7_4_96_record():
    legacy = {
        k: v
        for k, v in PROFILE_7_4_110.items()
        if k not in {"arms_without_pin", "skips_pin_lockout"}
    }
    profile = ProtectExternalArmProfile.model_validate(legacy)
    assert profile.arms_without_pin is None
    assert profile.skips_pin_lockout is None


@pytest.mark.asyncio
async def test_get_returns_the_read_booleans(mock_settings, mock_client):
    mock_client.get = AsyncMock(return_value=PROFILE_7_4_110)
    with patch("src.tools.protect_external_arm.ProtectClient", return_value=mock_client):
        result = await get_protect_external_arm_profile("ext-1", mock_settings)
    assert result["arms_without_pin"] is False
    assert result["skips_pin_lockout"] is True


@pytest.mark.asyncio
async def test_a_console_echoing_pin_codes_never_leaks_them(mock_settings, mock_client):
    """``pin_codes`` must be stripped: casefolding keeps the underscore."""
    echoed = {**PROFILE_7_4_110, "pin_codes": _pins(PIN_A, PIN_B)}
    mock_client.get = AsyncMock(return_value=[echoed])
    with patch("src.tools.protect_external_arm.ProtectClient", return_value=mock_client):
        result = await list_protect_external_arm_profiles(mock_settings)
    dumped = str(result)
    assert "pin_codes" not in result["data"][0]
    assert PIN_A not in dumped and PIN_B not in dumped


# --- pin_codes on create and update -----------------------------------------


@pytest.mark.asyncio
async def test_create_sends_pin_codes(mock_settings, mock_client):
    mock_client.post = AsyncMock(return_value=PROFILE_7_4_110)
    with patch("src.tools.protect_external_arm.ProtectClient", return_value=mock_client):
        result = await create_protect_external_arm_profile(
            mock_settings, title="Night", pin_codes=_pins(PIN_A, PIN_B), confirm=True
        )
    mock_client.post.assert_awaited_once_with(
        "/integration/v1/external/arm-profiles",
        json_data={"title": "Night", "pin_codes": _pins(PIN_A, PIN_B)},
    )
    assert result["has_pin"] is True
    assert PIN_A not in str(result)


@pytest.mark.asyncio
async def test_create_sends_the_deprecated_pin_code(mock_settings, mock_client):
    mock_client.post = AsyncMock(return_value=PROFILE_7_4_110)
    with patch("src.tools.protect_external_arm.ProtectClient", return_value=mock_client):
        await create_protect_external_arm_profile(
            mock_settings, title="Night", pin_code=LEGACY_PIN, confirm=True
        )
    assert mock_client.post.await_args.kwargs["json_data"] == {
        "title": "Night",
        "pin_code": LEGACY_PIN,
    }


@pytest.mark.asyncio
async def test_update_replaces_pin_codes(mock_settings, mock_client):
    mock_client.patch = AsyncMock(return_value=PROFILE_7_4_110)
    with patch("src.tools.protect_external_arm.ProtectClient", return_value=mock_client):
        await update_protect_external_arm_profile(
            "ext-1", mock_settings, pin_codes=_pins(PIN_B), confirm=True
        )
    mock_client.patch.assert_awaited_once_with(
        "/integration/v1/external/arm-profiles/ext-1",
        json_data={"pin_codes": _pins(PIN_B)},
    )


@pytest.mark.asyncio
async def test_update_with_an_empty_list_clears_every_pin(mock_settings, mock_client):
    """The spec: "use null or an empty array to clear them"."""
    mock_client.patch = AsyncMock(return_value={**PROFILE_7_4_110, "has_pin": False})
    with patch("src.tools.protect_external_arm.ProtectClient", return_value=mock_client):
        result = await update_protect_external_arm_profile(
            "ext-1", mock_settings, pin_codes=[], confirm=True
        )
    assert mock_client.patch.await_args.kwargs["json_data"] == {"pin_codes": []}
    assert result["has_pin"] is False


@pytest.mark.asyncio
async def test_update_without_pin_arguments_leaves_pins_alone(mock_settings, mock_client):
    """Omitting pin_codes must not send it: omission retains the PINs."""
    mock_client.patch = AsyncMock(return_value=PROFILE_7_4_110)
    with patch("src.tools.protect_external_arm.ProtectClient", return_value=mock_client):
        await update_protect_external_arm_profile(
            "ext-1", mock_settings, title="Away", confirm=True
        )
    assert mock_client.patch.await_args.kwargs["json_data"] == {"title": "Away"}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("pin_codes", "pin_code", "match"),
    [
        (_pins(PIN_A), LEGACY_PIN, "cannot be sent together"),
        (_pins("123"), None, "pin_codes"),  # three digits
        (_pins("12345"), None, "pin_codes"),  # five digits: pin_codes is exactly four
        (_pins("12a4"), None, "pin_codes"),
        (_pins(PIN_A, PIN_A), None, "codes must be unique"),
        ([{"title": "Door", "code": PIN_A}, {"title": "DOOR", "code": PIN_B}], None, "titles"),
        ([{"title": "   ", "code": PIN_A}], None, "pin_codes"),
        ([{"title": "x" * 101, "code": PIN_A}], None, "pin_codes"),
        ([{"title": "Door", "code": PIN_A, "extra": 1}], None, "pin_codes"),
        ([{"code": PIN_A}], None, "pin_codes"),
        ([{"title": f"P{i}", "code": f"{i:04d}"} for i in range(51)], None, "pin_codes"),
        (None, "123", "pin_code"),
        (None, "1234567", "pin_code"),
    ],
)
async def test_invalid_pins_are_refused_before_any_request(
    mock_settings, mock_client, pin_codes, pin_code, match
):
    with patch("src.tools.protect_external_arm.ProtectClient", return_value=mock_client):
        with pytest.raises(ValidationError, match=match):
            await create_protect_external_arm_profile(
                mock_settings, title="Night", pin_codes=pin_codes, pin_code=pin_code, confirm=True
            )
    mock_client.post.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("pin_codes", "pin_code"),
    [
        ([PIN_A], None),  # a bare string entry, not {title, code}
        ("4821", None),  # not a list
        ([{"title": "Door", "code": 4821}], None),  # numeric code
        (None, 620417),  # numeric deprecated PIN
    ],
)
async def test_wrong_types_are_refused_without_echoing_the_value(
    mock_settings, mock_client, pin_codes, pin_code
):
    """The arguments are typed Any so this refusal, not the MCP layer's, runs."""
    with patch("src.tools.protect_external_arm.ProtectClient", return_value=mock_client):
        with pytest.raises(ValidationError) as excinfo:
            await create_protect_external_arm_profile(
                mock_settings, title="Night", pin_codes=pin_codes, pin_code=pin_code, confirm=True
            )
    message = str(excinfo.value)
    assert "4821" not in message and "620417" not in message
    mock_client.post.assert_not_awaited()


@pytest.mark.asyncio
async def test_fifty_pin_codes_is_the_accepted_maximum(mock_settings, mock_client):
    fifty = [{"title": f"P{i}", "code": f"{i:04d}"} for i in range(50)]
    mock_client.post = AsyncMock(return_value=PROFILE_7_4_110)
    with patch("src.tools.protect_external_arm.ProtectClient", return_value=mock_client):
        await create_protect_external_arm_profile(
            mock_settings, title="Night", pin_codes=fifty, confirm=True
        )
    assert len(mock_client.post.await_args.kwargs["json_data"]["pin_codes"]) == 50


@pytest.mark.asyncio
async def test_a_refusal_never_echoes_the_submitted_pin(mock_settings):
    with pytest.raises(ValidationError) as excinfo:
        await create_protect_external_arm_profile(
            mock_settings, title="Night", pin_codes=_pins("98765"), confirm=True
        )
    assert "98765" not in str(excinfo.value)


@pytest.mark.asyncio
@pytest.mark.parametrize("tool", ["create", "update"])
async def test_dry_run_preview_redacts_pins(mock_settings, mock_client, tool):
    with patch("src.tools.protect_external_arm.ProtectClient", return_value=mock_client):
        if tool == "create":
            result = await create_protect_external_arm_profile(
                mock_settings, title="Night", pin_codes=_pins(PIN_A), dry_run=True
            )
        else:
            result = await update_protect_external_arm_profile(
                "ext-1", mock_settings, pin_code=LEGACY_PIN, dry_run=True
            )
    assert result["dry_run"] is True
    dumped = str(result)
    assert PIN_A not in dumped and LEGACY_PIN not in dumped
    assert "***" in dumped
    mock_client.post.assert_not_awaited()
    mock_client.patch.assert_not_awaited()


def test_audit_parameters_redact_both_pin_fields():
    """The audit trail persists tool arguments through sanitize_credentials."""
    record = sanitize_credentials(
        {"arm_profile_id": "ext-1", "pin_codes": _pins(PIN_A), "pin_code": LEGACY_PIN}
    )
    assert record == {"arm_profile_id": "ext-1", "pin_codes": "***", "pin_code": "***"}


@pytest.mark.parametrize(
    "template",
    [
        '409 Conflict: {{"pin_codes": [{{"title": "Door", "code": "{a}"}}, {{"title": "B", "code": "{b}"}}]}}',
        "422: {{'pin_codes': [{{'title': 'Door', 'code': '{a}'}}, {{'title': 'B', 'code': '{b}'}}]}}",
        'detail: pin_codes=[{{"code": "{a}"}}, {{"code": "{b}"}}] rejected',
        '400: {{"pinCodes": [{{"title": "Door", "code": "{a}"}}, {{"code": "{b}"}}',  # truncated
    ],
)
def test_error_text_redacts_an_echoed_pin_codes_list(template):
    """Nested ``code`` values are out of reach of the scalar pair pattern."""
    text = sanitize_error_text(template.format(a=PIN_A, b=PIN_B))
    assert PIN_A not in text and PIN_B not in text
    assert "***" in text


@pytest.mark.parametrize(
    "template",
    [
        # Codex P2 on 5bc8320: a "]" inside a title ended the match early.
        '{{"pin_codes": [{{"title": "Door ]", "code": "{a}"}}, {{"title": "B", "code": "{b}"}}]}}',
        '{{"pin_codes": [{{"title": "x\\"]y", "code": "{a}"}}, {{"code": "{b}"}}]}}',
        "{{'pin_codes': [{{'title': \"Bob's ]\", 'code': '{a}'}}, {{'code': '{b}'}}]}}",
        '{{"pin_codes": [{{"code": "{a}"}}, {{"title": "cut ] off',  # truncated in a string
        '{{"pin_codes": [{{"code": "{a}"}}, {{"code": "{b}"}}, {{"title": "ends \\',  # after a backslash
        '{{"pin_codes": [{{"code": "{a}"}}, {{"code": "{b}"}}, {{"t": "x"}}',  # truncated, no string open
    ],
)
def test_error_text_redacts_pin_codes_whose_titles_hold_brackets_or_quotes(template):
    text = sanitize_error_text(template.format(a=PIN_A, b=PIN_B))
    assert PIN_A not in text and PIN_B not in text


def test_error_text_list_redaction_keeps_what_follows_the_list():
    text = sanitize_error_text(
        f'{{"pin_codes": [{{"title": "A ]", "code": "{PIN_A}"}}], "error": "conflict"}}'
    )
    assert PIN_A not in text
    assert '"error": "conflict"' in text


def test_error_text_list_redaction_is_linear_on_hostile_input():
    import time

    hostile = '{"pin_codes": [' + '"\\' * 20000 + '"a' * 20000
    started = time.perf_counter()
    sanitize_error_text(hostile)
    assert time.perf_counter() - started < 1.0


def test_error_text_keeps_unrelated_codes_readable():
    text = sanitize_error_text('{"error_code": "1234", "codes": [1, 2]}')
    assert "1234" in text and "[1, 2]" in text


def test_error_text_redacts_a_quoted_pin_code():
    text = sanitize_error_text(f'422 Unprocessable: {{"pin_code": "{LEGACY_PIN}"}}')
    assert LEGACY_PIN not in text


# --- Fob keypad indicators ---------------------------------------------------


def test_fob_model_types_the_keypad_settings():
    fob = ProtectFob.model_validate(FOB_7_4_110)
    assert fob.keypad_settings is not None
    assert fob.keypad_settings.arm_indicator_enabled is True
    assert fob.keypad_settings.night_indicator_enabled is False
    assert fob.keypad_settings.beep_volume == 40


def test_fob_model_parses_a_7_4_96_keypad_without_indicators():
    legacy = {**FOB_7_4_110, "keypadSettings": {"beepEnabled": False, "beepVolume": 0}}
    fob = ProtectFob.model_validate(legacy)
    assert fob.keypad_settings is not None
    assert fob.keypad_settings.arm_indicator_enabled is None


@pytest.mark.asyncio
async def test_get_fob_returns_the_spec_spelling(mock_settings, mock_client):
    mock_client.get = AsyncMock(return_value=FOB_7_4_110)
    with patch("src.tools.protect_fobs.ProtectClient", return_value=mock_client):
        result = await get_protect_fob("fob-1", mock_settings)
    assert result["keypadSettings"] == FOB_7_4_110["keypadSettings"]


@pytest.mark.asyncio
async def test_list_fobs_returns_the_indicators(mock_settings, mock_client):
    mock_client.get = AsyncMock(return_value={"count": 1, "totalCount": 1, "data": [FOB_7_4_110]})
    with patch("src.tools.protect_fobs.ProtectClient", return_value=mock_client):
        result = await list_protect_fobs(mock_settings)
    keypad = result["data"][0]["keypadSettings"]
    assert keypad["armIndicatorEnabled"] is True
    assert keypad["nightIndicatorEnabled"] is False


def test_fob_update_does_not_offer_the_read_only_indicators():
    """The 7.4.110 fob PATCH body is ``{name}`` with additionalProperties false."""
    import inspect

    params = set(inspect.signature(update_protect_fob).parameters)
    assert "arm_indicator_enabled" not in params
    assert "night_indicator_enabled" not in params
    assert "keypad_settings" not in params
