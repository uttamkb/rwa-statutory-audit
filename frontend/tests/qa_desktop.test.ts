import { expect, it } from "vitest";
import { resolveElectronLaunch } from "../qa/desktop";

it("refuses to fall back to development Electron in packaged mode", () => {
  expect(() => resolveElectronLaunch({
    packagedPath: "/nonexistent/rwa-packaged-app",
    devPath: "/nonexistent/rwa-dev-electron",
    desktopDir: "/test/desktop",
    userData: "/test/user-data",
    requirePackaged: true,
  })).toThrow(/packaged/i);
});
