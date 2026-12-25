"""Check that the frozen sidecar starts with OCR and serves the built frontend."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import subprocess
import tempfile
import time
from urllib.error import URLError
from urllib.request import build_opener, ProxyHandler


def smoke_sidecar(command: list[str], static_dir: Path, timeout: float = 120) -> None:
    opener = build_opener(ProxyHandler({}))
    with tempfile.TemporaryDirectory(prefix="rwa-build-smoke-") as directory:
        data_dir = Path(directory)
        log_path = data_dir / "sidecar.log"
        with log_path.open("wb") as log:
            process = subprocess.Popen(
                [*command, "--port", "0", "--data-dir", str(data_dir), "--static-dir", str(static_dir)],
                stdout=log,
                stderr=subprocess.STDOUT,
            )
            deadline = time.monotonic() + timeout
            try:
                while time.monotonic() < deadline:
                    if process.poll() is not None:
                        raise RuntimeError(f"Frozen sidecar exited before readiness (code {process.returncode})")
                    match = re.search(r"^READY:(\d+)\s*$", log_path.read_text(errors="replace"), re.MULTILINE)
                    if match:
                        base_url = f"http://127.0.0.1:{match[1]}"
                        try:
                            with opener.open(f"{base_url}/health", timeout=2) as response:
                                health = json.load(response)
                        except (URLError, TimeoutError):
                            time.sleep(0.1)
                            continue
                        if not isinstance(health, dict) or health.get("status") != "ok":
                            raise RuntimeError("Frozen sidecar health check failed")
                        if health.get("ocr") != "installed":
                            raise RuntimeError("Frozen sidecar is missing bundled OCR")
                        try:
                            with opener.open(base_url, timeout=2) as response:
                                html = response.read().decode("utf-8")
                        except (URLError, TimeoutError) as exc:
                            raise RuntimeError("Frozen sidecar cannot serve the frontend") from exc
                        if 'id="root"' not in html:
                            raise RuntimeError("Frozen sidecar did not serve the built frontend")
                        return
                    time.sleep(0.1)
                raise RuntimeError(f"Timed out after {timeout:g}s waiting for the frozen sidecar")
            finally:
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait(timeout=10)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path, required=True)
    parser.add_argument("--static-dir", type=Path, required=True)
    args = parser.parse_args()
    if not args.binary.is_file():
        parser.error(f"Sidecar binary not found: {args.binary}")
    if not (args.static_dir / "index.html").is_file():
        parser.error(f"Built frontend not found: {args.static_dir}")
    smoke_sidecar([str(args.binary.resolve())], args.static_dir.resolve())
    print("Frozen sidecar smoke passed: READY, /health, bundled OCR and frontend")


if __name__ == "__main__":
    main()
