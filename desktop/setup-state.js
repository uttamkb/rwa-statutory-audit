const fs = require("fs");
const path = require("path");
const { randomUUID } = require("crypto");

const STATE_FILE = "setup-state.json";
const PROFILE_ID = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

function readState(root) {
  let contents;
  try {
    contents = fs.readFileSync(path.join(root, STATE_FILE), "utf8");
  } catch (error) {
    if (error.code === "ENOENT") return null;
    throw error;
  }
  let state;
  try {
    state = JSON.parse(contents);
  } catch {
    throw new Error("The setup state is unreadable. Your existing audit data was not changed.");
  }
  if (!state || typeof state.installation !== "string" ||
      (state.profile !== "legacy" && (typeof state.profile !== "string" || !PROFILE_ID.test(state.profile)))) {
    throw new Error("The setup state is invalid. Your existing audit data was not changed.");
  }
  return state;
}

function dataDirectory(root, profile) {
  if (profile === "legacy") return root;
  const directory = path.join(root, "profiles", profile);
  try {
    if (!fs.lstatSync(directory).isDirectory()) throw new Error("Not a directory");
  } catch (error) {
    if (error.code && error.code !== "ENOENT") throw error;
    throw new Error("The selected setup data folder is missing or invalid. Your existing audit data was not changed.");
  }
  return directory;
}

function getSetupStatus(root, installation) {
  const state = readState(root);
  return {
    needsChoice: !state || state.installation !== installation,
    dataDir: state ? dataDirectory(root, state.profile) : root,
  };
}

function saveSetupChoice(root, installation, choice) {
  if (!["upgrade", "fresh"].includes(choice) || typeof installation !== "string" || !installation) {
    throw new Error("Invalid setup choice.");
  }
  const state = readState(root);
  if (state) dataDirectory(root, state.profile);
  let profile = state?.profile || "legacy";
  if (choice === "fresh") {
    const profiles = path.join(root, "profiles");
    fs.mkdirSync(profiles, { recursive: true, mode: 0o700 });
    profile = randomUUID();
    fs.mkdirSync(path.join(profiles, profile), { mode: 0o700 });
  }
  const temp = path.join(root, `${STATE_FILE}.${randomUUID()}.tmp`);
  fs.writeFileSync(temp, JSON.stringify({ installation, profile }), { encoding: "utf8", mode: 0o600, flag: "wx" });
  fs.renameSync(temp, path.join(root, STATE_FILE));
  return dataDirectory(root, profile);
}

module.exports = { getSetupStatus, saveSetupChoice };
