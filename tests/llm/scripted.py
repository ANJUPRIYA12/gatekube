"""A test double whose replies/errors are scripted per model."""

from gatekube.llm.types import LLMReply


class ScriptedClient:
    source = "fake"

    def __init__(self, script=None, default="ok [1]."):
        self.script = {k: list(v) for k, v in (script or {}).items()}
        self.default = default
        self.calls = []

    def complete(self, req):
        self.calls.append(req)
        queue = self.script.get(req.model)
        item = queue.pop(0) if queue else self.default
        if isinstance(item, Exception):
            raise item
        if callable(item):
            item = item(req)
        return LLMReply(item, 100, 20, req.model, source="fake")
