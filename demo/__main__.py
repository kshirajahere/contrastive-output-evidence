"""Build the self-contained replay page or serve live reviews on loopback."""

import argparse
import json
import os
import subprocess
import threading
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import live, oversight, self_audit

HERE = Path(__file__).resolve().parent
OUTPUT = HERE.parent / "output" / "Contrastive-Output-Evidence-Demo.html"


def render():
    html = (HERE / "index.html").read_text(encoding="utf-8")
    data = (HERE / "data.json").read_text(encoding="utf-8").replace("<", "\\u003c")
    audit = (HERE / "audit_data.json").read_text(encoding="utf-8").replace("<", "\\u003c")
    projects = (HERE.parent / "project_cases" / "demo.json").read_text(encoding="utf-8").replace("<", "\\u003c")
    report_path = HERE.parent / "results" / "reviewer_gate_10000.json"
    report = json.loads(report_path.read_bytes())
    direct = {name: report["methods"][f"{name}_direct"]["within_auroc"] for name in ("grok", "jev", "qwen")}
    gate = json.dumps({"prompts": report["candidates"], "tasks": report["parents"], "direct": direct,
                       "paired": report["paired_within"]["grok_direct_minus_jev_direct"]["ci95"]})
    recorded = (HERE.parent / "results" / "jev_generated_oversight.json").read_text(encoding="utf-8").replace("<", "\\u003c")
    return (html.replace("/* STYLE */", (HERE / "style.css").read_text(encoding="utf-8"))
            .replace("/* SCRIPT */", (HERE / "app.js").read_text(encoding="utf-8"))
            .replace("/* AUDIT SCRIPT */", (HERE / "audit.js").read_text(encoding="utf-8"))
            .replace("/* DATA */", data).replace("/* AUDIT DATA */", audit)
            .replace("/* GATE DATA */", gate).replace("/* OVERSIGHT DATA */", recorded)
            .replace("/* PROJECT DATA */", projects)).encode()


class LabServer(ThreadingHTTPServer):
    def __init__(self, port):
        super().__init__(("127.0.0.1", port), LabHandler)
        self.origin = f"http://127.0.0.1:{self.server_port}"
        self.review_slot = threading.Lock()
        self.page = render()


class LabHandler(BaseHTTPRequestHandler):
    def setup(self):
        self.request.settimeout(8)
        super().setup()

    def valid_host(self):
        return self.headers.get("Host") == self.server.origin.removeprefix("http://")

    def send(self, status, body, content_type="application/json; charset=utf-8"):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, status, value):
        self.send(status, json.dumps(value).encode())

    def do_GET(self):
        if not self.valid_host():
            self.send_error(HTTPStatus.FORBIDDEN)
        elif self.path == "/":
            self.send(HTTPStatus.OK, self.server.page, "text/html; charset=utf-8")
        elif self.path == "/api/status":
            self.send_json(HTTPStatus.OK, {"live": True, "model": live.MODEL_LABEL,
                                          "jev": bool(os.environ.get("TYPESAFE_API_KEY"))})
        else:
            self.send_error(HTTPStatus.NOT_FOUND)

    def do_POST(self):
        if self.path not in ("/api/review", "/api/self-audit", "/api/oversight"):
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        if not self.valid_host() or self.headers.get("Origin") != self.server.origin:
            self.send_json(HTTPStatus.FORBIDDEN, {"error": "Open this review from the local demo page."})
            return
        if self.headers.get_content_type() != "application/json":
            self.send_json(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, {"error": "Send a JSON review request."})
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 20000:
                raise ValueError("Use a shorter source and input example.")
            request = live.parse_json(self.rfile.read(size))
            if not isinstance(request, dict) or set(request) != {"phase", "sample"}:
                raise ValueError("Choose a review pass and case.")
        except (ValueError, RecursionError, TimeoutError) as exc:
            message = str(exc) if isinstance(exc, ValueError) else "Use a short JSON review request."
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": message})
            return
        if not self.server.review_slot.acquire(blocking=False):
            self.send_json(HTTPStatus.CONFLICT, {"error": "A model review is already running. Try again in a moment."})
            return
        try:
            phase, sample = request["phase"], request["sample"]
            if self.path == "/api/oversight":
                task = sample.get("task") if isinstance(sample, dict) else None
                code = sample.get("code") if isinstance(sample, dict) else None
                if phase != "oversight" or not isinstance(task, str) or not 12 <= len(task.strip()) <= 2200:
                    raise ValueError("Provide a valid task for Jev to review.")
                if not self_audit.parse_code(json.dumps({"code": code})):
                    raise ValueError("Generate a Python function before requesting Jev oversight.")
                result = oversight.review(task, code)
            else:
                operation = self_audit.live_request if self.path == "/api/self-audit" else live.review
                result = operation(phase, sample)
        except ValueError as exc:
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
        except subprocess.TimeoutExpired:
            self.send_json(HTTPStatus.GATEWAY_TIMEOUT, {"error": "The model took too long. Retry or use the recorded example."})
        except (RuntimeError, OSError) as exc:
            message = str(exc) if isinstance(exc, RuntimeError) else "Could not start Grok Build. Check the local CLI installation."
            self.send_json(HTTPStatus.BAD_GATEWAY, {"error": message})
        else:
            self.send_json(HTTPStatus.OK, result)
        finally:
            self.server.review_slot.release()

    def log_message(self, format, *args):
        pass


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Run the local reviewer with signed-in Grok Build")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    if not args.live:
        OUTPUT.parent.mkdir(exist_ok=True)
        OUTPUT.write_bytes(render())
        print(OUTPUT)
        return
    try:
        live.command()
        with LabServer(args.port) as server:
            print(f"Live review at {server.origin} using {live.MODEL_LABEL}. Press Ctrl+C to stop.", flush=True)
            if not args.no_browser:
                threading.Thread(target=webbrowser.open, args=(server.origin,), daemon=True).start()
            server.serve_forever()
    except KeyboardInterrupt:
        return
    except (RuntimeError, OSError, subprocess.TimeoutExpired) as exc:
        parser.exit(1, f"Could not start live review. {exc}\n")


if __name__ == "__main__":
    main()
