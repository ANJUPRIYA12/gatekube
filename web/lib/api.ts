// Shapes from docs/contracts.md section 3 (POST /ask, GET /search hits).

export const VERSIONS = ["v1.38", "v1.37", "v1.36"] as const;
export type Version = (typeof VERSIONS)[number];

export type LlmSource = "groq" | "fake" | "recorded";

export interface SearchHit {
  url: string;
  page_path: string;
  page_title: string;
  heading_path: string[];
  anchor: string;
  part: number;
  text: string;
  score: number;
  source: string;
}

export interface Citation {
  n: number;
  url: string;
  page_path: string;
  anchor: string;
  heading_path: string[];
}

export interface AskResponse {
  status: "answered" | "refused" | "budget_exhausted" | "error";
  version: string;
  answer: string | null;
  citations: Citation[];
  closest_sections: SearchHit[];
  attempts: number;
  check: { passed: boolean; problems: string[] };
  usage: { calls: number; prompt_tokens: number; completion_tokens: number; cached: boolean };
  models: { writer: string; checker: string };
  llm: LlmSource;
  took_ms: number;
}

export function apiBaseUrl(): string | null {
  const url = process.env.NEXT_PUBLIC_API_URL;
  return url ? url.replace(/\/+$/, "") : null;
}

export async function ask(
  base: string,
  question: string,
  version: Version,
  signal?: AbortSignal,
): Promise<AskResponse> {
  const res = await fetch(`${base}/ask`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ question, version }),
    signal,
  });
  if (!res.ok) {
    let detail = "";
    try {
      const body = await res.json();
      detail = typeof body?.detail === "string" ? body.detail : "";
    } catch {
      // not JSON
    }
    throw new Error(`The API answered ${res.status}${detail ? `: ${detail}` : ""}`);
  }
  return (await res.json()) as AskResponse;
}
