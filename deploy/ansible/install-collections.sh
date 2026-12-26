#!/usr/bin/env bash
# CI only: retry Galaxy throttling and temporary server failures, not playbooks.
set -euo pipefail

log=$(mktemp)
trap 'rm -f "$log"' EXIT
for attempt in 1 2 3; do
    if ansible-galaxy collection install -r requirements.yml -p ./collections 2>"$log"; then
        cat "$log" >&2
        exit 0
    else
        rc=$?
    fi
    cat "$log" >&2
    # Match ansible-core's fatal HTTP diagnostic, not warnings or version numbers.
    if (( attempt == 3 )) || ! grep -Eq 'ERROR! .*HTTP (Code: |Error )(429|500|502|503|504)\b' "$log"; then
        exit "$rc"
    fi
    delay=$((attempt * 10))
    echo "Galaxy install failed (attempt $attempt/3); retrying in ${delay}s" >&2
    sleep "$delay"
done
