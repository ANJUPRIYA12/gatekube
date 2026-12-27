import type { AskResponse, SearchHit } from "@/lib/api";
import { safeUrl, splitCitations } from "@/lib/citations";

function NotQualityLabel({ llm }: { llm: string }) {
  if (llm === "groq") return null;
  return (
    <p className="label-warn" role="note">
      Demo reply from the {llm} model client: not a real AI answer and not a quality result.
    </p>
  );
}

function SectionList({ hits }: { hits: SearchHit[] }) {
  if (!hits.length) return <p>No matching sections were found.</p>;
  return (
    <ol className="sections">
      {hits.map((h) => {
        const url = safeUrl(h.url);
        const title = [h.page_title, ...h.heading_path.slice(1)].filter(Boolean).join(" › ");
        return (
          <li key={`${h.page_path}#${h.anchor}#${h.part}`}>
            {url ? <a href={url}>{title || h.page_path}</a> : <span>{title || h.page_path}</span>}
            <p className="snippet">{h.text.slice(0, 280)}{h.text.length > 280 ? "…" : ""}</p>
          </li>
        );
      })}
    </ol>
  );
}

export function AnswerText({ answer, citations }: Pick<AskResponse, "citations"> & { answer: string }) {
  return (
    <p className="answer">
      {splitCitations(answer, citations).map((p, i) => {
        if (p.kind === "text") return <span key={i}>{p.text}</span>;
        const url = safeUrl(p.url);
        return url ? (
          <a key={i} href={url} className="cite" aria-label={`source ${p.n}`}>
            [{p.n}]
          </a>
        ) : (
          <span key={i} className="cite">[{p.n}]</span>
        );
      })}
    </p>
  );
}

export function AnswerView({ res }: { res: AskResponse }) {
  if (res.status === "answered" && res.answer) {
    return (
      <section aria-live="polite">
        <NotQualityLabel llm={res.llm} />
        <h2>Answer for Kubernetes {res.version}</h2>
        <AnswerText answer={res.answer} citations={res.citations} />
        <h3>Sources</h3>
        <ol className="sources">
          {res.citations.map((c) => {
            const url = safeUrl(c.url);
            const label = c.heading_path.join(" › ") || c.page_path;
            return (
              <li key={c.n} value={c.n}>
                {url ? <a href={url}>{label}</a> : label}
              </li>
            );
          })}
        </ol>
      </section>
    );
  }
  if (res.status === "budget_exhausted") {
    return (
      <section aria-live="polite">
        <h2>Today&apos;s AI answer budget is used up</h2>
        <p>
          The free model quota for the demo is spent until 00:00 UTC. Here are the best matching
          sections from the {res.version} docs, without a written answer.
        </p>
        <SectionList hits={res.closest_sections} />
      </section>
    );
  }
  if (res.status === "refused") {
    return (
      <section aria-live="polite">
        <NotQualityLabel llm={res.llm} />
        <h2>The {res.version} docs don&apos;t support an answer</h2>
        <p>
          No answer could be checked against the documentation for this version, so none is
          given. These are the closest sections:
        </p>
        <SectionList hits={res.closest_sections} />
      </section>
    );
  }
  return (
    <section aria-live="polite" className="error">
      <h2>Something went wrong</h2>
      <p>The service could not answer this time. Please try again.</p>
      {res.closest_sections?.length ? <SectionList hits={res.closest_sections} /> : null}
    </section>
  );
}
