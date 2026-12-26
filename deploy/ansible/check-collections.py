"""Check only the specified collection tree, never ambient Ansible search paths."""

import json
import re
import shutil
import sys
from pathlib import Path

import yaml
from packaging.specifiers import SpecifierSet
from packaging.version import Version

REQUIRED_MODULES = {
    "community.docker": ("docker_container.py", "docker_network.py", "docker_image.py"),
    "ansible.posix": ("synchronize.py",),
}


def validate(root: Path) -> list[Path]:
    """Return the required directories only if every identity and version matches."""
    requirements = yaml.safe_load(Path("requirements.yml").read_text())["collections"]
    if not requirements:
        raise ValueError("No required collections")
    directories = []
    for requirement in requirements:
        name = requirement["name"]
        if not re.fullmatch(r"\w+\.\w+", name):
            raise ValueError(f"Invalid collection name: {name}")
        directory = root / "ansible_collections" / Path(*name.split("."))
        manifest = json.loads((directory / "MANIFEST.json").read_text())
        info = manifest["collection_info"]
        version = Version(info["version"])
        if f"{info['namespace']}.{info['name']}" != name or version not in SpecifierSet(
            requirement["version"]
        ):
            raise ValueError(f"Unexpected collection for {requirement}: {info['name']} {version}")
        plugins = directory / "plugins"
        if name in REQUIRED_MODULES:
            for filename in REQUIRED_MODULES[name]:
                module = plugins / "modules" / filename
                if not module.is_file() or module.stat().st_size == 0:
                    raise ValueError(f"Missing or empty module: {module}")
        elif not any(p.is_file() and p.stat().st_size for p in plugins.rglob("*.py")):
            raise ValueError(f"Missing plugins for {name}")
        print(f"Verified {name} {version} in {root}")
        directories.append(directory)
    return directories


if __name__ == "__main__":
    try:
        source = Path(sys.argv[1])
        directories = validate(source)
        if len(sys.argv) == 3:
            # Only stage the requested collections, not the entire PyPI bundle.
            for directory in directories:
                shutil.copytree(directory, Path(sys.argv[2]) / directory.relative_to(source))
    except (OSError, KeyError, TypeError, ValueError, yaml.YAMLError) as exc:
        sys.exit(f"Invalid collection tree: {exc}")
