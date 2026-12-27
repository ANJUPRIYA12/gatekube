import { readFile } from "node:fs/promises";
import path from "node:path";

import type { EvalResult, QualityData } from "./quality";

async function readResult(file: string): Promise<EvalResult | null> {
  try {
    const data = JSON.parse(await readFile(file, "utf8"));
    return data && typeof data === "object" && data.metrics ? (data as EvalResult) : null;
  } catch {
    return null;
  }
}

/** Reads public/quality/{retrieval,answer}.json at build time. Missing file -> null. */
export async function loadQuality(dir = path.join(process.cwd(), "public", "quality")): Promise<QualityData> {
  const [retrieval, answer] = await Promise.all([
    readResult(path.join(dir, "retrieval.json")),
    readResult(path.join(dir, "answer.json")),
  ]);
  return { retrieval, answer };
}
