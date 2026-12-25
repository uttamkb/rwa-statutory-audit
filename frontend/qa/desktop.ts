import fs from "node:fs";

export function resolveElectronLaunch(options: {
  packagedPath: string;
  devPath: string;
  desktopDir: string;
  userData: string;
  requirePackaged: boolean;
}): { executablePath: string; args: string[]; packaged: boolean } {
  if (options.packagedPath && fs.existsSync(options.packagedPath)) {
    return {
      executablePath: options.packagedPath,
      args: [`--user-data-dir=${options.userData}`],
      packaged: true,
    };
  }
  if (options.requirePackaged) {
    throw new Error(`Packaged Electron application not found: ${options.packagedPath || "(unsupported platform)"}`);
  }
  return {
    executablePath: options.devPath,
    args: [options.desktopDir, `--user-data-dir=${options.userData}`],
    packaged: false,
  };
}
