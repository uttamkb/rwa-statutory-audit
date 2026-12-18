#!/bin/sh
# On-demand release build script for BOTH macOS (.dmg) and Windows (.exe via GitHub Actions).
# Run ONLY when explicitly releasing a new version — never during routine dev iterations.

set -eu

REPO_ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$REPO_ROOT"

# Prefer the Python 3.12 env (has RapidOCR/onnxruntime for offline photo OCR), same as CI
VENV=backend/.venv
[ -x backend/.venv312/bin/python ] && VENV=backend/.venv312

echo "==> 1/5 Running backend & frontend unit tests..."
$VENV/bin/python -m pytest backend/tests -q
npm --prefix frontend test -- --run

echo "==> 2/5 Building React frontend production bundle..."
npm --prefix frontend run build

echo "==> 3/5 Building macOS PyInstaller sidecar & DMG..."
$VENV/bin/python desktop/scripts/build_sidecar.py
npm --prefix desktop run dist:mac

echo "==> 4/5 Pushing main & triggering GitHub Actions Windows (.exe) build..."
git push origin main
if command -v gh >/dev/null 2>&1; then
  RUN_ID=$(gh run list --branch main --limit 1 --json databaseId --jq '.[0].databaseId')
  echo "Watching GitHub Actions run $RUN_ID..."
  gh run watch "$RUN_ID" --exit-status || true
  echo "==> 5/5 Downloading Windows installer artifact into desktop/dist/..."
  gh run download "$RUN_ID" -n rwa-audit-installer-windows-latest -D desktop/dist
else
  echo "gh CLI not found; download rwa-audit-installer-windows-latest from GitHub Actions."
fi

ls -lh desktop/dist/*.dmg desktop/dist/*.exe 2>/dev/null || true
