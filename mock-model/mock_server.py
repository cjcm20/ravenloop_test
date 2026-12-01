"""Servidor HTTP del modelo simulado (solo libreria estandar de Python).
Uso: python mock_server.py   -> escucha en http://localhost:9000
  POST /v1/extract   {"text": "..."}                         -> {"entities": [...], "relations": [...]}
  POST /v1/generate  {"question": "...", "context": [...]}   -> {"answer": "...", "doc_ids": [...], "no_support": bool}
  GET  /v1/health                                            -> {"ok": true}
Si no usas Python, consume este servidor por HTTP desde tu lenguaje.
"""
import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from mock_model import MockModel

M = MockModel()


class H(BaseHTTPRequestHandler):
    def _send(self, code, obj):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/v1/health":
            self._send(200, {"ok": M.health()})
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self):
        try:
            data = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            if self.path == "/v1/extract":
                self._send(200, M.extract(data.get("text", "")))
            elif self.path == "/v1/generate":
                self._send(200, M.generate(data.get("question", ""), data.get("context", [])))
            else:
                self._send(404, {"error": "not found"})
        except Exception as e:
            self._send(400, {"error": str(e)})


if __name__ == "__main__":
    HTTPServer(("0.0.0.0", 9000), H).serve_forever()
