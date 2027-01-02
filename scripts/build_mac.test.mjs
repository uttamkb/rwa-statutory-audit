import { test } from "node:test";
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { copyFile, mkdir, mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

async function fixture(t) {
  const root = await mkdtemp(join(tmpdir(), "rwa-mac-build-test-"));
  t.after(() => rm(root, { recursive: true, force: true }));
  for (const directory of ["bin", "frontend/node_modules", "desktop/node_modules", "backend/.venv/bin"]) {
    await mkdir(join(root, directory), { recursive: true });
  }
  await copyFile(fileURLToPath(new URL("../build_mac.sh", import.meta.url)), join(root, "build_mac.sh"));
  const executable = async (name, contents) => writeFile(join(root, name), `#!/usr/bin/env bash\nset -eu\n${contents}\n`, { mode: 0o755 });
  await executable("bin/uname", 'echo "${BUILD_TEST_OS:-Darwin}"');
  await executable("bin/codesign", 'echo "codesign $*" >> "$BUILD_TEST_LOG"');
  await executable("backend/.venv/bin/python", `
if [[ "$1" == "-c" ]]; then
  echo arm64
else
  echo "python $*" >> "$BUILD_TEST_LOG"
fi`);
  await executable("bin/npm", `
echo "npm $*" >> "$BUILD_TEST_LOG"
if [[ "$*" == *"frontend run build"* && "\${BUILD_TEST_FAIL:-}" == "1" ]]; then exit 7; fi
if [[ "$*" == *"dist:mac"* ]]; then
  for arg in "$@"; do
    if [[ "$arg" == --config.directories.output=* ]]; then output="\${arg#*=}"; fi
  done
  mkdir -p "$output/mac-arm64/RWA Statutory Audit.app"
  echo synthetic-dmg > "$output/RWA Statutory Audit.dmg"
fi`);
  const log = join(root, "commands.log");
  const env = { ...process.env, PATH: `${join(root, "bin")}:${process.env.PATH}`, BUILD_TEST_LOG: log };
  return { root, log, env };
}

test("local Mac build packages in order without publishing or overwriting an installer", async (t) => {
  const { root, log, env } = await fixture(t);
  await mkdir(join(root, "desktop/dist"));
  const existing = join(root, "desktop/dist/existing.dmg");
  await writeFile(existing, "preserved installer");
  const result = spawnSync("bash", [join(root, "build_mac.sh")], { cwd: tmpdir(), env, encoding: "utf8" });
  assert.equal(result.status, 0, result.stderr);
  const commands = (await readFile(log, "utf8")).trim().split("\n");
  assert.match(commands[0], /npm --prefix frontend run build/);
  assert.match(commands[1], /python desktop\/scripts\/build_sidecar.py/);
  assert.match(commands[2], /python desktop\/scripts\/smoke_sidecar.py/);
  assert.match(commands[3], /npm --prefix desktop run dist:mac -- --arm64 --publish never/);
  assert.match(commands[4], /codesign --verify --deep --strict/);
  assert.equal(await readFile(existing, "utf8"), "preserved installer");
  assert.match(result.stdout, /DMG ready:/);
});

test("a failed frontend build stops before backend packaging", async (t) => {
  const { root, log, env } = await fixture(t);
  const result = spawnSync("bash", [join(root, "build_mac.sh")], {
    env: { ...env, BUILD_TEST_FAIL: "1" }, encoding: "utf8",
  });
  assert.equal(result.status, 7);
  assert.equal((await readFile(log, "utf8")).trim(), "npm --prefix frontend run build");
});

test("Mac packaging refuses a non-Mac host", async (t) => {
  const { root, env } = await fixture(t);
  const result = spawnSync("bash", [join(root, "build_mac.sh")], {
    env: { ...env, BUILD_TEST_OS: "Linux" }, encoding: "utf8",
  });
  assert.equal(result.status, 1);
  assert.match(result.stderr, /requires macOS/);
});
