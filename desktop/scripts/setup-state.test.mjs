import { test } from "node:test";
import assert from "node:assert/strict";
import { mkdtempSync, mkdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { getSetupStatus, saveSetupChoice } from "../setup-state.js";

function fixture(t) {
  const root = mkdtempSync(join(tmpdir(), "rwa-setup-state-"));
  t.after(() => rmSync(root, { recursive: true, force: true }));
  return root;
}

test("upgrading retains existing data and only asks again for a different installation", (t) => {
  const root = fixture(t);
  const original = join(root, "rwa_audit.db");
  writeFileSync(original, "synthetic audit");
  assert.equal(getSetupStatus(root, "install-a").needsChoice, true);
  assert.equal(saveSetupChoice(root, "install-a", "upgrade"), root);
  assert.deepEqual(getSetupStatus(root, "install-a"), { needsChoice: false, dataDir: root });
  assert.equal(getSetupStatus(root, "install-b").needsChoice, true);
  assert.equal(readFileSync(original, "utf8"), "synthetic audit");
});

test("fresh setup isolates the new database and leaves previous data unchanged", (t) => {
  const root = fixture(t);
  const previousFiles = {
    "rwa_audit.db": "synthetic old audit",
    "rwa_audit.db-wal": "synthetic write-ahead log",
    "rwa_audit.db-shm": "synthetic shared memory",
    "gdrive_token.json": "synthetic old credentials",
    "gdrive_client_config.json": "synthetic client config",
    "gdrive_account.json": "synthetic account metadata",
  };
  for (const [name, content] of Object.entries(previousFiles)) writeFileSync(join(root, name), content);
  saveSetupChoice(root, "install-a", "upgrade");
  const fresh = saveSetupChoice(root, "install-b", "fresh");
  assert.notEqual(fresh, root);
  writeFileSync(join(fresh, "rwa_audit.db"), "synthetic fresh audit");
  for (const [name, content] of Object.entries(previousFiles)) {
    assert.equal(readFileSync(join(root, name), "utf8"), content);
  }
  assert.deepEqual(getSetupStatus(root, "install-b"), { needsChoice: false, dataDir: fresh });
  assert.equal(saveSetupChoice(root, "install-c", "upgrade"), fresh);
});

test("invalid or missing active setup data stops startup rather than replacing it", (t) => {
  const root = fixture(t);
  writeFileSync(join(root, "setup-state.json"), "{bad json");
  assert.throws(() => getSetupStatus(root, "install-a"), /setup/i);
  writeFileSync(join(root, "setup-state.json"), JSON.stringify({
    installation: "install-a", profile: "../outside",
  }));
  assert.throws(() => getSetupStatus(root, "install-a"), /setup/i);
  mkdirSync(join(root, "profiles"));
  writeFileSync(join(root, "setup-state.json"), JSON.stringify({
    installation: "install-a", profile: "00000000-0000-4000-8000-000000000000",
  }));
  assert.throws(() => getSetupStatus(root, "install-a"), /setup/i);
});
