"""Offline per-society, per-financial-year licence keys (Ed25519 signatures).

The vendor signs ``{society, fy}`` with a private key kept outside the repo; the app embeds
only the public key, so no network call is needed. A key is bound to the society name and
financial year it was issued for.
"""

from __future__ import annotations

import base64
import json
import os
import re
import sys
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from rwa_audit.fiscal_year import FiscalYear

PUBLIC_KEY_B64 = "P4AKRMe1GIusIWC56h/DfGsruutP8K0AGwAig3ZiN40="
DRAFT_BANNER = "DRAFT — UNLICENSED COPY. Enter a licence key to produce the signable pack."


def normalize_society(name: str) -> str:
    return re.sub(r"\s+", " ", (name or "").strip()).casefold()


def canonical_fy(label: str) -> str:
    """'2026-27', 'FY 2026-2027', 'fy 2026/27' all become 'FY 2026-27'."""
    try:
        start = FiscalYear.from_label(label).start_year
    except ValueError:
        return (label or "").strip()
    return f"FY {start}-{str(start + 1)[2:]}"


def _b64e(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _b64d(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _payload(society_name: str, fy: str) -> bytes:
    return json.dumps(
        {"fy": canonical_fy(fy), "society": normalize_society(society_name), "v": 1},
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")


def issue_licence(private_key_pem: bytes, society_name: str, fy: str) -> str:
    key = serialization.load_pem_private_key(private_key_pem, password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise ValueError("Licence signing needs an Ed25519 private key")
    payload = _payload(society_name, fy)
    return f"{_b64e(payload)}.{_b64e(key.sign(payload))}"


def _active_public_key_b64() -> str:
    if not getattr(sys, "frozen", False):
        override = os.environ.get("RWA_LICENCE_PUBLIC_KEY_B64", "").strip()
        if override:
            return override
    return PUBLIC_KEY_B64


def verify_licence(
    key: str, society_name: str, fy: str, public_key: Ed25519PublicKey | None = None
) -> tuple[bool, str]:
    """Return (valid, reason). Never raises on a malformed key."""
    compact = re.sub(r"\s+", "", key or "")
    if not compact:
        return False, "No licence key entered"
    try:
        payload_b64, sig_b64 = compact.split(".")
        payload, signature = _b64d(payload_b64), _b64d(sig_b64)
        pub = public_key or Ed25519PublicKey.from_public_bytes(base64.b64decode(_active_public_key_b64()))
        pub.verify(signature, payload)
    except (ValueError, InvalidSignature):
        return False, "Not a valid licence key (signature check failed)"
    try:
        claimed: dict[str, Any] = json.loads(payload)
    except ValueError:
        return False, "Not a valid licence key (signature check failed)"
    if payload != _payload(society_name, fy) or claimed.get("v") != 1:
        return False, "This licence is for a different society name or financial year"
    return True, "Licensed"
