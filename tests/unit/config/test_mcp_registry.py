"""Release contract for the public MCP Registry listing."""

import json
import os
import subprocess
import tomllib
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]


def test_registry_advertises_installable_python_release():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    server = json.loads((ROOT / "server.json").read_text())
    assert server["name"] == "io.github.enuno/unifi-mcp-server"
    (package,) = server["packages"]
    assert package["registryType"] == "pypi"
    assert package["identifier"] == project["name"]
    assert package["identifier"] in project["scripts"]
    assert package["version"] == server["version"] == project["version"]
    assert package["transport"] == {"type": "stdio"}
    readme = (ROOT / project["readme"]).read_text()
    assert f"<!-- mcp-name: {server['name']} -->" in readme


def test_release_publishes_after_pypi_with_scoped_oidc():
    jobs = yaml.safe_load((ROOT / ".github/workflows/release.yml").read_text())["jobs"]
    assert "publish-mcp" in jobs
    job = jobs["publish-mcp"]
    assert job["needs"] == "publish-pypi"
    assert job["permissions"] == {"contents": "read", "id-token": "write"}
    commands = "\n".join(step.get("run", "") for step in job["steps"])
    assert commands.index("sha256sum -c") < commands.index("login github-oidc")
    assert commands.index("login github-oidc") < commands.index("publish --skip-existing")
    assert "publish-mcp" in jobs["notify"]["needs"]


def test_tag_must_match_manifest_before_publication():
    jobs = yaml.safe_load((ROOT / ".github/workflows/release.yml").read_text())["jobs"]
    step = next(s for s in jobs["validate"]["steps"] if s.get("name") == "Validate version tag")
    version = json.loads((ROOT / "server.json").read_text())["version"]
    for tag, valid in [(f"v{version}", True), ("v0.0.0", False), ("v1.2.3-rc1", False)]:
        result = subprocess.run(
            ["bash", "-ec", step["run"]], cwd=ROOT, env={**os.environ, "GITHUB_REF_NAME": tag}
        )
        assert (result.returncode == 0) is valid
