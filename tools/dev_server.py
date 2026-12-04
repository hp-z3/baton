"""Local dev server: serves app/Web and exposes the engine CLI over HTTP, so the UI can run in a normal
browser with live reload-by-refresh and real data.

    python3 tools/dev_server.py [--port 8765]   ->  http://127.0.0.1:8765/

Binds to 127.0.0.1 only. API calls must be same-origin JSON POSTs (a cross-site page cannot send
those without a CORS preflight, which this server never answers). Note that /api/handoff really
writes into the target agent's store, exactly like the app.
"""
import argparse, json, mimetypes, os, subprocess, sys
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB = os.path.join(ROOT, "app", "Web")
READ_CMDS = {"list", "show", "archive", "history", "plugins", "about"}


def engine_cmd(args):
    return [sys.executable, "-m", "engine.cli", *args]


class Handler(BaseHTTPRequestHandler):
    server_version = "BatonDev/1"

    def log_message(self, fmt, *a):
        sys.stderr.write("[dev] " + (fmt % a) + "\n")

    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        data = body.encode("utf8") if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = self.path.split("?", 1)[0].split("#", 1)[0]
        rel = "index.html" if path in ("", "/") else path.lstrip("/")
        full = os.path.realpath(os.path.join(WEB, rel))
        if not full.startswith(os.path.realpath(WEB) + os.sep) or not os.path.isfile(full):
            return self._send(404, "not found", "text/plain")
        ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript",):
            ctype += "; charset=utf-8"
        with open(full, "rb") as f:
            self._send(200, f.read(), ctype)

    def _json_body(self):
        if not self.headers.get("Content-Type", "").startswith("application/json"):
            raise ValueError("expected application/json")
        origin = self.headers.get("Origin")
        host = self.headers.get("Host", "")
        if origin and origin not in (f"http://{host}",):
            raise ValueError("cross-origin request refused")
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}")

    def do_POST(self):
        try:
            body = self._json_body()
        except Exception as e:
            return self._send(403, json.dumps({"error": str(e)}))
        if self.path == "/api/engine":
            args = body.get("args") or []
            if not args or args[0] not in READ_CMDS or not all(isinstance(a, str) for a in args):
                return self._send(400, json.dumps({"error": "command not allowed"}))
            r = subprocess.run(engine_cmd(args), cwd=ROOT, capture_output=True, text=True)
            if r.returncode != 0 and not r.stdout.strip():
                return self._send(500, r.stderr[-2000:] or "engine failed", "text/plain; charset=utf-8")
            return self._send(200, r.stdout)
        if self.path == "/api/handoff":
            return self._handoff(body.get("args") or [])
        if self.path == "/api/reveal":
            p = body.get("path") or ""
            if not isinstance(p, str) or not os.path.exists(p):
                return self._send(404, "path does not exist", "text/plain")
            subprocess.run(["open", "-R", p])
            return self._send(200, "{}")
        return self._send(404, "not found", "text/plain")

    def _handoff(self, args):
        if not args or args[0] != "handoff" or not all(isinstance(a, str) for a in args):
            return self._send(400, json.dumps({"error": "command not allowed"}))
        if "--events" not in args:
            args = args + ["--events"]
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        p = subprocess.Popen(engine_cmd(args), cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        other = []
        for line in p.stderr:  # progress events arrive here while the engine works
            if line.startswith("@@EVENT "):
                try:
                    ev = json.loads(line[8:])
                except ValueError:
                    continue
                self.wfile.write((json.dumps({"event": ev}, ensure_ascii=False) + "\n").encode("utf8"))
                self.wfile.flush()
            else:
                other.append(line)
        out = p.stdout.read()
        p.wait()
        try:
            msg = {"result": json.loads(out)}
        except ValueError:
            msg = {"error": ("".join(other) or out or "engine failed")[-2000:]}
        self.wfile.write((json.dumps(msg, ensure_ascii=False) + "\n").encode("utf8"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    a = ap.parse_args()
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), Handler)
    print(f"Baton dev server: http://127.0.0.1:{a.port}/", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
