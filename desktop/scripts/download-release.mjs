import { execFile } from "node:child_process";
import { lstat, mkdir, mkdtemp, readFile, rename, rm, unlink, writeFile } from "node:fs/promises";
import { homedir } from "node:os";
import { dirname, isAbsolute, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { parseArgs, promisify } from "node:util";
import { INSTALLERS, REPOSITORY, sha256 } from "./release.mjs";

const execute = promisify(execFile);
const script = fileURLToPath(import.meta.url);
const defaultOutput = resolve(dirname(script), "../dist/downloads");
const label = "org.rwa.statutoryaudit.installer-download";

async function exists(file) {
  try {
    await lstat(file);
    return true;
  } catch (error) {
    if (error.code === "ENOENT") return false;
    throw error;
  }
}

export function selectRelease(releases, platform, arch) {
  const installer = {
    "darwin-arm64": INSTALLERS[0],
    "darwin-x64": INSTALLERS[1],
    "win32-x64": INSTALLERS[2],
  }[`${platform}-${arch}`];
  if (!installer) throw new Error(`Unsupported installer platform: ${platform}-${arch}`);
  const candidates = releases.filter((release) =>
    release.prerelease === true && release.draft === false &&
    /^build-[1-9]\d*-[1-9]\d*-[a-f0-9]{7}$/.test(release.tag_name) &&
    Number.isFinite(Date.parse(release.published_at)) &&
    [...INSTALLERS, "SHA256SUMS"].every((name) => release.assets?.some((asset) => asset.name === name)),
  );
  candidates.sort((a, b) => Date.parse(b.published_at) - Date.parse(a.published_at));
  return candidates.length ? { release: candidates[0], installer } : null;
}

export async function nativeArchitecture(platform = process.platform, arch = process.arch, run = execute) {
  if (platform !== "darwin" || arch !== "x64") return arch;
  const { stdout } = await run("/usr/sbin/sysctl", ["-n", "hw.optional.arm64"]);
  if (stdout.trim() === "1") return "arm64";
  if (stdout.trim() === "0") return "x64";
  throw new Error("Cannot determine native Mac architecture");
}

async function verifyInstaller(directory, installer) {
  const manifest = await readFile(join(directory, "SHA256SUMS"), "utf8");
  const sums = new Map();
  for (const line of manifest.trimEnd().split("\n")) {
    const match = /^([a-f0-9]{64})  (RWA-Statutory-Audit-[a-z0-9-]+\.(?:dmg|exe))$/.exec(line);
    if (!match || !INSTALLERS.includes(match[2]) || sums.has(match[2])) {
      throw new Error("Invalid checksum manifest");
    }
    sums.set(match[2], match[1]);
  }
  if (sums.size !== INSTALLERS.length) throw new Error("Incomplete checksum manifest");
  const file = join(directory, installer);
  const info = await lstat(file);
  if (!info.isFile() || await sha256(file) !== sums.get(installer)) {
    throw new Error(`Checksum verification failed: ${file}`);
  }
}

export function githubClient(gh) {
  return async (args) => {
    const { stdout } = await execute(gh, args, {
      timeout: 600_000,
      maxBuffer: 16 * 1024 * 1024,
      env: { ...process.env, GH_PROMPT_DISABLED: "1" },
    });
    return stdout;
  };
}

export async function downloadLatest({
  outputDir = defaultOutput, platform = process.platform, arch,
  runGh = githubClient("gh"),
} = {}) {
  const pages = JSON.parse(await runGh([
    "api", `repos/${REPOSITORY}/releases?per_page=100`, "--paginate", "--slurp",
  ]));
  const selected = selectRelease(pages.flat(), platform, arch ?? await nativeArchitecture(platform));
  if (!selected) return null;
  const { release, installer } = selected;
  await mkdir(outputDir, { recursive: true });
  const destination = join(outputDir, release.tag_name);
  if (await exists(destination)) {
    if (!(await lstat(destination)).isDirectory()) throw new Error(`Not a download directory: ${destination}`);
    await verifyInstaller(destination, installer);
    return { tag: release.tag_name, path: join(destination, installer), downloaded: false };
  }
  const temporary = await mkdtemp(join(outputDir, `.download-${release.tag_name}-`));
  try {
    await runGh([
      "release", "download", release.tag_name, "--repo", REPOSITORY, "--dir", temporary,
      "--pattern", installer, "--pattern", "SHA256SUMS",
    ]);
    await verifyInstaller(temporary, installer);
    await writeFile(join(temporary, "release.json"), `${JSON.stringify({
      tag_name: release.tag_name,
      published_at: release.published_at,
      html_url: release.html_url,
      installer,
    }, null, 2)}\n`, "utf8");
    await rename(temporary, destination);
    return { tag: release.tag_name, path: join(destination, installer), downloaded: true };
  } finally {
    await rm(temporary, { recursive: true, force: true });
  }
}

function xml(value) {
  return value.replace(/[&<>"']/g, (character) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&apos;",
  })[character]);
}

