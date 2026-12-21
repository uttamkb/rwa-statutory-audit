#!/bin/sh
# Update the Sanvi project knowledge base and optional CodeGraph index.
# Supports --hook mode for Antigravity lifecycle hooks (reads stdin, emits {} on stdout).

set -eu

HOOK_MODE=0
FORCE_FLAG=""

for arg in "$@"; do
  case "$arg" in
    --hook) HOOK_MODE=1 ;;
    --force) FORCE_FLAG="--force" ;;
  esac
done

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
REPO_ROOT=$(CDPATH= cd -- "$SCRIPT_DIR/.." && pwd)

if [ "$HOOK_MODE" -eq 1 ]; then
  # Drain hook stdin payload so parent pipe never gets SIGPIPE
  cat >/dev/null 2>&1 || true
  python3 "$REPO_ROOT/scripts/generate_kb.py" --quiet $FORCE_FLAG >/dev/null 2>&1 || true
  if [ -d "$REPO_ROOT/.codegraph" ] && command -v codegraph >/dev/null 2>&1; then
    (cd "$REPO_ROOT" && codegraph sync >/dev/null 2>&1) || true
  fi
  printf '{}\n'
  exit 0
fi

python3 "$REPO_ROOT/scripts/generate_kb.py" $FORCE_FLAG
if [ -d "$REPO_ROOT/.codegraph" ] && command -v codegraph >/dev/null 2>&1; then
  (cd "$REPO_ROOT" && codegraph sync) || {
    printf 'Warning: CodeGraph sync failed. Run `codegraph sync \"%s\"` to retry.\\n' "$REPO_ROOT" >&2
  }
elif [ -d "$REPO_ROOT/.codegraph" ]; then
  printf 'Warning: CodeGraph CLI is unavailable; install it and run `codegraph sync \"%s\"`.\\n' "$REPO_ROOT" >&2
fi
