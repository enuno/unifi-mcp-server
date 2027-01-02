"""Supply-chain trust boundaries for CI and tagged releases."""

import re
import tomllib
from pathlib import Path

import pytest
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


def test_workflow_tokens_are_read_only_by_default():
    """Each job asks for the writes it needs, so a new job starts without any."""
    for path in WORKFLOWS.glob("*.yml"):
        permissions = yaml.safe_load(path.read_text()).get("permissions")
        assert isinstance(permissions, dict), f"{path.name} sets no default permissions"
        assert "write" not in permissions.values(), path.name


def test_only_scanners_can_write_security_events():
    jobs = yaml.safe_load((WORKFLOWS / "security.yml").read_text())["jobs"]
    uploads = {
        name
        for name, job in jobs.items()
        if any(
            re.match(r"github/codeql-action/(analyze|upload-sarif)@", step.get("uses", ""))
            for step in job["steps"]
        )
    }
    allowed = {
        name
        for name, job in jobs.items()
        if job.get("permissions", {}).get("security-events") == "write"
    }
    assert uploads == allowed
    assert uploads == {"codeql", "bandit-scan", "trivy-scan", "docker-scan", "osv-scanner"}
    # A job-level block drops every scope it does not list.
    assert all(jobs[name]["permissions"]["contents"] == "read" for name in allowed)


def test_mcp_floor_excludes_known_vulnerable_versions():
    """1.30.0 is the first 1.x release with every published fix; 2.x drops imports we use."""
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    assert "mcp[cli]>=1.30.0,<2" in project["dependencies"]
    # OSV Scanner 1.9.0 reads ">=1.30.0,<2" as one version and reports fixed flaws.
    for skills in (".agents", ".claude"):
        path = ROOT / skills / "skills/mcp-builder/scripts/requirements.txt"
        assert "mcp~=1.30" in path.read_text().splitlines()


def _claude_jobs():
    for path in sorted(WORKFLOWS.glob("*.yml")):
        workflow = yaml.load(path.read_text(), Loader=yaml.BaseLoader)
        for job in workflow["jobs"].values():
            for step in job.get("steps", []):
                if step.get("uses", "").startswith("anthropics/claude-code-action@"):
                    yield path.name, set(workflow["on"]), job, step


def test_claude_jobs_use_only_their_own_limited_token():
    """Without github_token the action swaps an OIDC token for its app's wider token."""
    jobs = list(_claude_jobs())
    assert {name for name, *_ in jobs} == {
        "bug-report-handler.yml",
        "claude-auto-triage.yml",
        "claude-repo-maintainer.yml",
        "claude.yml",
    }
    for name, _, job, step in jobs:
        assert step["with"].get("github_token") == "${{ secrets.GITHUB_TOKEN }}", name
        assert "id-token" not in job["permissions"], name


AUTHOR_OF = {
    "issues": "issue",
    "issue_comment": "comment",
    "pull_request_review_comment": "comment",
    "pull_request_review": "review",
}


def _split_top_level(expression: str, operator: str) -> list[str]:
    """Split on an operator outside parentheses and quoted strings."""
    parts, depth, quoted, start, i = [], 0, False, 0, 0
    while i < len(expression):
        char = expression[i]
        if char == "'":
            quoted = not quoted
        elif not quoted and char in "()":
            depth += 1 if char == "(" else -1
        elif not quoted and depth == 0 and expression.startswith(operator, i):
            parts.append(expression[start:i].strip())
            i += len(operator)
            start = i
            continue
        i += 1
    return [*parts, expression[start:].strip()]


def _author_gate(event: str) -> str:
    return (
        """contains(fromJSON('["OWNER","MEMBER","COLLABORATOR"]'), """
        f"github.event.{AUTHOR_OF[event]}.author_association)"
    )


def _gates_every_event(condition: str, events: set[str]) -> bool:
    """Whether every way to satisfy the condition requires a trusted author."""
    gated = []
    for branch in _split_top_level(" ".join(condition.split()), "||"):
        terms = _split_top_level(branch, "&&")
        if len(terms) == 1 and branch.startswith("(") and branch.endswith(")"):
            terms = _split_top_level(branch[1:-1], "&&")
        # A workflow with one event does not need to name it.
        named = [e for e in events if f"github.event_name == '{e}'" in terms] or (
            list(events) if len(events) == 1 else []
        )
        if len(named) != 1 or _author_gate(named[0]) not in terms:
            return False
        gated += named
    return sorted(gated) == sorted(events)


def test_claude_jobs_only_read_text_from_trusted_authors():
    """Each event must check the author of the text it delivers, not just any author."""
    for name, events, job, _ in _claude_jobs():
        events -= {"schedule", "workflow_dispatch"}
        if events:
            assert _gates_every_event(job.get("if", ""), events), name


@pytest.mark.parametrize(
    "condition",
    [
        "",
        "always()",
        f"{_author_gate('issues')} || always()",
        f"github.event_name == 'issues' && {_author_gate('issues')} || always()",
        f"github.event_name == 'issues' && ({_author_gate('issues')} || always())",
        f"!{_author_gate('issues')}",
        _author_gate("issue_comment"),
    ],
)
def test_author_gate_check_rejects_ways_around_it(condition):
    assert not _gates_every_event(condition, {"issues"})


