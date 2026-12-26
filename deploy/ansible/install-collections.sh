#!/usr/bin/env bash
# CI only: prefer validated local collections, then the pinned wheel, then Galaxy.
set -euo pipefail

checker=$(dirname "${BASH_SOURCE[0]}")/check-collections.py
if [[ -d ./collections/ansible_collections ]] && python "$checker" ./collections; then
    exit 0
fi

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
log=$work/galaxy.log

# Never let a stale cache or an incomplete bundle influence Galaxy resolution.
publish() {
    mkdir -p ./collections
    rm -rf ./collections/ansible_collections
    mv "$1/ansible_collections" ./collections/
    python "$checker" ./collections
}

if pip install --no-deps --no-compile --only-binary=:all: \
    "ansible==${ANSIBLE_BUNDLE_VERSION:-10.7.0}" --target "$work/bundle" &&
    python "$checker" "$work/bundle" "$work/seed"; then
    publish "$work/seed"
    exit 0
fi

echo 'No valid bundle; falling back to Galaxy' >&2
for attempt in 1 2 3; do
    if ansible-galaxy collection install -r requirements.yml -p "$work/galaxy" 2>"$log"; then
        cat "$log" >&2
        python "$checker" "$work/galaxy"
        publish "$work/galaxy"
        exit 0
    else
        rc=$?
    fi
    cat "$log" >&2
    # Only retry fatal transport diagnostics, not warnings or version numbers.
    transient='HTTP (Code: |Error )(429|500|502|503|504)\b'
    transient+='|temporary failure in name resolution|timed out|(connection|read) timeout|connection reset by peer'
    if (( attempt == 3 )) || ! grep -Eiq "^ERROR! .*($transient)" "$log"; then
        exit "$rc"
    fi
    delay=$((attempt * 10))
    echo "Galaxy install failed (attempt $attempt/3); retrying in ${delay}s" >&2
    sleep "$delay"
done
