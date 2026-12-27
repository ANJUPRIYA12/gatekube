import { mkdtemp, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import path from "node:path";

import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { QualityView } from "@/components/QualityView";
import { loadQuality } from "@/lib/load-quality";
import type { EvalResult } from "@/lib/quality";

// Hand-made fixtures for rendering only; not measurements.
const answer = (llm: string): EvalResult => ({
  kind: "answer",
  measured_at: "2027-01-02T03:04:05Z",
  git_sha: "abc1234",
  llm,
  question_ids: ["q001", "q002"],
  metrics: { answer_correct_rate: 0.5, p95_latency_ms: 1234 },
});

describe("quality page", () => {
  it("says 'not measured yet' when there are no result files", () => {
    const html = renderToStaticMarkup(<QualityView data={{ retrieval: null, answer: null }} />);
    expect(html.match(/Not measured yet/g)).toHaveLength(2);
  });

  it("puts a prominent NOT A QUALITY RESULT banner on fake and recorded results", () => {
    for (const llm of ["fake", "recorded"]) {
      const html = renderToStaticMarkup(<QualityView data={{ retrieval: null, answer: answer(llm) }} />);
      expect(html).toContain("NOT A QUALITY RESULT");
      expect(html).toContain("banner-warn");
    }
    const real = renderToStaticMarkup(<QualityView data={{ retrieval: null, answer: answer("groq") }} />);
    expect(real).not.toContain("NOT A QUALITY RESULT");
  });

  it("shows metadata and only numbers that are in the file", () => {
    const html = renderToStaticMarkup(<QualityView data={{ retrieval: null, answer: answer("groq") }} />);
    expect(html).toContain("2027-01-02T03:04:05Z");
    expect(html).toContain("abc1234");
    expect(html).toContain("<dd>2</dd>"); // question count
    expect(html).toContain("0.500");
    expect(html).toContain("1234");
    expect(html).toContain("not measured"); // e.g. citation_valid_rate is absent
  });

  it("renders every retrieval mode in the file", () => {
    const r: EvalResult = {
      kind: "retrieval",
      measured_at: "t",
      git_sha: "s",
      llm: "none",
      metrics: { keyword: { hit_at_5: 0.4, mrr_at_5: 0.3, n: 50 }, hybrid_rerank: { hit_at_5: 0.9, n: 50 } },
    };
    const html = renderToStaticMarkup(<QualityView data={{ retrieval: r, answer: null }} />);
    expect(html).toContain("keyword");
    expect(html).toContain("hybrid_rerank");
    expect(html).toContain("0.900");
  });

  it("loads result files and ignores missing or broken ones", async () => {
    const dir = await mkdtemp(path.join(tmpdir(), "q-"));
    await writeFile(path.join(dir, "answer.json"), JSON.stringify(answer("fake")));
    await writeFile(path.join(dir, "retrieval.json"), "{not json");
    const data = await loadQuality(dir);
    expect(data.answer?.llm).toBe("fake");
    expect(data.retrieval).toBeNull();
  });
});
