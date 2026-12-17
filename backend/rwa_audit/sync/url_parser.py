"""Parse and validate Google Drive folder URLs or bare folder IDs."""

from __future__ import annotations

import re
from urllib.parse import parse_qs, urlparse

_FOLDER_PATH_RE = re.compile(r"/folders/([A-Za-z0-9_-]{15,})")
_BARE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{15,}$")


def extract_drive_folder_id(url_or_id: str) -> str:
    """Extract a Google Drive folder ID from a Drive URL or bare folder ID.

    Accepts:
      - https://drive.google.com/drive/folders/<ID>
      - https://drive.google.com/drive/u/0/folders/<ID>?usp=sharing
      - https://drive.google.com/open?id=<ID>
      - Bare folder ID (15+ chars of [A-Za-z0-9_-])
    """
    raw = (url_or_id or "").strip()
    if not raw:
        raise ValueError("Google Drive folder URL or ID cannot be empty.")

    if raw.startswith(("http://", "https://")):
        parsed = urlparse(raw)
        host = (parsed.hostname or "").lower()
        if not (host == "drive.google.com" or host.endswith(".drive.google.com")):
            raise ValueError(
                "Please paste a valid Google Drive folder link (https://drive.google.com/drive/folders/...)."
            )
        m = _FOLDER_PATH_RE.search(parsed.path)
        if m:
            return m.group(1)
        qs = parse_qs(parsed.query)
        id_vals = qs.get("id")
        if id_vals and _BARE_ID_RE.match(id_vals[0]):
            return id_vals[0]
        raise ValueError(
            "Could not find a Google Drive folder ID in that URL. Open the folder in Google Drive and copy the full address bar link."
        )

    if _BARE_ID_RE.match(raw):
        return raw

    raise ValueError(
        "Invalid Google Drive folder URL or ID. Paste the link starting with https://drive.google.com/drive/folders/..."
    )
