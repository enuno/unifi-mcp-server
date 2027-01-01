"""Check the registry lint contract and real offline inventory."""

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def test_export(tmp_path):
    script = ROOT / "scripts/audit_tool_definitions.py"
    assert script.exists()
    output = tmp_path / "tools.json"
    subprocess.run([sys.executable, str(script), "--output", str(output)], cwd=tmp_path, check=True)
    rows = json.loads(output.read_text())
    assert len(rows) >= 387
    assert {
        "health_check",
        "bounce_device_port",
        "fleet_sites",
        "create_api_token",
        "describe_tool",
        "debug_api_request",
    } <= {r["name"] for r in rows}
    assert all({"description", "parameters", "dimensions", "score"} <= r.keys() for r in rows)
    assert rows == sorted(rows, key=lambda r: (r["score"], r["name"]))


def test_unregistered_tool_fails(monkeypatch):
    import pytest

    from scripts import audit_tool_definitions as tool_audit

    expected = tool_audit.expected_tools()
    assert "list_firewall_policies" in expected
    assert "get_zbf_matrix" not in expected
    monkeypatch.setattr(tool_audit, "expected_tools", lambda: expected | {"get_lost_tool"})
    with pytest.raises(RuntimeError, match="get_lost_tool"):
        tool_audit.registry()


def test_rules():
    from scripts.audit_tool_definitions import audit

    row = {
        "name": "update_device",
        "tier": "write",
        "description": "Update.",
        "parameters": {"properties": {"ip": {}}},
    }
    _, issues = audit([row, row, dict(row, name="update_devices")], 80, 0.95)
    assert {
        "duplicate:update_device",
        "near:update_device:update_devices",
        "short:update_device",
        "parameter:update_device:ip",
        "effects:update_device",
    } <= issues
    good = dict(
        row, description="Update a device. Side effects: writes to the controller.", parameters={}
    )
    assert not audit([good], 30, 0.95)[1]
    assert "name:device_update" in audit([dict(good, name="device_update")], 30, 0.95)[1]
    assert (
        "name:get_camera"
        in audit([dict(good, name="get_camera", module="src.tools.protect_cameras")], 30, 0.95)[1]
    )
    pair = [
        dict(good, name=n, description=f"{good['description']} Not `{o}`.")
        for n, o in (("get_device_x", "set_device_x"), ("set_device_x", "get_device_x"))
    ]
    assert not audit(pair, 30, 0.9)[1]
    pair[0]["description"] = good["description"]
    assert audit(pair, 30, 0.9)[1] == {"near:get_device_x:set_device_x"}
