#!/usr/bin/env python3
"""Issue a licence key for one society and financial year (vendor use only).

Usage: python scripts/issue_licence.py --society "Sanvi Apartments" --fy "FY 2026-27" \
           --key-file ~/.sanvi/licence_private.pem
The private key must live OUTSIDE the repository.
"""

import argparse
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "backend"))

from rwa_audit.licensing import issue_licence  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--society", required=True)
    ap.add_argument("--fy", required=True, help='e.g. "FY 2026-27"')
    ap.add_argument("--key-file", required=True)
    args = ap.parse_args()
    key_path = Path(args.key_file).expanduser().resolve()
    if REPO in key_path.parents:
        print("Refusing: the private key is inside the repository. Move it out first.", file=sys.stderr)
        return 2
    print(issue_licence(key_path.read_bytes(), args.society, args.fy))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
