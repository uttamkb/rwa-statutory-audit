"""OAuth2 Desktop credential and token store for Society Google Drive backup.

All OAuth client secrets and refresh tokens are stored strictly inside OS userData
(`data_dir`) with 0600 permissions, never inside the workspace folder, and never
returned in plaintext by any status endpoint.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

DRIVE_SCOPES = ["https://www.googleapis.com/auth/drive"]


def _write_secure_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC
    fd = os.open(str(tmp_path), flags, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2)
    finally:
        try:
            os.chmod(tmp_path, 0o600)
        except OSError:
            pass
    os.replace(tmp_path, path)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def _mask_client_id(client_id: str) -> str:
    cid = (client_id or "").strip()
    if not cid:
        return ""
    if ".apps.googleusercontent.com" in cid:
        prefix = cid.split(".apps.googleusercontent.com", 1)[0]
        if len(prefix) > 8:
            return f"{prefix[:4]}...{prefix[-4:]}.apps.googleusercontent.com"
        return cid
    if len(cid) > 8:
        return f"{cid[:4]}...{cid[-4:]}"
    return "****"


class GDriveAuthManager:
    """Manages OAuth2 Desktop App client config & tokens in OS userData."""

    def __init__(self, data_dir: Path) -> None:
        self.data_dir = Path(data_dir)
        self.client_config_path = self.data_dir / "gdrive_client_config.json"
        self.token_path = self.data_dir / "gdrive_token.json"
        self.account_meta_path = self.data_dir / "gdrive_account.json"

    def save_client_config(self, client_id: str, client_secret: str) -> None:
        cid = (client_id or "").strip()
        csec = (client_secret or "").strip()
        if not cid or not csec:
            raise ValueError("Both OAuth Client ID and Client Secret are required.")
        payload = {
            "installed": {
                "client_id": cid,
                "client_secret": csec,
                "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                "token_uri": "https://oauth2.googleapis.com/token",
                "auth_provider_x509_cert_url": "https://www.googleapis.com/oauth2/v1/certs",
                "redirect_uris": ["http://localhost"],
            }
        }
        _write_secure_json(self.client_config_path, payload)

    def _read_client_config(self) -> dict[str, Any] | None:
        if not self.client_config_path.is_file():
            return None
        try:
            return json.loads(self.client_config_path.read_text(encoding="utf-8"))
        except Exception:
            return None

    def _read_account_meta(self) -> dict[str, Any]:
        if not self.account_meta_path.is_file():
            return {}
        try:
            return json.loads(self.account_meta_path.read_text(encoding="utf-8"))
        except Exception:
            return {}

    def get_credentials(self) -> Any | None:
        """Load stored OAuth2 Credentials, refreshing if expired."""
        if not self.token_path.is_file():
            return None
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials

        creds = Credentials.from_authorized_user_file(str(self.token_path), DRIVE_SCOPES)
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
            _write_secure_json(self.token_path, json.loads(creds.to_json()))
        return creds if (creds and creds.valid) else None

    def start_oauth_flow(self, open_browser: bool = True) -> dict[str, Any]:
        """Run local loopback OAuth2 Desktop sign-in and persist refresh token."""
        cfg = self._read_client_config()
        if not cfg:
            raise ValueError(
                "Society Google OAuth Client ID & Secret are not configured yet. Enter them in Settings first."
            )
        from google_auth_oauthlib.flow import InstalledAppFlow
        from googleapiclient.discovery import build

        flow = InstalledAppFlow.from_client_config(cfg, DRIVE_SCOPES)
        creds = flow.run_local_server(
            port=0,
            open_browser=open_browser,
            prompt="consent",
            access_type="offline",
            timeout_seconds=180,
        )
        _write_secure_json(self.token_path, json.loads(creds.to_json()))

        email = ""
        display_name = ""
        try:
            service = build("drive", "v3", credentials=creds, cache_discovery=False)
            about = service.about().get(fields="user(emailAddress,displayName)").execute()
            user = about.get("user", {})
            email = user.get("emailAddress", "")
            display_name = user.get("displayName", "")
        except Exception:
            pass

        _write_secure_json(
            self.account_meta_path,
            {"email": email, "display_name": display_name},
        )
        return self.status()

    def disconnect(self) -> None:
        """Remove stored OAuth token and account metadata (keeps client config)."""
        for p in (self.token_path, self.account_meta_path):
            if p.exists():
                p.unlink()

    def status(self) -> dict[str, Any]:
        """Return safe, redacted connection status (NEVER includes secrets or tokens)."""
        cfg = self._read_client_config()
        client_id = ""
        if cfg and isinstance(cfg.get("installed"), dict):
            client_id = str(cfg["installed"].get("client_id") or "")
        connected = self.token_path.is_file()
        meta = self._read_account_meta() if connected else {}
        return {
            "client_configured": bool(client_id),
            "client_id_masked": _mask_client_id(client_id),
            "connected": connected,
            "connected_email": str(meta.get("email") or ""),
            "connected_name": str(meta.get("display_name") or ""),
        }
