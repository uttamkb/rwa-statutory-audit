import { createHash } from "node:crypto";
import { createReadStream } from "node:fs";
import { lstat, writeFile } from "node:fs/promises";
import { join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { execFile } from "node:child_process";
import { promisify } from "node:util";

export const REPOSITORY = "uttamkb/rwa-statutory-audit";
export const INSTALLERS = [
  "RWA-Statutory-Audit-macos-arm64.dmg",
  "RWA-Statutory-Audit-macos-x64.dmg",
  "RWA-Statutory-Audit-windows-x64.exe",
];
const execute = promisify(execFile);

export async function sha256(file) {
  const hash = createHash("sha256");
  for await (const chunk of createReadStream(file)) hash.update(chunk);
  return hash.digest("hex");
}

export async function prepareRelease(directory, runId, attempt, commit) {
  if (!/^[1-9]\d*$/.test(runId) || !/^[1-9]\d*$/.test(attempt) || !/^[a-f0-9]{40}$/.test(commit)) {
    throw new Error("Invalid release identity: expected run ID, attempt and full commit SHA");
  }
  const lines = [];
  for (const name of INSTALLERS) {
    const file = join(directory, name);
    const info = await lstat(file).catch((error) => {
      throw new Error(`Missing installer ${name}: ${error.message}`, { cause: error });
    });
    if (!info.isFile() || info.size === 0) throw new Error(`Invalid installer: ${name}`);
    lines.push(`${await sha256(file)}  ${name}\n`);
  }
  await writeFile(join(directory, "SHA256SUMS"), lines.join(""), "utf8");
  return {
    tag: `build-${runId}-${attempt}-${commit.slice(0, 7)}`,
    assets: [...INSTALLERS, "SHA256SUMS"].map((name) => join(directory, name)),
  };
}

export async function publishRelease(directory, runId, attempt, commit, runGh = async (args) => {
  const { stdout } = await execute("gh", args, { timeout: 600_000, maxBuffer: 1024 * 1024 });
  if (stdout) console.log(stdout.trim());
}) {
  const { tag, assets } = await prepareRelease(directory, runId, attempt, commit);
  await runGh([
    "release", "create", tag, ...assets, "--repo", REPOSITORY,
    "--target", commit, "--title", `Development build ${commit.slice(0, 7)} (${runId}.${attempt})`,
    "--notes", [
      `Automated main build: ${commit}`,
      `Workflow: https://github.com/${REPOSITORY}/actions/runs/${runId}`,
      "",
      "Unsigned development installers; macOS builds are not notarized.",
      "Download the installer for your platform. SHA256SUMS contains integrity checksums.",
      "These installers do not update the existing stable release.",
    ].join("\n"),
    "--draft", "--prerelease", "--latest=false",
  ]);
  await runGh(["release", "edit", tag, "--repo", REPOSITORY, "--draft=false", "--latest=false"]);
  return tag;
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  publishRelease(
    resolve(process.argv[2] || "release-assets"),
    process.env.GITHUB_RUN_ID,
    process.env.GITHUB_RUN_ATTEMPT,
    process.env.GITHUB_SHA,
  ).then((tag) => console.log(`Published ${tag}`)).catch((error) => {
    console.error(error.message);
    process.exitCode = 1;
  });
}
