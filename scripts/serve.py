"""Local studio server (standard library only). Serves the player UI,
accepts a video upload, runs analysis locally, keeps the library.
Binds to 127.0.0.1 only — nothing leaves the computer."""
import argparse
import json
import mimetypes
import os
import re
import sys
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import analyze as analyzer  # noqa: E402
import digest as digester  # noqa: E402
import model_runner  # noqa: E402
import report as reporter  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STORE = analyzer.STORE
ANALYSES = os.path.join(STORE, "analyses")


def safe_id(name):
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40]
    return f"{slug or 'clip'}-{int(time.time())}"


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send_json(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_file(self, path):
        if not os.path.isfile(path):
            return self.send_json({"error": "not found"}, 404)
        data = open(path, "rb").read()
        self.send_response(200)
        self.send_header("Content-Type",
                         mimetypes.guess_type(path)[0] or "application/octet-stream")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Accept-Ranges", "bytes")
        self.end_headers()
        self.wfile.write(data)

    def body(self):
        return self.rfile.read(int(self.headers.get("Content-Length", 0)))

    def analysis_path(self, aid):
        return os.path.join(ANALYSES, aid, "analysis.json")

    def do_GET(self):
        path = self.path.split("?")[0]
        if path in ("/", "/index.html"):
            return self.send_file(os.path.join(ROOT, "studio", "index.html"))
        if path.startswith("/studio/"):
            return self.send_file(os.path.join(ROOT, path.lstrip("/")))
        if path == "/api/models":
            return self.send_json({"models": model_runner.detect(),
                                   "version": model_runner.VERSION})
        if path == "/api/library":
            items = []
            if os.path.isdir(ANALYSES):
                for aid in sorted(os.listdir(ANALYSES), reverse=True):
                    p = self.analysis_path(aid)
                    if os.path.isfile(p):
                        a = json.load(open(p, encoding="utf-8"))
                        items.append({"id": aid, "duration": a["duration"],
                                      "cue_load": a["cue_load"]["label"],
                                      "observations": len(a["observations"]),
                                      "verdict": a["verdict"]})
            return self.send_json(items)
        m = re.match(r"/api/analysis/([\w-]+)$", path)
        if m:
            return self.send_file(self.analysis_path(m.group(1)))
        m = re.match(r"/video/([\w-]+)$", path)
        if m:
            p = self.analysis_path(m.group(1))
            if os.path.isfile(p):
                a = json.load(open(p, encoding="utf-8"))
                return self.send_file(a["video"])
            return self.send_json({"error": "not found"}, 404)
        m = re.match(r"/api/report/([\w-]+)$", path)
        if m:
            p = self.analysis_path(m.group(1))
            if not os.path.isfile(p):
                return self.send_json({"error": "not found"}, 404)
            a = json.load(open(p, encoding="utf-8"))
            out = os.path.join(ANALYSES, m.group(1), "report.html")
            open(out, "w", encoding="utf-8").write(reporter.build_html(a))
            return self.send_file(out)
        return self.send_json({"error": "not found"}, 404)

    def do_POST(self):
        path = self.path.split("?")[0]
        if path == "/api/upload":
            name = self.headers.get("X-Filename", "clip.mp4")
            aid = safe_id(os.path.splitext(name)[0])
            folder = os.path.join(ANALYSES, aid)
            os.makedirs(folder, exist_ok=True)
            ext = os.path.splitext(name)[1].lower() or ".mp4"
            dest = os.path.join(folder, "video" + ext)
            with open(dest, "wb") as f:
                f.write(self.body())
            return self.send_json({"id": aid, "video": dest})
        if path == "/api/analyze":
            req = json.loads(self.body() or b"{}")
            folder = os.path.join(ANALYSES, req["id"])
            video = next((os.path.join(folder, f) for f in os.listdir(folder)
                          if f.startswith("video.")), None)
            transcript_path = None
            if req.get("transcript_text"):
                transcript_path = os.path.join(folder, "transcript.txt")
                open(transcript_path, "w", encoding="utf-8").write(
                    req["transcript_text"])
            try:
                analysis, _ = analyzer.analyze(
                    video, transcript_path, req.get("question_end"),
                    req["id"])
                return self.send_json(analysis)
            except SystemExit as exc:
                return self.send_json({"error": str(exc)}, 400)
            except Exception as exc:
                return self.send_json({"error": f"Analysis failed: {exc}"}, 500)
        if path == "/api/analyze-with-ai":
            # v1.1: the model runs INSIDE the tool — spawn the customer's
            # own Claude Code / Codex / Gemini CLI headless, one click.
            req = json.loads(self.body() or b"{}")
            p = self.analysis_path(req["id"])
            a = json.load(open(p, encoding="utf-8"))
            keys = req.get("models") or []
            if not keys:
                return self.send_json(
                    {"error": "Pick a model first — tick Claude Code, "
                              "Codex or Gemini above."}, 400)
            a, errors = model_runner.run_models(a, keys)
            json.dump(a, open(p, "w", encoding="utf-8"), indent=1)
            if errors and len(errors) == len(keys[:2]):
                first = next(iter(errors.values()))
                return self.send_json(
                    {"error": first["error"],
                     "raw_reply": first.get("raw_reply"),
                     "errors": errors}, 400)
            a["model_errors"] = errors
            return self.send_json(a)
        if path == "/api/digest":
            req = json.loads(self.body() or b"{}")
            a = json.load(open(self.analysis_path(req["id"]), encoding="utf-8"))
            return self.send_json({"digest": digester.build_digest(a),
                                   "models": digester.MODELS})
        if path == "/api/import-reply":
            req = json.loads(self.body() or b"{}")
            p = self.analysis_path(req["id"])
            a = json.load(open(p, encoding="utf-8"))
            try:
                a = digester.import_reply(a, req["reply"], req["model"])
            except Exception as exc:
                return self.send_json({"error": str(exc)}, 400)
            json.dump(a, open(p, "w", encoding="utf-8"), indent=1)
            return self.send_json(a)
        return self.send_json({"error": "not found"}, 404)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args()
    os.makedirs(ANALYSES, exist_ok=True)
    url = f"http://127.0.0.1:{args.port}/"
    print(f"Lies Radar studio: {url}  (Ctrl+C to stop)")
    if not args.no_browser:
        webbrowser.open(url)
    ThreadingHTTPServer(("127.0.0.1", args.port), Handler).serve_forever()
