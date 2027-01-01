"""Shared credit-card payment classification."""

import re

CC_BANK_RE = re.compile(
    r"(credit\s*card|i\s*cici\s*bank\s*cred|autodebitcc|cc\s*bill|card\s*payment|pvc|pavc|icici\s*card)",
    re.I,
)
