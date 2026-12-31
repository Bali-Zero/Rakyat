// Release pin for the exact public projection checked in the fullstack job.
// The Web build requires only the Node standard library.
import { createHash } from "node:crypto";
import { lstatSync, readFileSync } from "node:fs";

const reviewed =
  "97cc368dfe67c5858f58bdc1f42f500d983147f88cdb0d8301045105f65b3276";
const catalog = new URL(
  "../../src/app/(visa-oracle)/visa-oracle/_lib/source-windows.generated.json",
  import.meta.url,
);
if (
  !lstatSync(catalog).isFile() ||
  createHash("sha256").update(readFileSync(catalog)).digest("hex") !== reviewed
) {
  throw new Error("Unreviewed Visa Oracle source windows");
}

if (process.argv.includes("--ci")) {
  const local = (name) =>
    JSON.parse(readFileSync(new URL("../../" + name, import.meta.url), "utf8"));
  if (
    local("vercel.json").buildCommand !== "npm run build" ||
    !local("package.json").scripts.build.startsWith(
      "LLMS_GENERATE_ARTICLES_ONLY=1 tsx scripts/generate-llms-full.ts && node scripts/visa-oracle/assert-source-windows.mjs && next build --webpack && ",
    )
  ) {
    throw new Error("Verify the Visa Oracle source windows before building");
  }
}
