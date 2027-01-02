// @vitest-environment jsdom
import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { AuditApiClient } from "../src/api/client";
import { DriveBackup } from "../src/pages/DriveBackup";

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  delete window.desktopBridge;
});

function createApi() {
  const api = new AuditApiClient("http://127.0.0.1:8000");
  vi.spyOn(api, "getGDriveStatus").mockResolvedValue({
    client_configured: true,
    client_id_masked: "1234...apps",
    connected: true,
    connected_email: "society@example.test",
    connected_name: "Society",
    society_name: "Greenwood RWA",
    financial_year: "FY 2026-27",
    drive_folder_id: "folder-id",
    tracked_files_count: 4,
    sync_history: [
      {
        id: 1,
        synced_at: "2026-12-24 10:30:00",
        drive_folder_id: "folder-id",
        files_uploaded: 4,
        status: "SUCCESS",
      },
    ],
  });
  vi.spyOn(api, "restoreGDrive").mockResolvedValue({
    status: "RESTORED",
    integrity_ok: true,
    restored_to: "/tmp/rwa_audit.db",
    previous_backup: "/tmp/rwa_audit.pre_restore.bak",
    drive_file_id: "drive-file-id",
  });
  return api;
}

describe("DriveBackup restore confirmation", () => {
  it("shows restore progress and prevents a second confirmation while Drive is pending", async () => {
    const api = createApi();
    const restored = await api.restoreGDrive(17);
    let finish!: (result: typeof restored) => void;
    const pending = new Promise<typeof restored>((resolve) => { finish = resolve; });
    vi.mocked(api.restoreGDrive).mockClear().mockReturnValueOnce(pending);
    render(<DriveBackup api={api} societyId={17} />);
    fireEvent.click(await screen.findByRole("button", { name: "Restore Latest DB from Drive" }));
    fireEvent.click(await screen.findByRole("button", { name: "Restore Latest DB" }));
    const button = screen.getByRole("button", { name: "Restoring database..." }) as HTMLButtonElement;
    expect(button.disabled).toBe(true);
    expect(button.querySelector(".processing-spinner")).toBeTruthy();
    fireEvent.click(button);
    expect(api.restoreGDrive).toHaveBeenCalledTimes(1);
    finish(restored);
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect((screen.getByRole("button", { name: "Restore Latest DB from Drive" }) as HTMLButtonElement).disabled).toBe(false);
  });

  it("explains the connection prerequisite and links to the setup console", async () => {
    const api = createApi();
    const status = await api.getGDriveStatus(17);
    vi.mocked(api.getGDriveStatus).mockResolvedValue({
      ...status,
      client_configured: false,
      connected: false,
    });
    render(<DriveBackup api={api} societyId={17} />);

    const connect = await screen.findByRole("button", { name: "Connect Society Google Drive" });
    expect(connect.hasAttribute("disabled")).toBe(true);
    expect(screen.getByText(/Save the OAuth client credentials below before connecting/i)).toBeTruthy();
    expect(screen.getByRole("link", { name: /Google Cloud Console/i }).getAttribute("href"))
      .toBe("https://console.cloud.google.com/");
    const openGoogleCloudConsole = vi.fn().mockRejectedValue(new Error("Could not open browser"));
    window.desktopBridge = { openGoogleCloudConsole };
    fireEvent.click(screen.getByRole("link", { name: /Google Cloud Console/i }));
    await waitFor(() => expect(openGoogleCloudConsole).toHaveBeenCalledOnce());
    expect((await screen.findByRole("alert")).textContent).toContain("Could not open browser");
  });

  it("shows restore identity and consequences, then cancels accessibly", async () => {
    const api = createApi();
    render(<DriveBackup api={api} societyId={17} societyName="Greenwood RWA" />);

    const restoreButton = await screen.findByRole("button", { name: "Restore Latest DB from Drive" });
    fireEvent.click(restoreButton);

    const dialog = await screen.findByRole("dialog", { name: "Confirm database restore" });
    expect(dialog.textContent).toContain("Greenwood RWA");
    expect(dialog.textContent).toContain("FY 2026-27");
    expect(dialog.textContent).toContain("folder-id");
    expect(dialog.textContent).toContain("2026-12-24 10:30:00");
    expect(dialog.textContent).toContain("replace this local database");
    expect(dialog.textContent).toContain("pre-restore backup");

    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(document.activeElement).toBe(restoreButton);

    fireEvent.click(restoreButton);
    await screen.findByRole("dialog", { name: "Confirm database restore" });
    fireEvent.keyDown(document, { key: "Escape" });
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });

  it("returns focus after a successful restore", async () => {
    const api = createApi();
    render(<DriveBackup api={api} societyId={17} societyName="Greenwood RWA" />);

    const restoreButton = await screen.findByRole("button", { name: "Restore Latest DB from Drive" });
    fireEvent.click(restoreButton);
    fireEvent.click(await screen.findByRole("button", { name: "Restore Latest DB" }));

    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(document.activeElement).toBe(restoreButton);
  });

  it("closes on a failed restore and leaves the page error visible", async () => {
    const api = createApi();
    vi.spyOn(api, "restoreGDrive").mockRejectedValue(new Error("Drive backup could not be read"));
    render(<DriveBackup api={api} societyId={17} societyName="Greenwood RWA" />);

    fireEvent.click(await screen.findByRole("button", { name: "Restore Latest DB from Drive" }));
    fireEvent.click(await screen.findByRole("button", { name: "Restore Latest DB" }));

    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect((await screen.findByRole("alert")).textContent).toContain("Drive backup could not be read");
  });

  it("traps keyboard focus while the restore dialog is open", async () => {
    const api = createApi();
    render(<DriveBackup api={api} societyId={17} societyName="Greenwood RWA" />);

    fireEvent.click(await screen.findByRole("button", { name: "Restore Latest DB from Drive" }));
    const dialog = await screen.findByRole("dialog", { name: "Confirm database restore" });
    const cancelButton = screen.getByRole("button", { name: "Cancel" });
    const confirmButton = screen.getByRole("button", { name: "Restore Latest DB" });

    cancelButton.focus();
    fireEvent.keyDown(cancelButton, { key: "Tab", shiftKey: true });
    expect(document.activeElement).toBe(confirmButton);

    confirmButton.focus();
    fireEvent.keyDown(confirmButton, { key: "Tab" });
    expect(document.activeElement).toBe(cancelButton);
  });
});
