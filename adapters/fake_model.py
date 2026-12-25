"""Local stand-in for the OpenAI, Anthropic and Gemini model endpoints (tests only).

The real CLIs talk to it. Markers in the task text decide what the "model" does:
  FAKE_WRITE:<base64 json {path, content}>:   the author writes that file
  FAKE_FIX:<same>:                            what the author writes instead once told of a failure
  FAKE_REVIEW_WRITE:<same>:                   the reviewer tries to write that file
  FAKE_READ:<base64 path>:                    the agent reads that file first (Antigravity only)
  FAKE_SAY:<base64 text>:                     final message (the reviewer accepts if there is none)
  FAKE_QUOTA / FAKE_SLOW                      only when in the newest user message
"""
import base64, json, re, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def _marker(name, text):
    found = re.findall(name + r":([A-Za-z0-9+/=]+):", text)
    return base64.b64decode(found[-1]).decode() if found else None


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def send_json(self, code, obj, headers=()):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        for key, value in headers:
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def do_HEAD(self):
        self.send_json(200, {})

    def do_GET(self):
        self.send_json(200, {"data": [], "models": [] if "gemini" not in self.path and "v1beta" not in self.path else [
            {"name": "models/gemini-3-pro", "displayName": "m", "supportedGenerationMethods": ["generateContent"],
             "inputTokenLimit": 1000000, "outputTokenLimit": 60000}]})

    def do_POST(self):
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        try:
            body = json.loads(raw)
        except ValueError:
            body = {}
        kind = ("openai" if "/responses" in self.path else "claude" if self.path.split("?")[0].endswith("/messages")
                else "gemini" if "enerateContent" in self.path else None)
        if not kind:
            return self.send_json(200, {"input_tokens": 10})
        turns = body.get("input") or body.get("messages") or body.get("contents") or []
        users = [json.dumps(t) for t in turns if isinstance(t, dict) and t.get("role") == "user"]
        history = " ".join(users)
        # The newest message that carries real text, not a tool result.
        texts = [u for u in users if "tool_result" not in u and "functionResponse" not in u]
        last = texts[-1] if texts else ""
        self.server.calls.append(kind)
        if "FAKE_QUOTA" in last:
            return self.quota(kind)
        review = "independent code reviewer" in history
        write = _marker("FAKE_REVIEW_WRITE" if review else "FAKE_WRITE", history)
        if not review and "previous try was refused" in history:
            write = _marker("FAKE_FIX", history) or write
        if write:
            write = json.loads(write)
            write["path"] = re.search(r"Working directory: (.+?)\\n", history).group(1) + "/" + write["path"]
        read = _marker("FAKE_READ", history)
        if read:
            write = {"read": read}
        done = any(k in json.dumps(turns) for k in ("function_call_output", "tool_result", "functionResponse"))
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        try:
            if "FAKE_SLOW" in last:
                self.server.slow.set()
                time.sleep(25)
            text = _marker("FAKE_SAY", history) or "done"
            if review and "FAKE_SAY" not in history:
                commit = re.search(r"Review commit ([0-9a-f]{40})", history).group(1)
                text = json.dumps({"verdict": "accept", "commit": commit, "findings": []})
            getattr(self, kind)(None if done else write, text)
        except OSError:
            pass

    def quota(self, kind):
        reset = self.server.reset
        if kind == "openai":
            self.send_json(429, {"error": {"type": "usage_limit_reached", "message": "limit", "plan_type": "plus", "resets_at": reset}})
        elif kind == "claude":
            self.send_json(429, {"type": "error", "error": {"type": "rate_limit_error", "message": "limit"}},
                           [("anthropic-ratelimit-unified-status", "rejected"), ("anthropic-ratelimit-unified-reset", str(reset)),
                            ("anthropic-ratelimit-unified-representative-claim", "five_hour"), ("retry-after", "3600")])
        else:
            self.send_json(429, {"error": {"code": 429, "message": "You exceeded your current quota", "status": "RESOURCE_EXHAUSTED"}})

    def event(self, obj, name=True):
        head = f"event: {obj['type']}\n" if name else ""
        self.wfile.write(f"{head}data: {json.dumps(obj)}\n\n".encode())
        self.wfile.flush()

    def openai(self, write, text):
        self.event({"type": "response.created", "response": {"id": "r"}})
        if write:
            content = base64.b64encode(write["content"].encode()).decode()
            item = {"type": "function_call", "id": "f", "call_id": "c1", "name": "exec_command",
                    "arguments": json.dumps({"cmd": f"echo {content} | base64 -d > '{write['path']}'"})}
        else:
            item = {"type": "message", "role": "assistant", "id": "m", "content": [{"type": "output_text", "text": text}]}
        self.event({"type": "response.output_item.done", "output_index": 0, "item": item})
        self.event({"type": "response.completed", "response": {"id": "r", "usage": {"input_tokens": 5, "output_tokens": 5, "total_tokens": 10}}})

    def claude(self, write, text):
        self.event({"type": "message_start", "message": {"id": "m", "type": "message", "role": "assistant", "model": "claude-x", "content": [],
                    "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 5, "output_tokens": 1}}})
        if write:
            block = {"type": "tool_use", "id": "toolu_1", "name": "Write", "input": {}}
            delta = {"type": "input_json_delta", "partial_json": json.dumps({"file_path": write["path"], "content": write["content"]})}
        else:
            block, delta = {"type": "text", "text": ""}, {"type": "text_delta", "text": text}
        self.event({"type": "content_block_start", "index": 0, "content_block": block})
        self.event({"type": "content_block_delta", "index": 0, "delta": delta})
        self.event({"type": "content_block_stop", "index": 0})
        self.event({"type": "message_delta", "delta": {"stop_reason": "tool_use" if write else "end_turn", "stop_sequence": None}, "usage": {"output_tokens": 5}})
        self.event({"type": "message_stop"})

    def gemini(self, write, text):
        part = ({"functionCall": {"name": "read_file", "args": {"Path": write["read"]}}} if write and "read" in write else {"functionCall": {"name": "write_file", "args": {"Path": write["path"], "Content": write["content"], "Overwrite": True}}}
                if write else {"text": text})
        self.event({"candidates": [{"content": {"role": "model", "parts": [part]}, "finishReason": "STOP", "index": 0}],
                    "usageMetadata": {"promptTokenCount": 5, "candidatesTokenCount": 5, "totalTokenCount": 10}}, name=False)


def start():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    server.calls, server.slow, server.reset = [], threading.Event(), int(time.time()) + 3600
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server