export function launchAgentPlist({
  node, script: scriptPath, gh, outputDir, logDir,
  ghConfigDir = resolve(process.env.GH_CONFIG_DIR || join(process.env.XDG_CONFIG_HOME || join(homedir(), ".config"), "gh")),
}) {
  const args = [node, scriptPath, "--gh", gh, "--output-dir", outputDir];
  if (![node, scriptPath, gh, outputDir, logDir, ghConfigDir].every(isAbsolute)) {
    throw new Error("LaunchAgent requires absolute executable, script, output and log paths");
  }
  return `<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>Label</key><string>${label}</string>
<key>ProgramArguments</key><array>${args.map((value) => `<string>${xml(value)}</string>`).join("")}</array>
<key>EnvironmentVariables</key><dict><key>GH_CONFIG_DIR</key><string>${xml(ghConfigDir)}</string></dict>
<key>RunAtLoad</key><true/>
<key>StartInterval</key><integer>300</integer>
<key>StandardOutPath</key><string>${xml(join(logDir, "download.log"))}</string>
<key>StandardErrorPath</key><string>${xml(join(logDir, "error.log"))}</string>
</dict></plist>
`;
}

async function configureAgent({ remove, gh, outputDir }) {
  if (process.platform !== "darwin") throw new Error("Background delivery uses macOS LaunchAgents");
  const plist = join(homedir(), "Library/LaunchAgents", `${label}.plist`);
  const domain = `gui/${process.getuid()}`;
  if (remove) {
    await execute("/bin/launchctl", ["bootout", `${domain}/${label}`]);
    await unlink(plist);
    console.log("Automatic downloads disabled; existing installers were kept.");
    return;
  }
  if (await exists(plist)) throw new Error("Downloader is already installed. Use --uninstall-agent before reinstalling.");
  await githubClient(gh)(["auth", "status", "--active", "--hostname", "github.com"]);
  const logDir = join(homedir(), "Library/Logs/RWA-Installer-Downloads");
  await mkdir(dirname(plist), { recursive: true });
  await mkdir(logDir, { recursive: true });
  await mkdir(outputDir, { recursive: true });
  await writeFile(plist, launchAgentPlist({
    node: process.execPath, script, gh, outputDir, logDir,
  }), { encoding: "utf8", mode: 0o600, flag: "wx" });
  try {
    await execute("/bin/launchctl", ["bootstrap", domain, plist]);
  } catch (error) {
    await unlink(plist);
    throw error;
  }
  console.log(`Automatic downloads enabled (every five minutes): ${outputDir}\nLogs: ${logDir}`);
}

async function main() {
  const { values } = parseArgs({
    options: {
      gh: { type: "string" },
      "output-dir": { type: "string", default: defaultOutput },
      "install-agent": { type: "boolean", default: false },
      "uninstall-agent": { type: "boolean", default: false },
    },
  });
  if (values["install-agent"] && values["uninstall-agent"]) throw new Error("Choose install or uninstall, not both");
  const gh = values.gh || (await execute("/usr/bin/which", ["gh"])).stdout.trim();
  if (!isAbsolute(gh)) throw new Error("--gh must be an absolute executable path");
  const outputDir = resolve(values["output-dir"]);
  if (values["install-agent"] || values["uninstall-agent"]) {
    await configureAgent({ remove: values["uninstall-agent"], gh, outputDir });
    return;
  }
  const result = await downloadLatest({ outputDir, runGh: githubClient(gh) });
  console.log(`[${new Date().toISOString()}] ${result
    ? `${result.downloaded ? "Downloaded and verified" : "Already verified"}: ${result.path}`
    : "No complete automated prerelease available yet."}`);
}

if (process.argv[1] && resolve(process.argv[1]) === script) {
  main().catch((error) => {
    console.error(`[${new Date().toISOString()}] ${error.message}`);
    process.exitCode = 1;
  });
}
