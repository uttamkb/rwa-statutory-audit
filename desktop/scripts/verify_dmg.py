#!/usr/bin/env python3
"""Mount a built macOS .dmg, copy RWA Statutory Audit.app out, and run desktop E2E QA.

Usage:
    python desktop/scripts/verify_dmg.py --dmg desktop/dist/RWA-Statutory-Audit-macos-arm64.dmg
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys
import tempfile


def _attach_dmg(dmg_path: Path) -> Path:
    proc = subprocess.run(
        ["hdiutil", "attach", "-nobrowse", "-readonly", "-plist", str(dmg_path)],
        check=True,
        capture_output=True,
    )
    info = plistlib.loads(proc.stdout)
    for entity in info.get("system-entities", []):
        mount = entity.get("mount-point")
        if mount:
            return Path(mount)
    raise RuntimeError(f"hdiutil attached {dmg_path} but reported no mount-point")


def _detach_dmg(mount_point: Path) -> None:
    subprocess.run(
        ["hdiutil", "detach", str(mount_point), "-force"],
        check=False,
        capture_output=True,
    )


def verify_dmg(dmg_path: Path, repo_root: Path) -> None:
    dmg_path = dmg_path.resolve()
    if not dmg_path.is_file():
        raise FileNotFoundError(f"DMG not found: {dmg_path}")

    mount_point = _attach_dmg(dmg_path)
    try:
        app_src = mount_point / "RWA Statutory Audit.app"
        if not app_src.is_dir():
            raise RuntimeError(f"Missing 'RWA Statutory Audit.app' inside {dmg_path.name}")
        apps_link = mount_point / "Applications"
        if not apps_link.exists() and not apps_link.is_symlink():
            raise RuntimeError(f"Missing Applications symlink inside {dmg_path.name}")

        with tempfile.TemporaryDirectory(prefix="rwa-dmg-verify-") as tmp:
            app_copy = Path(tmp) / "RWA Statutory Audit.app"
            shutil.copytree(app_src, app_copy, symlinks=True)
            # An invalid seal makes macOS call a downloaded app "damaged"
            subprocess.run(["codesign", "--verify", "--deep", "--strict", str(app_copy)], check=True)
            exe = app_copy / "Contents" / "MacOS" / "RWA Statutory Audit"
            if not exe.is_file():
                raise RuntimeError(f"Packaged macOS executable missing at {exe}")

            env = dict(os.environ)
            env["RWA_QA_PACKAGED_APP"] = str(exe)
            env["RWA_QA_REQUIRE_PACKAGED"] = "1"
            env["RWA_QA_REQUIRE_OCR"] = "1"
            subprocess.run(
                ["npm", "--prefix", str(repo_root / "frontend"), "run", "test:desktop"],
                cwd=str(repo_root),
                env=env,
                check=True,
            )
    finally:
        _detach_dmg(mount_point)


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify a built macOS .dmg installer end-to-end.")
    parser.add_argument("--dmg", required=True, type=Path, help="Path to built .dmg file.")
    args = parser.parse_args()
    repo_root = Path(__file__).resolve().parents[2]
    verify_dmg(args.dmg, repo_root)
    print(f"DMG verification passed: {args.dmg.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
