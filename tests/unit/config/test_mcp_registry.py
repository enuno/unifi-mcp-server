"""Release contract for the public MCP Registry listing."""

import json
import os
import subprocess
import tomllib
from pathlib import Path

import pytest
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
    assert "workflow_dispatch" not in (ROOT / ".github/workflows/release.yml").read_text()
    assert "publish-mcp" in jobs
    job = jobs["publish-mcp"]
    assert job["needs"] == "publish-pypi"
    assert job["permissions"] == {"contents": "read", "id-token": "write"}
    commands = "\n".join(step.get("run", "") for step in job["steps"])
    assert commands.index("sha256sum -c") < commands.index("login github-oidc")
    assert commands.index("login github-oidc") < commands.index("publish --skip-existing")
    assert "publish-mcp" in jobs["notify"]["needs"]


@pytest.mark.parametrize(
    "tag, project, server, package, error",
    [
        ("v0.16.9", "0.16.9", "0.16.9", "0.16.9", "newer than 0.17.0"),
        ("v0.17.0", "0.17.0", "0.17.0", "0.17.0", "newer than 0.17.0"),
        ("v0.17.1", "0.17.1", "0.17.1", "0.17.1", None),
        ("v0.17.1", "0.17.2", "0.17.1", "0.17.1", "pyproject.toml version must match"),
        ("v0.17.1", "0.17.1", "0.17.2", "0.17.1", "MCP server and package versions"),
        ("v0.17.1", "0.17.1", "0.17.1", "0.17.2", "MCP server and package versions"),
        ("v1.2.3-rc1", "1.2.3-rc1", "1.2.3-rc1", "1.2.3-rc1", "Invalid version tag format"),
    ],
)
def test_tag_must_match_manifest_before_publication(tmp_path, tag, project, server, package, error):
    jobs = yaml.safe_load((ROOT / ".github/workflows/release.yml").read_text())["jobs"]
    assert jobs["build-and-test"]["needs"] == "validate"
    step = next(s for s in jobs["validate"]["steps"] if s.get("name") == "Validate version tag")
    manifest = json.loads((ROOT / "server.json").read_text())
    manifest["version"] = server
    manifest["packages"][0]["version"] = package
    (tmp_path / "server.json").write_text(json.dumps(manifest))
    (tmp_path / "pyproject.toml").write_text(f'[project]\nversion = "{project}"\n')
    readme = (ROOT / "README.md").read_text()
    current = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
    marker = f"**Current release: {current}.**"
    assert readme.count(marker) == 1
    (tmp_path / "README.md").write_text(readme.replace(marker, f"**Current release: {project}.**"))
    dockerfile = tmp_path / "docs/glama/Dockerfile"
    dockerfile.parent.mkdir(parents=True)
    image = "FROM ghcr.io/enuno/unifi-mcp-server:"
    source = (ROOT / "docs/glama/Dockerfile").read_text()
    assert source.count(f"{image}{current}\n") == 1
    pinned = source.replace(f"{image}{current}\n", f"{image}{project}\n")
    dockerfile.write_text(pinned)
    result = _run_validation(tmp_path, tag, step)
    if error is None:
        assert result.returncode == 0, result.stderr
        for stale in (source, pinned.replace(project, f"{project}0"), pinned + pinned, ""):
            dockerfile.write_text(stale)
            rejected = _run_validation(tmp_path, tag, step)
            assert rejected.returncode != 0
            assert "Glama Dockerfile image" in rejected.stderr
        dockerfile.write_text(pinned)
        valid = f"**Current release: {project}.**"
        for invalid in ("", "**Current release: 0.17.10.**", valid + "\n" + valid):
            (tmp_path / "README.md").write_text(invalid)
            rejected = _run_validation(tmp_path, tag, step)
            assert rejected.returncode != 0
            assert "README.md current release" in rejected.stderr
    else:
        assert result.returncode != 0
        assert error in result.stdout + result.stderr


def _run_validation(tmp_path, tag, step):
    return subprocess.run(
        ["bash", "-ec", step["run"]],
        cwd=tmp_path,
        env={**os.environ, "GITHUB_REF_NAME": tag},
        capture_output=True,
        text=True,
    )
