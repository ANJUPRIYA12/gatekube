import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { AnswerText, AnswerView } from "@/components/AnswerView";
import type { AskResponse } from "@/lib/api";
import { safeUrl, splitCitations } from "@/lib/citations";

const cites = [
  {
    n: 1,
    url: "https://v1-37.docs.kubernetes.io/docs/tasks/run-application/scale-stateful-set/#scaling-statefulsets",
    page_path: "tasks/run-application/scale-stateful-set.md",
    anchor: "scaling-statefulsets",
    heading_path: ["Scale a StatefulSet", "Scaling StatefulSets"],
  },
];

function res(over: Partial<AskResponse>): AskResponse {
  return {
    status: "answered",
    version: "v1.37",
    answer: "In Kubernetes v1.37, use `kubectl scale` [1]. Unknown marker [7].",
    citations: cites,
    closest_sections: [],
    attempts: 1,
    check: { passed: true, problems: [] },
    usage: { calls: 2, prompt_tokens: 0, completion_tokens: 0, cached: false },
    models: { writer: "w", checker: "c" },
    llm: "groq",
    took_ms: 1,
    ...over,
  };
}

describe("citation links", () => {
  it("splits markers and links them to the versioned docs URL", () => {
    const parts = splitCitations("A [1] b [2].", cites);
    expect(parts).toEqual([
      { kind: "text", text: "A " },
      { kind: "cite", n: 1, url: cites[0].url },
      { kind: "text", text: " b " },
      { kind: "cite", n: 2, url: null },
      { kind: "text", text: "." },
    ]);
  });

  it("renders [n] as a link to that section; unknown markers are not links", () => {
    const html = renderToStaticMarkup(<AnswerText answer={res({}).answer!} citations={cites} />);
    expect(html).toContain(`href="${cites[0].url}"`);
    expect(html).toContain(">[1]</a>");
    expect(html).toContain('<span class="cite">[7]</span>');
  });

  it("never renders javascript: urls as links", () => {
    expect(safeUrl("javascript:alert(1)")).toBeNull();
    const html = renderToStaticMarkup(
      <AnswerText answer="x [1]" citations={[{ ...cites[0], url: "javascript:alert(1)" }]} />,
    );
    expect(html).not.toContain("javascript:");
  });

  it("labels answers from the fake client", () => {
    expect(renderToStaticMarkup(<AnswerView res={res({ llm: "fake" })} />)).toContain(
      "not a quality result",
    );
    expect(renderToStaticMarkup(<AnswerView res={res({})} />)).not.toContain("not a quality result");
  });

  it("shows closest sections, not an answer, when refused or out of budget", () => {
    const hit = {
      url: cites[0].url,
      page_path: cites[0].page_path,
      page_title: "Scale a StatefulSet",
      heading_path: ["Scale a StatefulSet", "Scaling StatefulSets"],
      anchor: "scaling-statefulsets",
      part: 0,
      text: "Use kubectl scale.",
      score: 1,
      source: "rerank",
    };
    for (const status of ["refused", "budget_exhausted"] as const) {
      const html = renderToStaticMarkup(
        <AnswerView res={res({ status, answer: null, citations: [], closest_sections: [hit] })} />,
      );
      expect(html).toContain(`href="${cites[0].url}"`);
      expect(html).not.toContain("Answer for Kubernetes");
    }
  });
});
