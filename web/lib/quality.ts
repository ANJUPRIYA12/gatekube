// Eval result files (docs/contracts.md section 4), copied into public/quality/ at build time.
// Rule: the page shows only numbers that are in a result file. Nothing is computed or typed.

export type ResultKind = "retrieval" | "answer";

export interface EvalResult {
  kind: ResultKind | string;
  measured_at: string;
  git_sha: string;
  llm: "groq" | "fake" | "recorded" | "none" | string;
  corpus?: Record<string, string>;
  question_ids?: string[];
  metrics: Record<string, unknown>;
  notes?: string;
  merge?: { slices?: number };
}

export interface QualityData {
  retrieval: EvalResult | null;
  answer: EvalResult | null;
}

export const NOT_QUALITY_LLM = ["fake", "recorded"];

export function isNotQuality(r: Pick<EvalResult, "llm">): boolean {
  return NOT_QUALITY_LLM.includes(r.llm);
}

export function questionCount(r: EvalResult): number | null {
  if (Array.isArray(r.question_ids)) return r.question_ids.length;
  const m = r.metrics as Record<string, unknown>;
  if (typeof m.n === "number") return m.n;
  const ns = Object.values(m)
    .map((v) => (v && typeof v === "object" ? (v as Record<string, unknown>).n : undefined))
    .filter((n): n is number => typeof n === "number");
  return ns.length ? Math.max(...ns) : null;
}

export function fmt(v: unknown): string {
  if (typeof v !== "number" || !Number.isFinite(v)) return "not measured";
  return Number.isInteger(v) ? String(v) : v.toFixed(3);
}

/** Rows for a retrieval result: one per search mode found in the file. */
export function retrievalRows(r: EvalResult): { mode: string; hit: string; mrr: string; n: string }[] {
  return Object.entries(r.metrics)
    .filter(([, v]) => v && typeof v === "object")
    .map(([mode, v]) => {
      const m = v as Record<string, unknown>;
      return { mode, hit: fmt(m.hit_at_5), mrr: fmt(m.mrr_at_5), n: fmt(m.n) };
    });
}

export const ANSWER_METRICS: { key: string; label: string }[] = [
  { key: "answer_correct_rate", label: "Answer correct" },
  { key: "citation_valid_rate", label: "Citations valid" },
  { key: "wrong_version_rate", label: "Wrong-version answers" },
  { key: "refusal_correct_rate", label: "Refused when docs can't answer" },
  { key: "false_refusal_rate", label: "Refused when docs could answer" },
  { key: "p50_latency_ms", label: "Latency p50 (ms)" },
  { key: "p95_latency_ms", label: "Latency p95 (ms)" },
  { key: "tokens_per_question", label: "Tokens per question" },
];

export function answerRows(r: EvalResult): { label: string; value: string }[] {
  return ANSWER_METRICS.map(({ key, label }) => ({ label, value: fmt(r.metrics[key]) }));
}
