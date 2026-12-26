// Writes THIRD-PARTY-NOTICES.txt beside the built scan reader: the name,
// version, licence and licence text of every package under node_modules that
// is not there for building only. Run by "npm run build".

import { existsSync, readdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const lock = JSON.parse(readFileSync(join(root, "package-lock.json"), "utf8"));
const out = join(root, "..", "src", "isophoricbrain", "screen", "viewer", "THIRD-PARTY-NOTICES.txt");

function licenceText(folder) {
  if (!existsSync(folder)) return "";
  const names = readdirSync(folder).filter((name) => /^(licen[cs]e|copying|notice)/i.test(name)).sort();
  return names.map((name) => readFileSync(join(folder, name), "utf8").trim()).join("\n\n");
}

const entries = [];
for (const [path, info] of Object.entries(lock.packages)) {
  if (!path || info.dev) continue;
  const folder = join(root, path);
  if (!existsSync(join(folder, "package.json"))) continue;
  const manifest = JSON.parse(readFileSync(join(folder, "package.json"), "utf8"));
  const repository = typeof manifest.repository === "string" ? manifest.repository : (manifest.repository || {}).url || "";
  entries.push({
    name: manifest.name,
    version: manifest.version,
    licence: typeof manifest.license === "string" ? manifest.license : JSON.stringify(manifest.license || "not stated"),
    repository,
    text: licenceText(folder),
  });
}
entries.sort((a, b) => a.name.localeCompare(b.name) || a.version.localeCompare(b.version));

const lines = [
  "Third-party notices for the scan reader of the IsophoricBrain measuring screen",
  "",
  "The files in this folder were built from the packages listed below. Parts of",
  "these packages are contained in the built files. Each package is under the",
  "licence named with it; the licence texts follow as the packages ship them.",
  "",
];
for (const entry of entries) {
  lines.push("=".repeat(78));
  lines.push(entry.name + " " + entry.version);
  lines.push("Licence: " + entry.licence);
  if (entry.repository) lines.push("Source: " + entry.repository);
  lines.push("");
  lines.push(entry.text || "(The package ships no licence file; see the licence named above.)");
  lines.push("");
}
writeFileSync(out, lines.join("\n").replace(/\r\n/g, "\n"), "utf8");
console.log("notices for " + entries.length + " packages written");
