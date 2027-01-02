"""Supply-chain trust boundaries for CI and tagged releases."""

import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]
WORKFLOWS = ROOT / ".github/workflows"


def test_scorecard_reports_to_code_scanning_only_on_trusted_events():
    path = WORKFLOWS / "scorecard.yml"
    assert path.exists()
    workflow = yaml.load(path.read_text(), Loader=yaml.BaseLoader)
    assert set(workflow["on"]) == {"push", "schedule"}
    assert workflow["on"]["push"]["branches"] == ["main"]
    job = workflow["jobs"]["scorecard"]
    assert job["permissions"] == {"contents": "read", "security-events": "write"}
    checkout, scan, upload = job["steps"]
    assert checkout["with"]["persist-credentials"] == "false"
    assert scan["uses"].startswith("ossf/scorecard-action@")
    assert scan["with"]["publish_results"] == "false"
    assert upload["uses"].startswith("github/codeql-action/upload-sarif@")
    assert scan["with"]["results_file"] == upload["with"]["sarif_file"]
    assert all(re.search(r"@[0-9a-f]{40}$", s["uses"]) for s in job["steps"])


def test_release_signs_exact_files_and_pushed_indexes_before_publication():
    workflow = yaml.safe_load((WORKFLOWS / "release.yml").read_text())
    assert workflow["permissions"] == {"contents": "read"}
    jobs = workflow["jobs"]
    assert "permissions" not in jobs["build-and-test"]
    attest = jobs["attest"]
    assert set(attest["needs"]) == {"build-and-test", "build-docker"}
    assert attest["permissions"] == {
        "contents": "read",
        "attestations": "write",
        "id-token": "write",
    }
    assert jobs["publish-pypi"]["needs"] == "attest"
    assert "attest" in jobs["create-release"]["needs"]
    assert not any(s.get("continue-on-error") for s in attest["steps"])
    actions = [s["uses"] for s in attest["steps"] if "uses" in s]
    assert all(re.fullmatch(r"actions/(download-artifact|attest)@[0-9a-f]{40}", a) for a in actions)
    signed = {
        s["id"]: s["with"]
        for s in attest["steps"]
        if s.get("uses", "").startswith("actions/attest@")
    }
    assert set(signed["files"]["subject-path"].split()) == {
        "dist/*.whl",
        "dist/*.tar.gz",
        "python.cyclonedx.json",
        "sbom.cyclonedx.json",
    }
    assert signed["python"]["sbom-path"] == "python.cyclonedx.json"
    assert set(signed["python"]["subject-path"].split()) == {"dist/*.whl", "dist/*.tar.gz"}
    docker = jobs["build-docker"]
    for image in ("standard", "fleet"):
        push = next(s for s in docker["steps"] if s.get("id") == image)
        assert push["with"]["push"] and push["with"]["sbom"] and push["with"]["provenance"]
        assert docker["outputs"][image] == "${{ steps." + image + ".outputs.digest }}"
        assert signed[image]["subject-digest"] == "${{ needs.build-docker.outputs." + image + " }}"
    verify = attest["steps"][-1]["run"]
    for flag in (
        "--bundle",
        "--source-ref",
        "--source-digest",
        "--signer-workflow",
        "https://cyclonedx.org/bom",
    ):
        assert flag in verify
    publish = jobs["create-release"]["steps"][-1]["run"]
    assert "dist/*.whl dist/*.tar.gz python.cyclonedx.json sbom.cyclonedx.json" in publish


def test_pypi_upload_keeps_the_configured_token():
    """No trusted publisher is set up on PyPI, so OIDC alone would fail the release."""
    jobs = yaml.safe_load((WORKFLOWS / "release.yml").read_text())["jobs"]
    upload = next(
        s for s in jobs["publish-pypi"]["steps"] if "gh-action-pypi-publish" in s.get("uses", "")
    )
    assert upload["with"]["password"] == "${{ secrets.PYPI_RELEASE_KEY }}"
    assert jobs["publish-pypi"]["permissions"] == {}


def test_no_workflow_merges_pull_requests():
    """main is unprotected, so an automatic merge would not wait for the tests."""
    for path in WORKFLOWS.glob("*.yml"):
        text = path.read_text()
        assert "gh pr merge" not in text and "--auto" not in text, path.name
