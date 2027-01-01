"""The lowest-scoring descriptions found by the audit follow one template."""

import pytest

from scripts.audit_tool_definitions import audit, registry
from src.tool_registry import _UNHINTED_READS

REWRITTEN = [
    "call_write_tool",
    "delete_dynamic_dns",
    "update_dynamic_dns",
    "list_protect_alarm_hubs",
    "list_protect_arm_profiles",
    "list_protect_bridges",
    "list_protect_cameras",
    "list_protect_chimes",
    "list_protect_devices",
    "list_protect_events",
    "list_protect_fobs",
    "list_protect_lights",
    "list_protect_live_views",
    "list_protect_relays",
    "list_protect_sensors",
    "list_protect_sirens",
    "list_protect_speakers",
    "list_protect_ulp_users",
    "list_protect_users",
    "list_protect_viewers",
]


@pytest.fixture(scope="module")
def tools():
    return {row["name"]: row for row in registry()[0]}


@pytest.mark.parametrize("name", REWRITTEN)
def test_rewritten_tool_follows_template(tools, name):
    tool = tools[name]
    text = " ".join(tool["description"].split())
    assert "Use when" in text and "instead" in text and "Side effects:" in text
    ranked, issues = audit([tool], 100, 0.94)
    assert not {i for i in issues if not i.startswith("name:")}
    assert ranked[0]["score"] >= 80
    # An absent hint means "not read-only" to MCP clients. Subscription reads are
    # left unhinted on purpose (_UNHINTED_READS in src/tool_registry.py).
    hinted = tool["tier"] == "read" and name not in _UNHINTED_READS
    assert bool(tool["readOnlyHint"]) is hinted
    properties = tool["parameters"]["properties"]
    for gate in {"confirm", "dry_run"} & set(properties):
        assert f"{gate}=True" in text
