"""Answering as a LangGraph state machine.

retrieve -> write -> check -> done
              |        |
              |        +-- failed, attempt 1 --> widen (retrieve more) -> write -> check
              +-- INSUFFICIENT, attempt 1 ----> widen
failed / INSUFFICIENT on attempt 2 -> refuse (show the closest sections)
budget used up or rate-limited at any point -> budget_exhausted (sections, no answer)
"""

from __future__ import annotations

import logging
import operator
import time
from collections.abc import Callable
from typing import Annotated, Any, TypedDict

from langgraph.graph import END, START, StateGraph

from gatekube.answer.citations import (
    Statement,
    deterministic_check,
    is_insufficient,
    split_statements,
)
from gatekube.answer.prompts import (
    CheckerParseError,
    build_checker_request,
    build_writer_request,
    parse_checker,
)
from gatekube.llm.types import BudgetExhausted, LLMClient, LLMError, LLMReply, RateLimited
from gatekube.settings import Settings
from gatekube.types import Hit, hit_json

# query, version, top_n, candidate pool -> hits (best first)
SearchFn = Callable[[str, str, int, int], list[Hit]]

log = logging.getLogger(__name__)


class AnswerState(TypedDict, total=False):
    question: str
    version: str
    purpose: str
    attempt: int
    hits: list[Hit]
    answer: str | None
    statements: list[Statement]
    insufficient: bool
    check_passed: bool
    problems: Annotated[list[dict], operator.add]
    replies: Annotated[list[tuple[str, LLMReply]], operator.add]  # (role, reply)
    status: str | None
    error: str | None


