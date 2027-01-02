#!/usr/bin/env python3
"""Issue a licence key for one society and financial year (vendor use only).

Usage: python scripts/issue_licence.py --society "Sanvi Apartments" --fy "FY 2026-27" \
           --key-file ~/.sanvi/licence_private.pem
The private key must live OUTSIDE the repository.
Use --output-file to save the licence locally without printing it to workflow logs.
"""

import argparse
import base64
import os
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "backend"))

from cryptography.exceptions import UnsupportedAlgorithm  # noqa: E402
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey  # noqa: E402

from rwa_audit import licensing  # noqa: E402
from rwa_audit.fiscal_year import FiscalYear  # noqa: E402


def issue_for_installer(private_key_pem: bytes, society_name: str, fy: str) -> str:
    if not licensing.normalize_society(society_name):
        raise ValueError("Enter the society name exactly as it appears in the audit workspace.")
    try:
        FiscalYear.from_label(fy)
    except ValueError as error:
        raise ValueError("Enter a valid financial year, for example FY 2026-27.") from error
    try:
        licence = licensing.issue_licence(private_key_pem, society_name, fy)
    except (ValueError, TypeError, UnsupportedAlgorithm) as error:
        raise ValueError("Select the original unencrypted Ed25519 PEM private key.") from error
    public = Ed25519PublicKey.from_public_bytes(base64.b64decode(licensing.PUBLIC_KEY_B64))
    valid, _ = licensing.verify_licence(licence, society_name, fy, public)
    if not valid:
        raise ValueError(
            "The signing key does not match the public key embedded in this installer version. "
            "Use the original matching key; a new key cannot license existing installers."
        )
    return licence


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--society", required=True)
    ap.add_argument("--fy", required=True, help='e.g. "FY 2026-27"')
    ap.add_argument("--key-file", required=True)
    ap.add_argument("--output-file", help="New local file outside the repository; never overwritten")
    args = ap.parse_args()
    try:
        key_path = Path(args.key_file).expanduser().resolve()
        if key_path == REPO or REPO in key_path.parents:
            print("Refusing: the private key is inside the repository. Move it out first.", file=sys.stderr)
            return 2
        pem = key_path.read_bytes()
    except OSError as error:
        print(f"Cannot read the private key file: {error.strerror}. Check its path and permissions.", file=sys.stderr)
        return 2
    try:
        licence = issue_for_installer(pem, args.society, args.fy)
    except ValueError as error:
        print(f"Cannot issue licence: {error}", file=sys.stderr)
        return 2
    if args.output_file:
        try:
            output = Path(args.output_file).expanduser().resolve()
            if output == REPO or REPO in output.parents:
                print("Refusing: the licence output is inside the repository.", file=sys.stderr)
                return 2
            output.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            descriptor = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                handle.write(licence + "\n")
        except OSError as error:
            print(f"Cannot save licence: {error.strerror}. Choose a new file in a private writable folder.", file=sys.stderr)
            return 2
        print("Licence saved locally for offline delivery.")
    else:
        print(licence)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
