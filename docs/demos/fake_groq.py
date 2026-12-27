"""Local stand-in for the Groq API, for the rate-limit demo only (no network, no real key).

Answers POST /openai/v1/chat/completions like an OpenAI-compatible server would:
the first FAIL_FIRST requests get HTTP 429 with `retry-after` and Groq-style rate-limit headers,
later requests get a RECORDED reply (a fixed JSON body below). Every request is printed so the
demo can show the client waiting for `retry-after` before it tries again.

    python docs/demos/fake_groq.py --port 18900 --fail-first 2 --retry-after 3
"""

from __future__ import annotations

import argparse
import json
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

RECORDED_REPLY = {
    "id": "recorded-demo",
    "object": "chat.completion",
    "model": "recorded",
    "choices": [
        {
            "index": 0,
            "message": {"role": "assistant", "content": "RECORDED REPLY (demo stub, not Groq)."},
            "finish_reason": "stop",
        }
    ],
    "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
}


def make_handler(fail_first: int, retry_after: int):
    state = {"n": 0}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802 (http.server API)
            length = int(self.headers.get("content-length", 0))
            self.rfile.read(length)
            state["n"] += 1
            n = state["n"]
            stamp = time.strftime("%H:%M:%S")
            if n <= fail_first:
                print(f"{stamp} request {n}: 429, retry-after {retry_after}s", flush=True)
                body = json.dumps({"error": {"message": "Rate limit reached (demo stub)"}}).encode()
                self.send_response(429)
                self.send_header("retry-after", str(retry_after))
                self.send_header("x-ratelimit-limit-requests", "100")
                self.send_header("x-ratelimit-remaining-requests", "0")
                self.send_header("x-ratelimit-reset-requests", f"{retry_after}s")
            else:
                print(f"{stamp} request {n}: 200 recorded reply", flush=True)
                body = json.dumps(RECORDED_REPLY).encode()
                self.send_response(200)
                self.send_header("x-ratelimit-remaining-requests", "99")
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):  # quiet default access log
            pass

    return Handler


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=18900)
    ap.add_argument("--fail-first", type=int, default=2)
    ap.add_argument("--retry-after", type=int, default=3)
    a = ap.parse_args()
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), make_handler(a.fail_first, a.retry_after))
    print(f"fake Groq on http://127.0.0.1:{a.port}/openai/v1 (429 x{a.fail_first})", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
