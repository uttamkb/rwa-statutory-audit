"""Cross-platform PyInstaller build script for the RWA Audit FastAPI sidecar."""

from __future__ import annotations

from pathlib import Path
import os
import subprocess
import sys


def main():
    repo_root = Path(__file__).resolve().parents[2]
    entry_py = repo_root / "backend" / "rwa_audit" / "api" / "entry.py"
    out_dir = repo_root / "desktop" / "resources" / "backend"
    work_dir = repo_root / "desktop" / "build" / "pyinstaller"
    cache_dir = repo_root / "desktop" / "build" / "pyinstaller_cache"
    out_dir.mkdir(parents=True, exist_ok=True)
    cache_dir.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env["PYINSTALLER_CONFIG_DIR"] = str(cache_dir)

    # Offline OCR: pre-fetch RapidOCR models into the package dir so they are bundled
    # (the installed app must never need the internet to read receipts).
    ocr_args: list[str] = []
    try:
        subprocess.run(
            [sys.executable, "-c", "from rapidocr import RapidOCR; RapidOCR()"],
            check=True,
            env=env,
        )
        ocr_args = ["--collect-all", "rapidocr", "--collect-all", "onnxruntime"]
        print("RapidOCR models ready - bundling offline OCR")
    except (subprocess.CalledProcessError, OSError):
        if "--allow-no-ocr" not in sys.argv and os.environ.get("RWA_ALLOW_NO_OCR") != "1":
            sys.exit(
                "ERROR: RapidOCR is not importable in this Python "
                f"({sys.version.split()[0]}), so the installer would ship WITHOUT receipt OCR.\n"
                "Use Python 3.11-3.13 and `pip install -e 'backend[ocr]'`, "
                "or pass --allow-no-ocr to build without it on purpose."
            )
        print("WARNING: building WITHOUT photo OCR (--allow-no-ocr)")

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--onefile",
        "--name",
        "rwa-audit-backend",
        "--distpath",
        str(out_dir),
        "--workpath",
        str(work_dir),
        "--specpath",
        str(work_dir),
        "--hidden-import",
        "uvicorn.logging",
        "--hidden-import",
        "uvicorn.loops.auto",
        "--hidden-import",
        "uvicorn.protocols.http.auto",
        "--hidden-import",
        "uvicorn.lifespan.on",
        "--hidden-import",
        "googleapiclient.discovery",
        "--hidden-import",
        "googleapiclient.http",
        "--hidden-import",
        "google_auth_oauthlib.flow",
        "--hidden-import",
        "google.auth.transport.requests",
        "--hidden-import",
        "google.oauth2.credentials",
        "--collect-data",
        "googleapiclient",
        *ocr_args,
        str(entry_py),
    ]
    print("Running:", " ".join(cmd))
    subprocess.run(cmd, check=True, env=env)
    print(f"Sidecar built into {out_dir}")


if __name__ == "__main__":
    main()
