import { test } from "node:test";
import assert from "node:assert/strict";
import { mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { createHash } from "node:crypto";
import { INSTALLERS, prepareRelease, publishRelease } from "./release.mjs";

async function fixture(t) {
  const directory = await mkdtemp(join(tmpdir(), "rwa-release-test-"));
  t.after(() => rm(directory, { recursive: true, force: true }));
  for (const name of INSTALLERS) await writeFile(join(directory, name), `synthetic ${name}`);
  return directory;
}

test("release preparation requires every platform and hashes the actual installer bytes", async (t) => {
  const directory = await fixture(t);
  const release = await prepareRelease(directory, "1234", "2", "a".repeat(40));
  assert.equal(release.tag, "build-1234-2-aaaaaaa");
  const sums = await readFile(join(directory, "SHA256SUMS"), "utf8");
  for (const name of INSTALLERS) {
    const expected = createHash("sha256").update(`synthetic ${name}`).digest("hex");
    assert.ok(sums.includes(`${expected}  ${name}\n`));
  }
  assert.equal(release.assets.length, 4);
});

test("partial builds and invalid release identities cannot be published", async (t) => {
  const directory = await fixture(t);
  await rm(join(directory, INSTALLERS[1]));
  await assert.rejects(prepareRelease(directory, "1234", "1", "b".repeat(40)), /installer/i);
  await assert.rejects(prepareRelease(directory, "1234;bad", "1", "b".repeat(40)), /identity/i);
});

test("publishing stages all assets on a draft before making the prerelease visible", async (t) => {
  const directory = await fixture(t);
  const calls = [];
  await publishRelease(directory, "1234", "1", "c".repeat(40), async (args) => calls.push(args));
  assert.equal(calls.length, 2);
  assert.deepEqual(calls[0].slice(0, 3), ["release", "create", "build-1234-1-ccccccc"]);
  assert.ok(calls[0].includes("--draft"));
  assert.ok(calls[0].includes("--prerelease"));
  assert.ok(calls[0].includes("--latest=false"));
  for (const name of [...INSTALLERS, "SHA256SUMS"]) assert.ok(calls[0].includes(join(directory, name)));
  assert.deepEqual(calls[1].slice(0, 3), ["release", "edit", "build-1234-1-ccccccc"]);
  assert.ok(calls[1].includes("--draft=false"));
});

test("failed draft creation never publishes a partial release", async (t) => {
  const directory = await fixture(t);
  let calls = 0;
  await assert.rejects(publishRelease(directory, "1234", "1", "d".repeat(40), async () => {
    calls += 1;
    throw new Error("upload failed");
  }), /upload failed/);
  assert.equal(calls, 1);
});
