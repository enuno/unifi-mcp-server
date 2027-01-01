"""Glama admin settings are separate from the repository claim."""

import json
import re
import shlex
import subprocess
import sys
from pathlib import Path

import jsonschema
import pytest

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


def _image_defaults():
    path = ROOT / "docs/glama/Dockerfile"
    assert path.is_file(), "Set actual defaults for the Glama image only"
    lines = path.read_text().replace("\\\n", " ").splitlines()
    args = [arg for line in lines if line.startswith("ENV ") for arg in shlex.split(line)[1:]]
    return dict(arg.split("=", 1) for arg in args)


def test_glama_image_applies_safe_defaults_without_schema_injection():
    defaults = _image_defaults()
    schema = json.loads((ROOT / "docs/glama/environment.schema.json").read_text())
    assert defaults == {
        key: spec["default"] for key, spec in schema["properties"].items() if "default" in spec
    }
    assert defaults["UNIFI_PROFILE"] == "minimal"
    assert defaults["UNIFI_READ_ONLY"] == "true"
    assert defaults["UNIFI_STDIO_ROLE"] == "viewer"
    assert defaults["MCP_SERVER_TRANSPORT"] == "stdio"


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
                **_image_defaults(),
                **overrides,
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
