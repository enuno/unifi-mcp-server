"""Contract checks against the pinned UniFi Protect 7.4.110 specification.

These tie the typed models to the published schema, so a future re-pin that
moves a field fails here instead of silently drifting.
"""

import json
from pathlib import Path
from typing import Any

import pytest

from src.models import (
    ProtectExternalArmPinCode,
    ProtectExternalArmProfile,
    ProtectExternalArmProfilePins,
    ProtectFobKeypadSettings,
)
from src.models.protect_v7 import EXTERNAL_ARM_PIN_CODES_MAX

SCRIPTS = Path(__file__).parents[3] / "scripts"
SPEC_PATH = SCRIPTS / "protect-api-spec-v7.4.110.json"


def _schemas() -> dict[str, Any]:
    return json.loads(SPEC_PATH.read_text(encoding="utf-8"))["components"]["schemas"]


def _pin_codes_array(schema_name: str) -> dict[str, Any]:
    prop = _schemas()[schema_name]["properties"]["pin_codes"]
    return next(option for option in prop["anyOf"] if option.get("type") == "array")


def test_fetch_script_pins_7_4_110():
    script = (SCRIPTS / "fetch-specs.sh").read_text(encoding="utf-8")
    assert '"protect:7.4.110:protect-api-spec-v7.4.110.json"' in script


@pytest.mark.parametrize(
    "schema_name",
    [
        "externalArmProfile",
        "integrationExternalArmProfile",
        "integrationExternalArmProfilePartialWithReference",
    ],
)
def test_read_booleans_are_in_every_profile_read_schema(schema_name):
    props = _schemas()[schema_name]["properties"]
    for field in ("arms_without_pin", "skips_pin_lockout"):
        assert props[field] == {"type": "boolean"}
        assert field in ProtectExternalArmProfile.model_fields


@pytest.mark.parametrize("schema_name", ["externalArmProfileRequest", "externalArmProfilePatch"])
def test_pin_codes_contract_matches_the_model(schema_name):
    array = _pin_codes_array(schema_name)
    item = array["items"]
    assert array["maxItems"] == EXTERNAL_ARM_PIN_CODES_MAX == 50
    assert set(item["required"]) == {"title", "code"}
    assert item["additionalProperties"] is False
    assert item["properties"]["code"]["pattern"] == "^\\d{4}$"
    assert item["properties"]["title"]["maxLength"] == 100
    assert set(ProtectExternalArmPinCode.model_fields) == set(item["properties"])
    # The deprecated single PIN stays alongside it, with its own 4-6 digit rule.
    legacy = _schemas()[schema_name]["properties"]["pin_code"]
    assert "Deprecated" in legacy["description"]
    legacy_string = next(option for option in legacy["anyOf"] if option.get("type") == "string")
    assert legacy_string["pattern"] == "^\\d{4,6}$"
    assert set(ProtectExternalArmProfilePins.model_fields) == {"pin_code", "pin_codes"}


def test_profile_reads_never_carry_pin_values():
    """The read schema exposes only ``has_pin``; the model must not add more."""
    read_props = set(_schemas()["externalArmProfile"]["properties"])
    assert not {"pin_code", "pin_codes"} & read_props
    assert not {"pin_code", "pin_codes"} & set(ProtectExternalArmProfile.model_fields)


def test_fob_keypad_settings_match_the_schema():
    schema = _schemas()["fobKeypadSettings"]
    aliases = {field.alias for field in ProtectFobKeypadSettings.model_fields.values()}
    assert aliases == set(schema["properties"])
    assert {"armIndicatorEnabled", "nightIndicatorEnabled"} <= set(schema["required"])


def test_fob_patch_body_still_accepts_only_name():
    spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
    body = spec["paths"]["/v1/fobs/{id}"]["patch"]["requestBody"]["content"]["application/json"]
    assert set(body["schema"]["properties"]) == {"name"}
    assert body["schema"]["additionalProperties"] is False


@pytest.mark.parametrize("schema_name", ["externalArmProfileRequest", "externalArmProfilePatch"])
def test_published_pin_arguments_match_the_spec(schema_name):
    """MCP clients and the agent card must see additionalProperties: false."""
    from pydantic import TypeAdapter

    from src.tools.protect_external_arm import PinCodeArg, PinCodesArg

    published = TypeAdapter(PinCodesArg).json_schema()
    array = next(option for option in published["anyOf"] if option.get("type") == "array")
    spec_array = _pin_codes_array(schema_name)
    assert array["items"] == spec_array["items"]
    assert array["items"]["additionalProperties"] is False
    assert array["maxItems"] == spec_array["maxItems"]

    legacy = TypeAdapter(PinCodeArg).json_schema()
    spec_legacy = _schemas()[schema_name]["properties"]["pin_code"]
    assert {"type": "null"} in legacy["anyOf"]
    string = next(option for option in legacy["anyOf"] if option.get("type") == "string")
    spec_string = next(option for option in spec_legacy["anyOf"] if option.get("type") == "string")
    assert string == spec_string
