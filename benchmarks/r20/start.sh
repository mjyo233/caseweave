#!/usr/bin/env bash
# Run in a Caseweave clone. Also supports bash -c "$(git show FETCH_HEAD:...)".
set -euo pipefail
umask 077
repo=$(git rev-parse --show-toplevel)
if [[ -n ${BASH_SOURCE[0]:-} ]]; then
  exec python3 -I "$(dirname "${BASH_SOURCE[0]}")/launcher.py" --repo "$repo" "$@"
fi
launcher=$(git show FETCH_HEAD:benchmarks/r20/launcher.py)
exec python3 -I -c "$launcher" --repo "$repo" "$@"
