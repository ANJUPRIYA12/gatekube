// Copy the newest real-or-labelled eval results from ../eval/results into public/quality/
// so the Quality page can show them. Runs before `next build`.
// Picks, per kind (retrieval, answer), the file with the latest measured_at. Never edits numbers.
import { copyFile, mkdir, readdir, readFile, rm } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const src = process.env.QUALITY_RESULTS_DIR ?? path.resolve(here, "..", "..", "eval", "results");
const dest = path.resolve(here, "..", "public", "quality");

await mkdir(dest, { recursive: true });
for (const kind of ["retrieval", "answer"]) await rm(path.join(dest, `${kind}.json`), { force: true });

let files = [];
try {
  files = (await readdir(src)).filter((f) => f.endsWith(".json"));
} catch {
  console.log(`copy-quality: no results folder at ${src}; the page will say "not measured yet"`);
}

const newest = {};
for (const f of files) {
  let data;
  try {
    data = JSON.parse(await readFile(path.join(src, f), "utf8"));
  } catch {
    continue;
  }
  if (!["retrieval", "answer"].includes(data?.kind) || typeof data.measured_at !== "string") continue;
  const cur = newest[data.kind];
  if (!cur || data.measured_at > cur.measured_at) newest[data.kind] = { file: f, measured_at: data.measured_at };
}

for (const [kind, { file }] of Object.entries(newest)) {
  await copyFile(path.join(src, file), path.join(dest, `${kind}.json`));
  console.log(`copy-quality: ${kind} <- ${file}`);
}
if (!Object.keys(newest).length) console.log("copy-quality: no retrieval/answer results yet");