def test_author_gate_check_needs_the_right_author_for_each_event():
    def branch(event, author):
        return f"(github.event_name == '{event}' && {_author_gate(author)})"

    events = {"issues", "issue_comment"}
    issues, comment = branch("issues", "issues"), branch("issue_comment", "issue_comment")
    assert _gates_every_event(f"{issues} || {comment}", events)
    assert not _gates_every_event(issues, events)
    assert not _gates_every_event(f"{issues} || {issues}", events)
    assert not _gates_every_event(f"{issues} || {branch('issue_comment', 'issues')}", events)


def _unpinned_actions(text: str) -> list[str]:
    """Return actions without a commit and a readable version, however they are written."""
    unpinned = []
    for job in yaml.safe_load(text)["jobs"].values():
        for item in [job, *job.get("steps", [])]:
            uses = item.get("uses")
            if uses is None or uses.startswith("./"):
                continue
            lines = [line for line in text.splitlines() if uses in line]
            if not re.search(r"@[0-9a-f]{40}$", uses) or not all(
                re.search(re.escape(uses) + r"[\"']? # v\d+\.\d+\.\d+$", line) for line in lines
            ):
                unpinned.append(uses)
    return unpinned


def test_actions_are_pinned_to_a_commit_with_a_readable_version():
    """A tag can be moved to other code; Dependabot updates the commit and comment."""
    for path in sorted(WORKFLOWS.glob("*.yml")):
        assert _unpinned_actions(path.read_text()) == [], path.name


@pytest.mark.parametrize(
    "step",
    [
        "- uses: a/b@v1",
        "-   uses: a/b@v1",
        '- "uses": a/b@v1',
        "- {uses: a/b@v1}",
        "- uses: a/b",
        "- uses: docker://alpine:3",
        f"- uses: a/b@{'0' * 40}",
    ],
)
def test_action_pin_check_rejects_every_spelling(step):
    assert _unpinned_actions(f"jobs:\n  x:\n    steps:\n      {step}\n")


_DOWNLOAD = r"\b(?:curl|wget)\b"
_SHELL = r"(?:\S*/)?(?:ba|da|z|k)?sh\b"
UNPINNED_INSTALL = re.compile(
    rf"{_DOWNLOAD}[^\n;]*\|\s*(?:sudo\s+(?:-\S+\s+)*)?(?:env\s+)?{_SHELL}"
    rf"|{_SHELL}[^\n;|]*(?:<\(|\$\(|`)\s*{_DOWNLOAD}"
    r"|\bpip3? install\b[^\n;&|]*[\s\"'](?:uv|interrogate|detect-secrets|bandit)(?![\w.-]|[^\s]*==)"
)


def _runs_unpinned_installer(script: str) -> bool:
    return bool(UNPINNED_INSTALL.search(re.sub(r"\\\n\s*", " ", script)))


def test_workflows_do_not_run_unpinned_installers():
    for path in sorted(WORKFLOWS.glob("*.yml")):
        for job in yaml.safe_load(path.read_text())["jobs"].values():
            for step in job.get("steps", []):
                assert not _runs_unpinned_installer(step.get("run", "")), path.name
                if step.get("uses", "").startswith("astral-sh/setup-uv@"):
                    assert step.get("with", {}).get("version") == "0.14.0", path.name


@pytest.mark.parametrize(
    "script",
    [
        "curl -LsSf https://x/install.sh | sh",
        "curl -LsSf https://x/install.sh \\\n  | bash -s -- -y",
        "wget -qO- https://x | bash",
        "curl https://x | sudo -E bash",
        "curl https://x | /bin/sh",
        "bash <(curl -s https://x)",
        'sh -c "$(curl -fsSL https://x)"',
        "pip install uv",
        "pip3 install -U uv",
        "python -m pip install --upgrade 'bandit[sarif]'",
        "pip install requests detect-secrets",
    ],
)
def test_installer_check_rejects_every_spelling(script):
    assert _runs_unpinned_installer(script)


@pytest.mark.parametrize(
    "script",
    [
        "curl -fsSL https://x -o tool.tar.gz\nsha256sum --check sums",
        "curl -s https://x | tar xz",
        "pip install uv==0.14.0",
        "pip install uvicorn",
    ],
)
def test_installer_check_allows_verified_or_pinned_downloads(script):
    assert not _runs_unpinned_installer(script)


def _base_images(dockerfile: str) -> list[str]:
    """Return external base images, skipping flags, earlier stages and scratch."""
    images, stages = [], {"scratch"}
    for line in re.sub(r"\\\n\s*", " ", dockerfile).splitlines():
        words = line.split()
        if not words or words[0].upper() != "FROM":
            continue
        args = [word for word in words[1:] if not word.startswith("--")]
        if args[0].lower() not in stages:
            images.append(args[0])
        if len(args) == 3:
            stages.add(args[2].lower())
    return images


def test_dockerfile_images_are_pinned_by_digest():
    images = _base_images((ROOT / "Dockerfile").read_text())
    assert images
    assert all(re.search(r":[\w.-]+@sha256:[0-9a-f]{64}$", image) for image in images)
    python = {image for image in images if image.startswith("python:")}
    assert len(python) == 1, "the build and runtime stages must use the same Python image"


def test_base_image_check_reads_every_from_line():
    dockerfile = "FROM --platform=$BUILDPLATFORM a:1 AS one\nfrom b:2\nFROM one\nFROM scratch\n"
    assert _base_images(dockerfile) == ["a:1", "b:2"]
