"use client";

import { useRef, useState } from "react";

import { AnswerView } from "@/components/AnswerView";
import { apiBaseUrl, ask, type AskResponse, VERSIONS, type Version } from "@/lib/api";

type State =
  | { kind: "idle" }
  | { kind: "loading" }
  | { kind: "done"; res: AskResponse }
  | { kind: "error"; message: string };

export function AskForm() {
  const [version, setVersion] = useState<Version>("v1.38");
  const [question, setQuestion] = useState("");
  const [state, setState] = useState<State>({ kind: "idle" });
  const abort = useRef<AbortController | null>(null);

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    const base = apiBaseUrl();
    if (!base) {
      setState({ kind: "error", message: "The site is not connected to an API (NEXT_PUBLIC_API_URL is not set)." });
      return;
    }
    abort.current?.abort();
    abort.current = new AbortController();
    setState({ kind: "loading" });
    try {
      const res = await ask(base, question.trim(), version, abort.current.signal);
      setState({ kind: "done", res });
    } catch (err) {
      if ((err as Error).name === "AbortError") return;
      setState({
        kind: "error",
        message:
          (err as Error).message ||
          "Could not reach the API. The free server sleeps when idle; the first request can take up to a minute.",
      });
    }
  }

  return (
    <>
      <form onSubmit={onSubmit} className="ask">
        <label htmlFor="version">Kubernetes version</label>
        <select id="version" value={version} onChange={(e) => setVersion(e.target.value as Version)}>
          {VERSIONS.map((v) => (
            <option key={v} value={v}>
              {v}
            </option>
          ))}
        </select>
        <label htmlFor="question">Your question</label>
        <textarea
          id="question"
          required
          maxLength={2000}
          rows={3}
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          placeholder="How do I give a slow-starting container more time before liveness probes kill it?"
        />
        <button type="submit" disabled={state.kind === "loading" || !question.trim()}>
          {state.kind === "loading" ? "Answering…" : "Ask"}
        </button>
      </form>
      {state.kind === "loading" && (
        <p aria-live="polite" className="muted">
          Searching the {version} docs and checking the answer… (a sleeping free server can take up to a minute to wake)
        </p>
      )}
      {state.kind === "error" && (
        <section role="alert" className="error">
          <h2>Could not get an answer</h2>
          <p>{state.message}</p>
        </section>
      )}
      {state.kind === "done" && <AnswerView res={state.res} />}
    </>
  );
}
