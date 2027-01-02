"""Keep Alpine upgrades fresh without rebuilding the Python builder on every retry."""

from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]
REFRESH = "RUNTIME_APK_REFRESH=${{ github.run_id }}-${{ github.run_attempt }}"


def test_refresh_key_scoped_to_runtime_upgrade():
    dockerfile = (ROOT / "Dockerfile").read_text()
    before, upgrade = dockerfile.split("RUN apk upgrade", 1)
    assert before.rstrip().endswith("ARG RUNTIME_APK_REFRESH")
    assert before.rindex("FROM ") < before.index("ARG RUNTIME_APK_REFRESH")
    assert "sqlite-libs" in upgrade.splitlines()[0]


@pytest.mark.parametrize("workflow, expected", [("ci", 1), ("security", 1), ("release", 4)])
def test_cached_builds_refresh_runtime_per_attempt(workflow, expected):
    spec = yaml.safe_load((ROOT / ".github/workflows" / f"{workflow}.yml").read_text())
    builds = [
        step["with"]
        for job in spec["jobs"].values()
        for step in job.get("steps", [])
        if step.get("uses", "").startswith("docker/build-push-action@")
    ]
    assert len(builds) == expected
    for build in builds:
        args = build.get("build-args", "").splitlines()
        assert [arg for arg in args if arg.startswith("RUNTIME_APK_REFRESH=")] == [REFRESH]
    if workflow == "release":
        for scan, push in (builds[:2], builds[2:]):
            assert scan["push"] is False and push["push"] is True
            assert scan["build-args"] == push["build-args"]
        assert "EXTRAS=fleet" in builds[-1]["build-args"]
