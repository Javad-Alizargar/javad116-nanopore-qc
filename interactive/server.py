"""Serve the threshold solver through an isolated loopback HTTP endpoint."""

import argparse
import json
from http.server import HTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlsplit

from solver import Experiment, InputError


API_PATH = "/javad116/api/solve"
BODY_LIMIT = 2048


def make_handler(experiment, web_dir=None):
    class Request(BaseHTTPRequestHandler):
        server_version = "Javad116"

        def send_payload(self, status, value, headers=None):
            body = json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            for name, val in (headers or {}).items():
                self.send_header(name, val)
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            path = urlsplit(self.path).path
            if path == "/healthz":
                self.send_payload(200, {"status": "ok", "fixture": experiment.data["version"]})
                return
            if path == API_PATH:
                self.send_payload(405, {"error": "請使用 POST 送出求解條件。"}, {"Allow": "POST"})
                return
            if web_dir:
                local = {"/": ("index.html", "text/html; charset=utf-8"),
                         "/javad116": ("index.html", "text/html; charset=utf-8"),
                         "/javad116/": ("index.html", "text/html; charset=utf-8"),
                         "/javad116/lab-v2.css": ("lab-v2.css", "text/css; charset=utf-8"),
                         "/javad116/lab-v2.js": ("lab-v2.js", "text/javascript; charset=utf-8")}.get(path)
                if local:
                    filename, content_type = local
                    body = (web_dir / filename).read_bytes()
                    self.send_response(200)
                    self.send_header("Content-Type", content_type)
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
            self.send_payload(404, {"error": "找不到這個端點。"})

        def do_POST(self):
            if urlsplit(self.path).path != API_PATH:
                self.send_payload(404, {"error": "找不到這個端點。"})
                return
            if self.headers.get_content_type() != "application/json":
                self.send_payload(415, {"error": "請以 application/json 提交條件。"})
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                length = 0
            if length <= 0:
                self.send_payload(400, {"error": "缺少 JSON 內容。"})
                return
            if length > BODY_LIMIT:
                self.send_payload(413, {"error": "請求內容超過大小限制。"})
                return
            try:
                raw = json.loads(self.rfile.read(length))
            except (UnicodeError, json.JSONDecodeError):
                self.send_payload(400, {"error": "無法讀取 JSON。"})
                return
            try:
                result = experiment.solve(raw)
            except InputError as exc:
                self.send_payload(422, {"field": exc.field, "error": str(exc)})
                return
            self.send_payload(200, result)

    return Request


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--port", default=7316, type=int)
    cli.add_argument("--preview", action="store_true", help="Serve local UI files for a device preview.")
    args = cli.parse_args()
    web = Path(__file__).with_name("web") if args.preview else None
    experiment = Experiment()
    with HTTPServer(("127.0.0.1", args.port), make_handler(experiment, web)) as service:
        print(f"Listening on http://127.0.0.1:{args.port}/javad116/", flush=True)
        service.serve_forever()


if __name__ == "__main__":
    main()
