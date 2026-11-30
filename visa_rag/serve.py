"""Tiny HTTP server: static demo + JSON API. Stdlib only."""
import json
import pathlib
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .answer import compose
from .index import load_index

ROOT = pathlib.Path(__file__).resolve().parent.parent
STATIC = ROOT / "docs"


def make_handler(index):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _send(self, code, body, ctype):
            data = body.encode() if isinstance(body, str) else body
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path == "/api/ask":
                q = urllib.parse.parse_qs(parsed.query).get("q", [""])[0]
                if not q.strip():
                    self._send(400, '{"error":"missing q"}', "application/json")
                    return
                self._send(200, json.dumps(compose(q, index), ensure_ascii=False),
                           "application/json; charset=utf-8")
                return
            path = parsed.path.strip("/") or "index.html"
            target = (STATIC / path).resolve()
            if not str(target).startswith(str(STATIC.resolve())) or not target.is_file():
                self._send(404, "not found", "text/plain")
                return
            ctype = ("text/html; charset=utf-8" if target.suffix == ".html"
                     else "application/javascript" if target.suffix == ".js"
                     else "application/json" if target.suffix == ".json"
                     else "text/css" if target.suffix == ".css" else "text/plain")
            self._send(200, target.read_bytes(), ctype)

    return Handler


def serve(port: int = 8000) -> None:
    index = load_index()
    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(index))
    print(f"serving on http://127.0.0.1:{port} (static demo + /api/ask?q=...)")
    server.serve_forever()
