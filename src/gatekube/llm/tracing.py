"""Optional Langfuse tracing of model calls (langfuse>=5, the `tracing` extra).

On only when LANGFUSE_PUBLIC_KEY, LANGFUSE_SECRET_KEY and LANGFUSE_HOST are all set and the
package is installed; otherwise every call goes straight through. Tracing errors never fail
a model call.
"""

from __future__ import annotations

import logging
import os
from contextlib import nullcontext

from gatekube.llm.types import LLMClient, LLMReply, LLMRequest

log = logging.getLogger(__name__)
ENV = ("LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY", "LANGFUSE_HOST")


class TracingClient:
    def __init__(self, inner: LLMClient, langfuse):
        self.inner, self.langfuse = inner, langfuse
        self.source = inner.source

    def _span(self, req: LLMRequest):
        try:
            return self.langfuse.start_as_current_observation(
                name=f"llm.{req.purpose}",
                as_type="generation",
                model=req.model,
                input=[{"role": r, "content": c} for r, c in req.messages],
                model_parameters={
                    "max_tokens": req.max_tokens,
                    "temperature": req.temperature,
                    "reasoning_effort": req.reasoning_effort,
                },
            )
        except Exception as e:  # noqa: BLE001
            log.warning("langfuse tracing disabled for this call: %s", type(e).__name__)
            return nullcontext(None)

    def complete(self, req: LLMRequest) -> LLMReply:
        with self._span(req) as gen:
            reply = self.inner.complete(req)
            if gen is not None:
                try:
                    gen.update(
                        output=reply.text,
                        usage_details={
                            "input": reply.prompt_tokens,
                            "output": reply.completion_tokens,
                        },
                        metadata={
                            "cached": reply.cached,
                            "source": reply.source,
                            "served_model": reply.model,
                        },
                    )
                except Exception as e:  # noqa: BLE001
                    log.warning("langfuse update failed: %s", type(e).__name__)
            return reply


def maybe_trace(client: LLMClient) -> LLMClient:
    if not all(os.environ.get(k) for k in ENV):
        return client
    try:
        from langfuse import Langfuse
    except ImportError:
        log.warning("LANGFUSE_* set but langfuse is not installed (uv sync --extra tracing)")
        return client
    lf = Langfuse(
        public_key=os.environ["LANGFUSE_PUBLIC_KEY"],
        secret_key=os.environ["LANGFUSE_SECRET_KEY"],
        host=os.environ["LANGFUSE_HOST"],
    )
    return TracingClient(client, lf)
