"""Glama admin settings are separate from the repository claim."""

import json
import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path

import jsonschema
import pytest

from src.config import Settings

ROOT = Path(__file__).resolve().parents[3]
OFFLINE_PLACEHOLDER = "offline-placeholder"


def test_glama_deployment_schema():
    claim = json.loads((ROOT / "glama.json").read_text())
    assert "enuno" in claim["maintainers"]
    path = ROOT / "docs/glama/environment.schema.json"
    assert path.is_file(), "Provide a separate environment schema for Admin → Dockerfile"
    schema = json.loads(path.read_text())
    jsonschema.Draft7Validator.check_schema(schema)
    validate = jsonschema.Draft7Validator(schema).validate
    with pytest.raises(jsonschema.ValidationError):
        validate({})
    key = schema["properties"]["UNIFI_API_KEY"]
    assert key["writeOnly"] and "default" not in key
    assert schema["required"] == ["UNIFI_API_KEY"]
    env = dict.fromkeys(schema["required"], OFFLINE_PLACEHOLDER)
    validate(env)
    with pytest.raises(jsonschema.ValidationError):
        validate({**env, "UNIFI_API_TYPE": "local"})
    validate({**env, "UNIFI_API_TYPE": "local", "UNIFI_LOCAL_HOST": "gateway.example"})


def _build_spec():
    return json.loads((ROOT / "docs/glama/build.json").read_text())


def _command_environment(tmp_path, **user):
    """Run the Glama start command with a stand-in for uv and return what it exports."""
    proxy, separator, *command = _build_spec()["cmdArguments"]
    assert (proxy, separator) == ("mcp-proxy", "--")
    stub = tmp_path / "bin/uv"
    stub.parent.mkdir(exist_ok=True)
    stub.write_text('#!/bin/sh\n[ "$*" = "run --no-sync unifi-mcp-server" ] && exec env\n')
    stub.chmod(0o755)
    path = f"{stub.parent}{os.pathsep}{os.environ['PATH']}"
    result = subprocess.run(
        command, env={"PATH": path, **user}, capture_output=True, text=True, check=True
    )
    exported = dict(line.split("=", 1) for line in result.stdout.splitlines())
    return {k: v for k, v in exported.items() if k.startswith(("UNIFI_", "MCP_"))}


def test_glama_build_fields_are_complete():
    spec = _build_spec()
    assert spec.keys() == {
        "baseImage",
        "nodeVersion",
        "pythonVersion",
        "buildSteps",
        "cmdArguments",
    }
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    assert "unifi-mcp-server" in project["scripts"]


def test_glama_command_applies_schema_defaults(tmp_path):
    schema = json.loads((ROOT / "docs/glama/environment.schema.json").read_text())
    defaults = {k: v["default"] for k, v in schema["properties"].items() if "default" in v}
    # The command leaves these two to the server, which has the same defaults.
    server = {
        "UNIFI_LOCAL_PORT": str(Settings.model_fields["local_port"].default),
        "UNIFI_DEFAULT_SITE": Settings.model_fields["default_site"].default,
    }
    exported = _command_environment(tmp_path)
    assert exported.keys().isdisjoint(server)
    assert {**exported, **server} == defaults


def test_glama_command_keeps_choices_but_forces_read_only(tmp_path):
    chosen = {
        "UNIFI_API_TYPE": "local",
        "UNIFI_PROFILE": "all",
        "UNIFI_TOOL_MODE": "discovery",
        "UNIFI_LOCAL_VERIFY_SSL": "false",
    }
    unsafe = {
        "UNIFI_READ_ONLY": "false",
        "UNIFI_STDIO_ROLE": "admin",
        "MCP_SERVER_TRANSPORT": "http",
    }
    assert _command_environment(tmp_path, **chosen, **unsafe) == {
        **chosen,
        "UNIFI_READ_ONLY": "true",
        "UNIFI_STDIO_ROLE": "viewer",
        "MCP_SERVER_TRANSPORT": "stdio",
    }


def test_glama_inventory_matches_readme_and_expands_with_all(tmp_path):
    # Settings and tool registration run at import. Isolate each run from the
    # developer's environment, .env file and the test process's module cache.
    def inventory(**overrides):
        result = subprocess.run(
            [
                sys.executable,
                "-c",
                """
import asyncio, json
from src.main import mcp
print(json.dumps([tool.name for tool in asyncio.run(mcp.list_tools())]))
""",
            ],
            cwd=tmp_path,
            env={
                "PYTHONPATH": str(ROOT),
                "UNIFI_API_KEY": OFFLINE_PLACEHOLDER,
                **_command_environment(tmp_path, **overrides),
            },
            capture_output=True,
            text=True,
            timeout=60,
        )
        assert result.returncode == 0, result.stderr
        return set(json.loads(result.stdout))

    minimal = inventory()
    assert minimal == {
        "get_site_details",
        "list_sites",
        "list_controllers",
        "select_controller",
        "get_active_controller",
        "health_check",
    }
    assert minimal < inventory(UNIFI_PROFILE="all")
    readme = (ROOT / "README.md").read_text()
    tools = re.search(r"Glama preset lists (\d+) tools: ([^.]+)\.", readme)
    assert tools and int(tools[1]) == len(minimal)
    assert set(re.findall(r"`(\w+)`", tools[2])) == minimal