class Answerer:
    def __init__(self, settings: Settings, llm: LLMClient, search_fn: SearchFn):
        self.s, self.llm, self.search_fn = settings, llm, search_fn
        self.graph = self._build()

    # ---------- nodes ----------

    def _retrieve(self, st: AnswerState) -> dict:
        attempt = st.get("attempt", 0) + 1
        if attempt == 1:
            n, cand = self.s.top_n, self.s.rerank_candidates
        else:
            n, cand = self.s.widen_top_n, self.s.widen_candidates
        hits = self.search_fn(st["question"], st["version"], n, cand)
        return {
            "attempt": attempt,
            "hits": hits,
            "answer": None,
            "statements": [],
            "insufficient": False,
            "check_passed": False,
        }

    def _call(self, role: str, req) -> tuple[LLMReply | None, dict]:
        try:
            reply = self.llm.complete(req)
        except (BudgetExhausted, RateLimited) as e:
            return None, {"status": "budget_exhausted", "error": f"{type(e).__name__}: {e}"}
        except LLMError as e:
            return None, {"status": "error", "error": f"{type(e).__name__}: {e}"}
        return reply, {"replies": [(role, reply)]}

    def _write(self, st: AnswerState) -> dict:
        sections = [h.section for h in st["hits"]]
        if not sections:
            return {"insufficient": True}
        req = build_writer_request(
            self.s, st["question"], st["version"], sections, purpose=st["purpose"]
        )
        reply, upd = self._call("writer", req)
        if reply is None:
            return upd
        if is_insufficient(reply.text) or not reply.text.strip():
            return {**upd, "insufficient": True}
        return {**upd, "answer": reply.text.strip(), "statements": split_statements(reply.text)}

    def _check(self, st: AnswerState) -> dict:
        sections = [h.section for h in st["hits"]]
        attempt = st["attempt"]
        problems = deterministic_check(st["statements"], sections, st["version"])
        upd: dict[str, Any] = {}
        if not problems:
            req = build_checker_request(
                self.s, st["version"], st["statements"], sections, purpose=st["purpose"]
            )
            reply, upd = self._call("checker", req)
            if reply is None:
                return upd
            try:
                verdicts = parse_checker(reply.text, len(st["statements"]))
                problems = [
                    {"kind": "unsupported", "statement": v["i"], "detail": v["reason"][:200]}
                    for v in verdicts
                    if not v["supported"]
                ]
            except CheckerParseError as e:
                problems = [{"kind": "checker_invalid", "statement": None, "detail": str(e)}]
        problems = [{**p, "attempt": attempt} for p in problems]
        return {**upd, "problems": problems, "check_passed": not problems}

    def _done(self, st: AnswerState) -> dict:
        return {"status": "answered"}

    def _refuse(self, st: AnswerState) -> dict:
        return {"status": "refused", "answer": None}

    # ---------- routing ----------

    def _after_write(self, st: AnswerState) -> str:
        if st.get("status"):
            return END
        if st.get("insufficient"):
            return "retrieve" if st["attempt"] == 1 else "refuse"
        return "check"

    def _after_check(self, st: AnswerState) -> str:
        if st.get("status"):
            return END
        if st.get("check_passed"):
            return "done"
        return "retrieve" if st["attempt"] == 1 else "refuse"

    def _build(self):
        g = StateGraph(AnswerState)
        g.add_node("retrieve", self._retrieve)
        g.add_node("write", self._write)
        g.add_node("check", self._check)
        g.add_node("done", self._done)
        g.add_node("refuse", self._refuse)
        g.add_edge(START, "retrieve")
        g.add_edge("retrieve", "write")
        g.add_conditional_edges("write", self._after_write, ["check", "retrieve", "refuse", END])
        g.add_conditional_edges("check", self._after_check, ["done", "retrieve", "refuse", END])
        g.add_edge("done", END)
        g.add_edge("refuse", END)
        return g.compile()

    # ---------- public ----------

    def ask(self, question: str, version: str, purpose: str = "demo") -> dict:
        t0 = time.perf_counter()
        st: AnswerState = self.graph.invoke(
            {
                "question": question,
                "version": version,
                "purpose": purpose,
                "problems": [],
                "replies": [],
            }
        )
        return self._response(st, version, t0)

    def _response(self, st: AnswerState, version: str, t0: float) -> dict:
        status = st.get("status") or "error"
        hits: list[Hit] = st.get("hits") or []
        answered = status == "answered"
        citations = []
        if answered:
            seen: list[int] = []
            for s in st.get("statements") or []:
                seen += [n for n in s.cites if n not in seen]
            for n in seen:
                sec = hits[n - 1].section
                citations.append(
                    {
                        "n": n,
                        "url": sec.url,
                        "page_path": sec.page_path,
                        "anchor": sec.anchor,
                        "heading_path": list(sec.heading_path),
                        "version": sec.version,
                    }
                )
        replies = st.get("replies") or []
        writer = [r for role, r in replies if role == "writer"]
        problems = st.get("problems") or []
        if st.get("error"):
            # Full error text goes to the server log only; clients get the error type.
            log.warning("answer %s: %s", status, st["error"])
            problems = [
                *problems,
                {
                    "kind": status,
                    "statement": None,
                    "detail": st["error"].split(":", 1)[0],
                    "attempt": st.get("attempt", 1),
                },
            ]
        return {
            "status": status,
            "version": version,
            "answer": st.get("answer") if answered else None,
            "citations": citations,
            "closest_sections": [hit_json(h) for h in hits[: self.s.top_n]],
            "attempts": st.get("attempt", 1),
            "check": {"passed": bool(answered and st.get("check_passed")), "problems": problems},
            "usage": {
                "calls": len(replies),
                "prompt_tokens": sum(r.prompt_tokens for _, r in replies),
                "completion_tokens": sum(r.completion_tokens for _, r in replies),
                "cached": bool(replies) and all(r.cached for _, r in replies),
            },
            "models": {
                "writer": writer[-1].model if writer else self.s.writer_model,
                "checker": self.s.checker_model,
            },
            "llm": self.llm.source,
            "took_ms": round((time.perf_counter() - t0) * 1000, 2),
        }
