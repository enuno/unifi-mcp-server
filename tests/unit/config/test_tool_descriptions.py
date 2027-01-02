"""The lowest-scoring descriptions found by the audit follow one template."""

import re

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


#: Tools agents mix up. Each names the other, so either one leads to the right call.
CONFUSABLE = [
    ("arm_protect_external_arm_profile", "disarm_protect_external_arm_profile"),
    ("arm_protect_external_arm_profile", "enable_protect_alarm"),
    ("compare_site_performance", "fleet_compare_sites"),
    ("compare_site_performance", "get_cross_site_statistics"),
    ("create_firewall_policy", "create_firewall_rule"),
    ("delete_firewall_policy", "delete_firewall_rule"),
    ("disarm_protect_external_arm_profile", "disable_protect_alarm"),
    ("fleet_health", "get_site_health_summary"),
    ("fleet_health", "health_check"),
    ("fleet_sites", "list_sites"),
    ("get_client_ap_lock", "set_client_ap_lock"),
    ("get_device_port_overrides", "set_device_port_overrides"),
    ("get_host", "list_hosts"),
    ("get_internet_health", "get_site_health_summary"),
    ("get_isp_metrics", "query_isp_metrics"),
    ("list_all_sites_aggregated", "list_sites"),
    ("list_device_tags", "list_integration_device_tags"),
    ("list_device_tags", "list_mac_tags"),
    ("list_firewall_policies", "list_firewall_rules"),
    ("list_firewall_zones", "list_firewall_zones_v2"),
    ("list_protect_arm_profiles", "list_protect_external_arm_profiles"),
    ("list_protect_device_updates", "list_protect_events"),
    ("update_firewall_policy", "update_firewall_rule"),
]


@pytest.mark.parametrize(("one", "other"), CONFUSABLE)
def test_confusable_tools_name_each_other(tools, one, other):
    assert f"`{other}`" in tools[one]["description"]
    assert f"`{one}`" in tools[other]["description"]


def test_every_referenced_tool_exists(tools):
    """A cross-reference to a renamed tool would send an agent nowhere."""
    for name, tool in tools.items():
        for reference in re.findall(r"[Uu]se `(\w+)` instead", tool["description"]):
            assert reference in tools, f"{name} points at {reference}"
