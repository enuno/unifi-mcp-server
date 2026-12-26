"""Exercise the CI installer against local trees and shell doubles only."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ANSIBLE = Path(__file__).resolve().parents[2] / "deploy" / "ansible"


def collection(root, namespace, name, version):
    directory = root / "ansible_collections" / namespace / name
    modules = directory / "plugins" / "modules"
    modules.mkdir(parents=True, exist_ok=True)
    required = {
        "community.docker": ("docker_container", "docker_network", "docker_image"),
        "ansible.posix": ("synchronize",),
    }
    for module in (*required.get(f"{namespace}.{name}", ()), "unrelated"):
        (modules / f"{module}.py").write_text("pass\n")
    info = {"namespace": namespace, "name": name, "version": version}
    (directory / "MANIFEST.json").write_text(json.dumps({"collection_info": info}))
    return directory


def populate(root):
    collection(root, "community", "docker", "3.13.3")
    collection(root, "ansible", "posix", "1.6.2")


@pytest.fixture
def project(tmp_path):
    shutil.copy(ANSIBLE / "requirements.yml", tmp_path)
    populate(tmp_path / "galaxy")
    return tmp_path


def install(project, diagnostic="", failures=0):
    return subprocess.run(
        [
            "bash",
            "-c",
            """
            pip() {
                echo "pip $*"
                [[ -d bundle ]] || return 1
                cp -r bundle/. "${!#}"
            }
            ansible-galaxy() {
                echo "$*"
                if (( failures > 0 )); then
                    (( failures-- ))
                    echo "$diagnostic" >&2
                    return 17
                fi
                cp -r galaxy/. "${!#}"
            }
            sleep() { echo "sleep $1"; }
            diagnostic=$1 failures=$2
            source "$3"
            """,
            "test",
            diagnostic,
            str(failures),
            str(ANSIBLE / "install-collections.sh"),
        ],
        cwd=project,
        text=True,
        capture_output=True,
        check=False,
    )


@pytest.mark.parametrize(
    ("diagnostic", "failures", "expected", "delays"),
    [
        ("ERROR! HTTP Code: 503", 0, 0, []),
        ("ERROR! HTTP Code: 503", 2, 0, [10, 20]),
        ("ERROR! HTTP Error 502", 3, 17, [10, 20]),
        ("ERROR! Galaxy (HTTP Code: 429, Message: busy)", 1, 0, [10]),
        ("ERROR! HTTP Error 500: Internal Server Error", 1, 0, [10]),
        ("ERROR! HTTP Error 504: Gateway Timeout", 1, 0, [10]),
        ("ERROR! Temporary failure in name resolution", 1, 0, [10]),
        ("ERROR! Connection timeout", 1, 0, [10]),
        ("ERROR! The read operation timed out", 1, 0, [10]),
        ("ERROR! Connection reset by peer", 1, 0, [10]),
        ("ERROR! HTTP Code: 403", 1, 17, []),
        ("ERROR! HTTP Error 404", 1, 17, []),
        ("ERROR! invalid timeout value", 1, 17, []),
        ("ERROR! HTTP Code: 5030", 1, 17, []),
        ("ERROR! invalid collection version 3.503.1", 1, 17, []),
        ("[WARNING]: HTTP Error 503\nERROR! invalid requirements", 1, 17, []),
    ],
)
def test_install_collections(project, diagnostic, failures, expected, delays):
    result = install(project, diagnostic, failures)
    assert result.returncode == expected, result.stderr
    assert result.stdout.count("collection install -r requirements.yml -p ") == len(delays) + 1
    assert [line for line in result.stdout.splitlines() if line.startswith("sleep ")] == [
        f"sleep {delay}" for delay in delays
    ]
    if failures:
        assert diagnostic in result.stderr


def test_valid_cache_is_offline(project):
    populate(project / "collections")
    result = install(project)
    assert result.returncode == 0, result.stderr
    assert "pip " not in result.stdout
    assert "collection install" not in result.stdout


@pytest.mark.parametrize("defect", ["missing", "empty"])
@pytest.mark.parametrize(
    ("collection_path", "module"),
    [
        ("community/docker", "docker_container.py"),
        ("community/docker", "docker_network.py"),
        ("community/docker", "docker_image.py"),
        ("ansible/posix", "synchronize.py"),
    ],
)
def test_partial_cache_is_repaired(project, collection_path, module, defect):
    cache = project / "collections"
    populate(cache)
    plugin = cache / "ansible_collections" / collection_path / "plugins/modules" / module
    if defect == "missing":
        plugin.unlink()
    else:
        plugin.write_bytes(b"")
    populate(project / "bundle")
    result = install(project)
    assert result.returncode == 0, result.stderr
    assert "ansible==10.7.0" in result.stdout
    assert "collection install" not in result.stdout
    assert plugin.read_bytes()


@pytest.mark.parametrize("defect", ["empty", "missing", "old", "new", "malformed", "identity"])
def test_bundle_repairs_cache_without_galaxy(project, defect):
    cache = project / "collections"
    if defect != "empty":
        collection(cache, "community", "docker", "3.13.3")
    if defect not in ("empty", "missing"):
        version = {"old": "1.5.9", "new": "2.0.0"}.get(defect, "1.6.2")
        manifest = collection(cache, "ansible", "posix", version) / "MANIFEST.json"
        if defect == "malformed":
            manifest.write_text("{")
        if defect == "identity":
            manifest.write_text(manifest.read_text().replace("posix", "other"))
    populate(project / "bundle")
    collection(project / "bundle", "other", "extra", "1.0.0")
    result = install(project)
    assert result.returncode == 0, result.stderr
    assert "ansible==10.7.0" in result.stdout
    assert "collection install" not in result.stdout
    assert not (cache / "ansible_collections" / "other").exists()
    cached = install(project)
    assert cached.returncode == 0, cached.stderr
    assert "pip " not in cached.stdout
    assert "collection install" not in cached.stdout


def test_invalid_bundle_falls_back_and_revalidates_galaxy(project):
    populate(project / "bundle")
    collection(project / "bundle", "community", "docker", "4.0.0")
    collection(project / "galaxy", "ansible", "posix", "1.5.0")
    result = install(project)
    assert result.returncode != 0
    assert result.stdout.count("collection install") == 1
    assert "1.5.0" in result.stderr


def test_new_requirement_missing_from_all_sources_fails_closed(project):
    with (project / "requirements.yml").open("a") as requirements:
        requirements.write('  - name: extra.required\n    version: ">=1.0.0"\n')
    populate(project / "collections")
    populate(project / "bundle")
    result = install(project)
    assert result.returncode != 0
    assert "extra/required" in result.stderr
    assert result.stdout.count("collection install") == 1
