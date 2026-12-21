#!/bin/sh
set -eu

REPO_ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$REPO_ROOT"

CURRENT_HOOKS_PATH=$(git config --local --get core.hooksPath 2>/dev/null || true)
if [ -n "$CURRENT_HOOKS_PATH" ] && [ "$CURRENT_HOOKS_PATH" != ".githooks" ]; then
  printf 'Refusing to replace existing core.hooksPath: %s\n' "$CURRENT_HOOKS_PATH" >&2
  exit 1
fi

git config --local core.hooksPath .githooks
printf 'Enabled project Git hooks from .githooks.\n'
printf 'The post-commit hook refreshes the knowledge base and CodeGraph index.\n'
printf 'Disable with: git config --local --unset core.hooksPath\n'
