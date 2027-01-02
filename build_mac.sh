#!/usr/bin/env bash
set -euo pipefail
trap 'echo "Mac build failed at line $LINENO. No installer was published." >&2' ERR

if [[ "$(uname -s)" != "Darwin" ]]; then
  echo "This script requires macOS." >&2
  exit 1
fi

root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
cd "$root"

for command in node npm codesign; do
  if ! command -v "$command" >/dev/null 2>&1; then
    echo "Missing $command. Complete the desktop development setup first." >&2
    exit 1
  fi
done

python="$root/backend/.venv/bin/python"
if [[ -x "$root/backend/.venv312/bin/python" ]]; then
  python="$root/backend/.venv312/bin/python"
fi
if [[ ! -x "$python" || ! -d frontend/node_modules || ! -d desktop/node_modules ]]; then
  echo "Backend virtualenv or frontend/desktop dependencies are missing. Complete development setup first." >&2
  exit 1
fi

architecture="$("$python" -c 'import platform; print(platform.machine())')"
case "$architecture" in
  arm64) architecture=arm64; app_directory=mac-arm64 ;;
  x86_64) architecture=x64; app_directory=mac ;;
  *) echo "Unsupported Python architecture: $architecture" >&2; exit 1 ;;
esac

echo "1/5 Building the frontend..."
npm --prefix frontend run build
echo "2/5 Bundling the Python backend with offline OCR..."
"$python" desktop/scripts/build_sidecar.py
echo "3/5 Checking the bundled backend..."
"$python" desktop/scripts/smoke_sidecar.py --binary desktop/resources/backend/rwa-audit-backend --static-dir frontend/dist

mkdir -p desktop/dist
output="$(mktemp -d "$root/desktop/dist/local-mac-XXXXXX")"
echo "4/5 Building the $architecture DMG..."
npm --prefix desktop run dist:mac -- "--$architecture" --publish never "--config.directories.output=$output"
echo "5/5 Verifying the app signature..."
codesign --verify --deep --strict "$output/$app_directory/RWA Statutory Audit.app"

shopt -s nullglob
installers=("$output"/*.dmg)
if [[ ${#installers[@]} -eq 0 ]]; then
  echo "Packaging finished without creating a DMG." >&2
  exit 1
fi
printf '\nDMG ready: %s\n' "${installers[@]}"
echo "Local build only; nothing was uploaded or published."
