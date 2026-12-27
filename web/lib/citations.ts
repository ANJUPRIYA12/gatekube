import type { Citation } from "./api";

export type AnswerPart =
  | { kind: "text"; text: string }
  | { kind: "cite"; n: number; url: string | null };

/** Split answer text into plain text and [n] citation markers linked to their sections.
 *  A marker with no matching citation keeps its text but gets no link. */
export function splitCitations(answer: string, citations: Citation[]): AnswerPart[] {
  const byN = new Map(citations.map((c) => [c.n, c.url]));
  const parts: AnswerPart[] = [];
  const re = /\[(\d+)\]/g;
  let last = 0;
  for (const m of answer.matchAll(re)) {
    const i = m.index ?? 0;
    if (i > last) parts.push({ kind: "text", text: answer.slice(last, i) });
    const n = Number(m[1]);
    parts.push({ kind: "cite", n, url: byN.get(n) ?? null });
    last = i + m[0].length;
  }
  if (last < answer.length) parts.push({ kind: "text", text: answer.slice(last) });
  return parts;
}

/** Only http(s) links are rendered; anything else is shown as text. */
export function safeUrl(url: string | null | undefined): string | null {
  if (!url) return null;
  try {
    const u = new URL(url);
    return u.protocol === "https:" || u.protocol === "http:" ? u.toString() : null;
  } catch {
    return null;
  }
}
