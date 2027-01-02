# Release Process

This document describes the release process for the UniFi MCP Server.

## Overview

Releases are published through GitHub Actions with optional manual steps for package registries. The process is intentionally lightweight so it can support frequent patch releases and larger roadmap milestones.

## Release workflow

### Prepare the release PR

Update the package version, runtime version, lockfile, MCP and
plugin manifests, and Helm `appVersion`. Increment the chart version separately.
Move unreleased notes into a dated section and update the comparison links,
README, documentation homepage and pinned install examples. From the repo root:

```bash
uv lock
uv sync --locked --python 3.12 --extra dev --extra fleet
.venv/bin/python scripts/generate_agent_card.py
.venv/bin/python scripts/generate_skills_manifest.py
.venv/bin/python scripts/validate_plugins.py
uv build
```

Review the lockfile for unrelated upgrades. Verify the package versions, run the
checklist below, and merge the reviewed PR before tagging the approved commit.

### 1. Tag the release

Create and push a semantic version tag for the version you are shipping:

```bash
tag="v${VERSION:?Set the reviewed package version without v}"
git tag -a "$tag" "${APPROVED_SHA:?Set the reviewed merge commit}" -m "Release $tag"
git push origin "refs/tags/$tag"
```

Tagging rules:
- Use semantic versioning: `vMAJOR.MINOR.PATCH`
- Prefix every tag with `v`
- Match the tag to the version recorded in `pyproject.toml` and the release notes

### 2. GitHub Actions validation

After the tag is pushed, the release workflow should:

1. Run the full test suite
2. Run the security scans
3. Build multi-arch Docker images
4. Publish container images to GitHub Container Registry
5. Create the GitHub release entry
6. Publish the wheel and sdist to PyPI using the configured release token
7. Generate or attach release notes
8. Publish the MCP Registry listing after PyPI succeeds

### 3. Publication and verification

Images are built, scanned and pushed first. The `attest` job then signs the
release files and image indexes, and PyPI and the GitHub release wait for it. A
failed image scan therefore stops the PyPI upload too. Check each registry before retrying a partial release. Do not upload a second copy from a
workstation.

#### PyPI

PyPI publication is performed by `pypa/gh-action-pypi-publish` with the
repository Actions secret `PYPI_RELEASE_KEY`, whose value is maintained in the
Bitwarden secrets project. The workflow uses the PyPI token as `__token__` and
publishes only after the release files are signed and verified. If PyPI trusted
publishing is configured later, replace the token inputs with OIDC and remove
the secret after verifying the new publisher claims.

#### Docker images

```bash
docker pull ghcr.io/enuno/unifi-mcp-server:latest
docker pull ghcr.io/enuno/unifi-mcp-server:${VERSION:?Set the package version}        # semver tags have no leading v
docker pull ghcr.io/enuno/unifi-mcp-server:${VERSION:?Set the package version}-fleet  # with the fleet extras (amd64, arm64)
```

#### Provenance and SBOMs

The `attest` job signs build provenance for the wheel, sdist and both SBOM files,
ties the Python SBOM to the wheel and sdist, and signs each pushed image index.
The index covers the SBOM and provenance BuildKit stores per platform. The job
verifies the files before anything reaches PyPI. To check a download yourself:

```bash
policy="--repo enuno/unifi-mcp-server --signer-workflow enuno/unifi-mcp-server/.github/workflows/release.yml"
gh attestation verify unifi_mcp_server-*.whl $policy
gh attestation verify unifi_mcp_server-*.whl $policy --predicate-type https://cyclonedx.org/bom
gh attestation verify "oci://ghcr.io/enuno/unifi-mcp-server:${VERSION:?Set the package version}" $policy
```

Releases through 0.17.0 have no attestations.

#### MCP Registry

The release workflow publishes `server.json` after PyPI succeeds, independently
of the GitHub release. The npm metadata wrapper is not required. Set both manifest versions
to the Python package version without `v`. Keep the `mcp-name:` comment in
`README.md`: the Registry checks ownership in the **published** PyPI description.
PyPI distributions through 0.17.0 lack this marker, so `validate` rejects tags
at or below `v0.17.0` before any build or publication. Never retag 0.17.0.
Keep consumer pins and manifests aligned with the published version until the
release PR bumps them together with `pyproject.toml` to 0.17.1 or later.

The pinned `mcp-publisher` uses GitHub Actions OIDC, not a stored token. After
publication, check the exact version and the `pypi` package in the response:

```bash
version=$(python3 -c 'import json; print(json.load(open("server.json"))["version"])')
curl -fsS "https://registry.modelcontextprotocol.io/v0.1/servers/io.github.enuno%2Funifi-mcp-server/versions/$version"
```

For a transient failure, rerun only failed jobs. An identical active listing is
accepted on retry. Do not republish PyPI or replace an existing release tag.

---

## Pre-release checklist

### Code quality
- [ ] All tests pass locally
- [ ] Coverage meets target (≥80%)
- [ ] Linting passes (`ruff`)
- [ ] Type checking passes (`mypy`)
- [ ] Formatting is clean

### Security
- [ ] `bandit` passes
- [ ] Dependency scan is clean
- [ ] Secret scanning is clean
- [ ] Docker image scan is clean

### Documentation
- [ ] `README.md` matches the current release posture
- [ ] `ROADMAP.md` and `TODO.md` match `DEVELOPMENT_PLAN.md`
- [ ] `API.md` and `UNIFI_API.md` match the implemented surface
- [ ] Release notes are written and linked

### Verification
- [ ] Docker image starts successfully
- [ ] MCP inspector or equivalent smoke test passes
- [ ] Real hardware verification is complete when the change affects live device behavior

---

## Post-release verification

After publishing, verify the release artifacts:

- Pull the tagged Docker image and confirm the server starts
- Install the published Python package and confirm the reported version
- Confirm the GitHub release points at the expected commit/tag
- Confirm the release notes describe the shipped changes accurately

---

## Dependency updates

Dependabot opens the update pull requests. Nothing merges them automatically.
`main` only accepts pull requests that pass `Test`, `Build Summary` and
`Security Scan Summary`, and only the Trunk merge queue can merge them. Comment
`/trunk merge` on the pull request to queue it. Direct pushes, force pushes and
deletion are blocked.

Trunk Dynamic CI can skip jobs on a pull request, and a skipped job counts as a
pass, so green checks there do not prove the tests ran. The queue runs them on its
own test pull request before merging.

If Trunk is unavailable, a repository admin can disable the `main - merge through
Trunk only` ruleset in the repository settings. Run `ci.yml` and `security.yml` by
hand on the branch before merging, then turn the ruleset back on.

GitHub auto-merge cannot merge Dependabot pull requests under these rules; they
go through the queue too. Before automating that, give patch updates their own
group: today a pull request can mix minor and patch updates.

## Rollback procedures

If a bad release is published:

1. Delete or retag only if the release has not been broadly consumed
2. Yank the PyPI package if necessary
3. Deprecate or retract the Docker tag if the registry workflow allows it
4. Publish a patch release with the fix and clear notes

---

## Notes

- Keep release steps simple and repeatable.
- Do not hardcode old version numbers into new releases.
- Treat documentation sync as part of release readiness, not an afterthought.
