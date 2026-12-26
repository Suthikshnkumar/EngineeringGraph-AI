#!/usr/bin/env bash
# Run from any directory. Requires official PLE checkout and configured proxy.
set -euo pipefail
ENTRY="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PLE="${1:?Usage: bash scripts/evaluate.sh /path/to/official/ple [eval/run.py flags...]}"
shift
PLE="$(cd "$PLE" && pwd)"
test "$PLE" != "$ENTRY" && test -f "$PLE/eval/run.py"
git -C "$ENTRY" rev-parse --verify HEAD >/dev/null
if [ -n "$(git -C "$ENTRY" status --porcelain)" ]; then
  echo "Commit changes before evaluation." >&2; exit 1
fi
cd "$PLE"
uv run python -m kit check "$ENTRY" --cancel-test
uv run python eval/run.py "$ENTRY" "$@"
uv run python -m kit artifacts "$ENTRY"
echo "Review evaluator results, then commit actual generated artifacts with git add -A; run kit check again."
