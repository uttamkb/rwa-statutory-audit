const { execFileSync } = require("child_process");
const path = require("path");

// There is no Developer ID certificate, so seal the whole bundle ad hoc. Without this macOS
// reports a downloaded app as "damaged"; with it the user can choose "Open Anyway".
module.exports = async (context) => {
  if (context.electronPlatformName !== "darwin") return;
  const app = path.join(context.appOutDir, `${context.packager.appInfo.productFilename}.app`);
  execFileSync("codesign", ["--force", "--deep", "--sign", "-", app], { stdio: "inherit" });
};
