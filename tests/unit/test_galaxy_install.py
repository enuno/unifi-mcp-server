"""Exercise the CI installer with shell doubles, never the real Galaxy CLI."""

import subprocess
from pathlib import Path

import pytest

ANSIBLE = Path(__file__).resolve().parents[2] / "deploy" / "ansible"


@pytest.mark.parametrize(
    ("status", "failures", "expected", "delays"),
    [(503, 0, 0, []), (503, 2, 0, [10, 20]), (502, 3, 17, [10, 20]), (403, 1, 17, [])],
)
def test_install_collections(status, failures, expected, delays):
    result = subprocess.run(
        [
            "bash",
            "-c",
            """
            ansible-galaxy() {
                echo "$*"
                if (( failures > 0 )); then
                    (( failures-- ))
                    echo "ERROR! Galaxy (HTTP Code: $status, Message: unavailable)" >&2
                    return 17
                fi
            }
            sleep() { echo "sleep $1"; }
            status=$1 failures=$2
            source ./install-collections.sh
            """,
            "test",
            str(status),
            str(failures),
        ],
        cwd=ANSIBLE,
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == expected, result.stderr
    assert (
        result.stdout.count("collection install -r requirements.yml -p ./collections")
        == len(delays) + 1
    )
    assert [line for line in result.stdout.splitlines() if line.startswith("sleep ")] == [
        f"sleep {delay}" for delay in delays
    ]
