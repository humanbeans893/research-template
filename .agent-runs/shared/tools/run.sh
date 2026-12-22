#!/usr/bin/env bash
# Run a ledger tool in a throwaway container: no network, only the ledger writable, and the
# repository and the transcript stores read-only at their host paths.
# usage: bash .agent-runs/shared/tools/run.sh read_session.py WORD... [--last N]
set -euo pipefail

tools=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
ledger=$(cd "$tools/../.." && pwd)
repo=$(dirname "$ledger")
mounts=(--mount "type=bind,source=$repo,target=$repo,readonly" --mount "type=bind,source=$ledger,target=$ledger")
for store in "$HOME"/.claude*/projects "$HOME"/.codex/{sessions,archived_sessions,session_index.jsonl}; do
  if [[ -e $store ]]; then mounts+=(--mount "type=bind,source=$store,target=$store,readonly"); fi
done
# Python 3.14 and later can read the transcripts that Codex has compressed. The CPU limit and the unique
# name are for the other agents whose containers run on the same host.
exec docker run --rm --network none --cpus 2 --name "agent-ledger-$$-$RANDOM" \
  -u "$(id -u):$(id -g)" -e HOME="$HOME" -w "$repo" \
  "${mounts[@]}" python:3-alpine python3 -B "$tools/$1" "${@:2}"
