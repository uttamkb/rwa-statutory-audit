"""Google Drive API v3 transport layer with a clean testable protocol."""

from __future__ import annotations

import io
import mimetypes
from pathlib import Path
from typing import Any, Protocol


class DriveTransport(Protocol):
    """Minimal Drive operations needed by the backup & restore engine."""

    def verify_folder_access(self, folder_id: str) -> dict[str, Any]: ...

    def ensure_subfolder(self, parent_id: str, name: str) -> str: ...

    def find_file(self, parent_id: str, name: str) -> str | None: ...

    def upload_or_update_file(
        self,
        parent_id: str,
        name: str,
        local_path: Path,
        mime_type: str = "application/octet-stream",
        existing_file_id: str | None = None,
    ) -> str: ...

    def download_file(self, file_id: str, dest_path: Path) -> Path: ...


def _escape_drive_query(value: str) -> str:
    return value.replace("\\", "\\\\").replace("'", "\\'")


class GoogleDriveTransport:
    """Real Google Drive API v3 transport backed by OAuth2 Desktop credentials."""

    FOLDER_MIME = "application/vnd.google-apps.folder"

    def __init__(self, credentials: Any) -> None:
        from googleapiclient.discovery import build

        self._service = build("drive", "v3", credentials=credentials, cache_discovery=False)

    def verify_folder_access(self, folder_id: str) -> dict[str, Any]:
        meta = (
            self._service.files()
            .get(
                fileId=folder_id,
                fields="id,name,mimeType,trashed",
                supportsAllDrives=True,
            )
            .execute()
        )
        if meta.get("trashed"):
            raise ValueError("The selected Google Drive folder is in the Trash.")
        if meta.get("mimeType") != self.FOLDER_MIME:
            raise ValueError("The provided Google Drive link is a file, not a folder.")
        return {"id": meta["id"], "name": meta.get("name", "")}

    def ensure_subfolder(self, parent_id: str, name: str) -> str:
        safe_name = _escape_drive_query(name)
        q = (
            f"'{parent_id}' in parents and name = '{safe_name}' "
            f"and mimeType = '{self.FOLDER_MIME}' and trashed = false"
        )
        resp = (
            self._service.files()
            .list(
                q=q,
                fields="files(id,name)",
                pageSize=1,
                supportsAllDrives=True,
                includeItemsFromAllDrives=True,
            )
            .execute()
        )
        files = resp.get("files") or []
        if files:
            return files[0]["id"]

        created = (
            self._service.files()
            .create(
                body={
                    "name": name,
                    "mimeType": self.FOLDER_MIME,
                    "parents": [parent_id],
                },
                fields="id",
                supportsAllDrives=True,
            )
            .execute()
        )
        return created["id"]

    def find_file(self, parent_id: str, name: str) -> str | None:
        safe_name = _escape_drive_query(name)
        q = f"'{parent_id}' in parents and name = '{safe_name}' and trashed = false"
        resp = (
            self._service.files()
            .list(
                q=q,
                fields="files(id,name)",
                pageSize=1,
                supportsAllDrives=True,
                includeItemsFromAllDrives=True,
            )
            .execute()
        )
        files = resp.get("files") or []
        return files[0]["id"] if files else None

    def upload_or_update_file(
        self,
        parent_id: str,
        name: str,
        local_path: Path,
        mime_type: str = "application/octet-stream",
        existing_file_id: str | None = None,
    ) -> str:
        from googleapiclient.http import MediaFileUpload

        guessed = mime_type
        if guessed == "application/octet-stream":
            g, _ = mimetypes.guess_type(str(local_path))
            if g:
                guessed = g

        media = MediaFileUpload(str(local_path), mimetype=guessed, resumable=True)
        target_id = existing_file_id or self.find_file(parent_id, name)
        if target_id:
            updated = (
                self._service.files()
                .update(
                    fileId=target_id,
                    media_body=media,
                    fields="id",
                    supportsAllDrives=True,
                )
                .execute()
            )
            return updated["id"]

        created = (
            self._service.files()
            .create(
                body={"name": name, "parents": [parent_id]},
                media_body=media,
                fields="id",
                supportsAllDrives=True,
            )
            .execute()
        )
        return created["id"]

    def download_file(self, file_id: str, dest_path: Path) -> Path:
        from googleapiclient.http import MediaIoBaseDownload

        dest_path = Path(dest_path)
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        request = self._service.files().get_media(fileId=file_id, supportsAllDrives=True)
        with io.FileIO(str(dest_path), "wb") as fh:
            downloader = MediaIoBaseDownload(fh, request)
            done = False
            while not done:
                _, done = downloader.next_chunk()
        return dest_path
