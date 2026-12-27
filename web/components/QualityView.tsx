import {
  answerRows,
  type EvalResult,
  isNotQuality,
  type QualityData,
  questionCount,
  retrievalRows,
} from "@/lib/quality";

function NotQualityBanner({ r }: { r: EvalResult }) {
  if (!isNotQuality(r)) return null;
  return (
    <p className="banner-warn" role="note">
      NOT A QUALITY RESULT — these numbers come from the {r.llm} model client (llm=&quot;{r.llm}&quot;).
      They only show that the pipeline runs; they say nothing about answer quality.
    </p>
  );
}

function Meta({ r }: { r: EvalResult }) {
  const n = questionCount(r);
  return (
    <dl className="meta">
      <dt>Measured at</dt>
      <dd>{r.measured_at}</dd>
      <dt>Git commit</dt>
      <dd>
        <code>{r.git_sha}</code>
      </dd>
      <dt>Questions</dt>
      <dd>{n === null ? "not recorded" : n}</dd>
      <dt>Model replies</dt>
      <dd>{r.llm}</dd>
      {r.notes ? (
        <>
          <dt>Notes</dt>
          <dd>{r.notes}</dd>
        </>
      ) : null}
    </dl>
  );
}

export function RetrievalSection({ r }: { r: EvalResult | null }) {
  return (
    <section>
      <h2>Search: is the right section in the top 5?</h2>
      {!r ? (
        <p className="muted">Not measured yet.</p>
      ) : (
        <>
          <NotQualityBanner r={r} />
          <Meta r={r} />
          <table>
            <thead>
              <tr>
                <th>Search mode</th>
                <th>hit@5</th>
                <th>MRR@5</th>
                <th>questions</th>
              </tr>
            </thead>
            <tbody>
              {retrievalRows(r).map((row) => (
                <tr key={row.mode}>
                  <td>{row.mode}</td>
                  <td>{row.hit}</td>
                  <td>{row.mrr}</td>
                  <td>{row.n}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
    </section>
  );
}

export function AnswerSection({ r }: { r: EvalResult | null }) {
  return (
    <section>
      <h2>Answers: correct, cited, right version, refuses when it should</h2>
      {!r ? (
        <p className="muted">Not measured yet.</p>
      ) : (
        <>
          <NotQualityBanner r={r} />
          <Meta r={r} />
          <table>
            <tbody>
              {answerRows(r).map((row) => (
                <tr key={row.label}>
                  <th scope="row">{row.label}</th>
                  <td>{row.value}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
    </section>
  );
}

export function QualityView({ data }: { data: QualityData }) {
  return (
    <>
      <RetrievalSection r={data.retrieval} />
      <AnswerSection r={data.answer} />
    </>
  );
}
