import { test } from "node:test";
import assert from "node:assert/strict";
import { mkdtemp, readdir, readFile, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { createHash } from "node:crypto";
import { INSTALLERS } from "./release.mjs";
import { downloadLatest, launchAgentPlist, nativeArchitecture, selectRelease } from "./download-release.mjs";

const bytes = Buffer.from("synthetic native installer");
const checksum = createHash("sha256").update(bytes).digest("hex");
const manifest = INSTALLERS.map((name) => `${checksum}  ${name}\n`).join("");
const release = {
  tag_name: "build-1234-1-aaaaaaa",
  prerelease: true,
  draft: false,
  published_at: "2026-12-25T05:30:00Z",
  assets: [...INSTALLERS, "SHA256SUMS"].map((name) => ({ name })),
};

async function fixture(t) {
  const outputDir = await mkdtemp(join(tmpdir(), "rwa-download-test-"));
  t.after(() => rm(outputDir, { recursive: true, force: true }));
  return outputDir;
}

function github({ content = bytes, failDownload = false } = {}) {
  return async (args) => {
    if (args[0] === "api") return JSON.stringify([[release]]);
    assert.deepEqual(args.slice(0, 3), ["release", "download", release.tag_name]);
    const directory = args[args.indexOf("--dir") + 1];
    await writeFile(join(directory, "SHA256SUMS"), manifest);
    if (failDownload) throw new Error("network interrupted");
    await writeFile(join(directory, INSTALLERS[0]), content);
    return "";
  };
}

test("release discovery skips stable, draft and incomplete releases and selects native installers", () => {
  const newer = { ...release, tag_name: "build-1235-1-bbbbbbb", published_at: "2026-12-26T05:30:00Z" };
  const selected = selectRelease([
    { ...newer, prerelease: false },
    { ...newer, draft: true },
    { ...newer, assets: newer.assets.slice(0, 1) },
    release,
  ], "darwin", "arm64");
  assert.equal(selected.release.tag_name, release.tag_name);
  assert.equal(selected.installer, INSTALLERS[0]);
  assert.equal(selectRelease([release], "darwin", "x64").installer, INSTALLERS[1]);
  assert.equal(selectRelease([release], "win32", "x64").installer, INSTALLERS[2]);
  assert.throws(() => selectRelease([release], "linux", "x64"), /unsupported/i);
});

test("native detection selects Apple Silicon even when Node runs under Rosetta", async () => {
  const arch = await nativeArchitecture("darwin", "x64", async (command, args) => {
    assert.equal(command, "/usr/sbin/sysctl");
    assert.deepEqual(args, ["-n", "hw.optional.arm64"]);
    return { stdout: "1\n" };
  });
  assert.equal(selectRelease([release], "darwin", arch).installer, INSTALLERS[0]);
  assert.equal(await nativeArchitecture("darwin", "x64", async () => ({ stdout: "0\n" })), "x64");
  await assert.rejects(nativeArchitecture("darwin", "x64", async () => ({ stdout: "unknown\n" })), /architecture/i);
});

test("download verifies bytes, keeps release metadata and reuses an already verified installer", async (t) => {
  const outputDir = await fixture(t);
  const options = { outputDir, platform: "darwin", arch: "arm64", runGh: github() };
  const result = await downloadLatest(options);
  assert.equal(result.downloaded, true);
  assert.deepEqual(await readFile(result.path), bytes);
  assert.equal(JSON.parse(await readFile(join(outputDir, release.tag_name, "release.json"), "utf8")).tag_name, release.tag_name);
  const repeated = await downloadLatest({ ...options, runGh: async (args) => {
    assert.equal(args[0], "api", "Existing installer must not download again");
    return JSON.stringify([[release]]);
  } });
  assert.equal(repeated.downloaded, false);
  assert.deepEqual(await readdir(outputDir), [release.tag_name]);
});

test("checksum mismatch and interrupted downloads leave no completed or temporary directory", async (t) => {
  const outputDir = await fixture(t);
  for (const runGh of [github({ content: Buffer.from("corrupt") }), github({ failDownload: true })]) {
    await assert.rejects(downloadLatest({ outputDir, platform: "darwin", arch: "arm64", runGh }), /checksum|network/i);
    assert.deepEqual(await readdir(outputDir), []);
  }
});

test("a modified local installer is not silently treated as verified", async (t) => {
  const outputDir = await fixture(t);
  const options = { outputDir, platform: "darwin", arch: "arm64", runGh: github() };
  const result = await downloadLatest(options);
  await writeFile(result.path, "changed");
  await assert.rejects(downloadLatest(options), /checksum/i);
});

test("malformed checksum manifests are rejected", async (t) => {
  const outputDir = await fixture(t);
  await assert.rejects(downloadLatest({
    outputDir, platform: "darwin", arch: "arm64",
    runGh: async (args) => {
      if (args[0] === "api") return JSON.stringify([[release]]);
      const directory = args[args.indexOf("--dir") + 1];
      await writeFile(join(directory, "SHA256SUMS"), `${checksum}  ../unexpected.dmg\n`);
      await writeFile(join(directory, INSTALLERS[0]), bytes);
      return "";
    },
  }), /manifest/i);
  assert.deepEqual(await readdir(outputDir), []);
});

test("LaunchAgent uses absolute argument paths, escaped XML, logs and a five-minute interval", () => {
  const plist = launchAgentPlist({
    node: "/opt/node",
    script: "/Users/example/Code & Tools/download-release.mjs",
    gh: "/opt/gh",
    outputDir: "/Users/example/workspace/desktop/dist/downloads",
    logDir: "/Users/example/Library/Logs/RWA Installer",
    ghConfigDir: "/Users/example/Custom & Config/gh",
  });
  assert.ok(plist.includes("Code &amp; Tools"));
  assert.ok(plist.includes("<integer>300</integer>"));
  assert.ok(plist.includes("<key>RunAtLoad</key><true/>"));
  assert.ok(plist.includes("<string>/opt/gh</string>"));
  assert.ok(plist.includes("<key>StandardErrorPath</key>"));
  assert.ok(plist.includes("<key>GH_CONFIG_DIR</key><string>/Users/example/Custom &amp; Config/gh</string>"));
  assert.ok(!plist.includes("GH_TOKEN"));
});
