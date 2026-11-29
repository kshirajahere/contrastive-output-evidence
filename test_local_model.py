import http.client
import json
import subprocess
import sys
import threading
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from cross_localization import CASES, locate, review
from demo import live, self_audit
from demo.__main__ import LabServer
from demo.local_model import LocalModel


class LocalModelTests(unittest.TestCase):
    def test_live_entry_points_require_a_backend(self):
        with patch("demo.live.model_message") as hosted:
            with self.assertRaisesRegex(TypeError, "backend"):
                live.review("first", {})
            with self.assertRaisesRegex(TypeError, "backend"):
                self_audit.live_request("generate", {"task": "Return the sum of two inputs."})
            hosted.assert_not_called()

    def test_review_handles_python_parser_depth_failure(self):
        code = "def audited_function(n):\n    return n"
        calls = [{"args": [1], "kwargs": {}}, {"args": [2], "kwargs": {}}]
        with patch("ast.parse", side_effect=RecursionError):
            self.assertIsNone(self_audit.parse_code(json.dumps({"code": code})))
            with self.assertRaisesRegex(ValueError, "valid Python"):
                live.make_request("first", dict(before=code, line=2, replacement="    return n + 1", calls=calls))

    def test_localization_rejects_invalid_arguments_before_loading_the_model(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "cases.json"
            case = json.loads(CASES.read_bytes())[0]
            for value, expected in (
                (["--requirement", ""], "--source and a nonempty --requirement"),
                (["--cases", str(path)], "Invalid localization case 1"),
            ):
                path.write_text(json.dumps([dict(case, specs=[])]), encoding="utf-8")
                result = subprocess.run([sys.executable, "cross_localization.py", "review", *value],
                                        capture_output=True, text=True, timeout=10)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(expected, result.stderr)

    def test_runner_takes_paths_and_ignores_remote_llama_defaults(self):
        with TemporaryDirectory(prefix="model with spaces-") as directory:
            model = Path(directory) / "example model.gguf"
            model.write_bytes(b"GGUF")
            runner = LocalModel(model, sys.executable)

            def process(argv, **kwargs):
                self.assertEqual(argv[argv.index("-m") + 1], str(model.resolve()))
                self.assertEqual(Path(argv[argv.index("-f") + 1]).read_text(encoding="utf-8"), "local prompt")
                self.assertNotIn("LLAMA_ARG_HF_REPO", kwargs["env"])
                self.assertEqual(kwargs["stdin"], subprocess.DEVNULL)
                return subprocess.CompletedProcess(argv, 0, '{"line":"none"} [end of text]\n', "")

            with patch.dict("os.environ", {"LLAMA_ARG_HF_REPO": "unused/remote"}):
                with patch("demo.local_model.subprocess.run", side_effect=process):
                    self.assertEqual(json.loads(runner("local prompt", {})), {"line": "none"})

    def test_localization_fixture_and_schema(self):
        cases = json.loads(CASES.read_bytes())
        self.assertTrue(cases)
        code = "def double(n):\n\n    return n\n"

        def predict(prompt, schema):
            self.assertIn(" 3     return n", prompt)
            self.assertEqual(schema["properties"]["line"]["enum"], ["1", "3", "none", "unknown"])
            return '{"line":"3"}'

        self.assertEqual(locate({"prose": "Return twice n."}, code, predict), "3")
        with self.assertRaisesRegex(RuntimeError, "invalid line"):
            locate({"prose": "Return twice n."}, code, lambda *_: '{"line":"2"}')

        def abstain(*_):
            return '{"line":"unknown"}'

        abstain.label = "stub"
        result = review(cases[:1], abstain)
        self.assertEqual(len(result["predictions"]), 4)
        self.assertEqual(result["summary"]["cross"]["unknown"], 2)
        self.assertEqual(result["summary"]["cross"]["false_flags"], 0)

    def test_loopback_live_review_uses_injected_local_model(self):
        task = "Return twice the input."
        code = "def audited_function(n): return n * 2"
        answers = iter(({"code": code, "confidence": 90}, {"probes": [{"args": "[3]", "value": "6"}]},
                        {"values": ["6"]}, {"values": ["6"]}, {"values": ["6"]}))
        payloads = []

        def backend(prompt, _):
            payloads.append(json.loads(prompt.rsplit("\n\n", 1)[1]))
            return json.dumps(next(answers))

        backend.label = "local-test-model"
        with LabServer(0, backend) as server:
            worker = threading.Thread(target=server.serve_forever)
            worker.start()
            try:
                connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
                connection.request("GET", "/api/status")
                status = connection.getresponse()
                self.assertEqual(json.loads(status.read()), {"live": True, "model": backend.label})
                for phase in ("generate", "audit"):
                    connection.request("POST", "/api/self-audit",
                                       body=json.dumps({"phase": phase, "sample": {"task": task, "code": code}}),
                                       headers={"Origin": server.origin, "Content-Type": "application/json"})
                    response = connection.getresponse()
                    self.assertEqual(response.status, 200)
                    result = json.loads(response.read())
                    self.assertEqual(result["model"], backend.label)
                self.assertEqual(result["rows"][0]["outcome"], "Supports code")
                self.assertEqual(payloads[1:3], [{"task": task}, {"task": task, "args": [[3]]}])
                self.assertEqual(payloads[3:], [{"source": code, "args": [[3]]}] * 2)
                connection.request("POST", "/api/oversight", body="{}", headers={"Origin": server.origin})
                self.assertEqual(connection.getresponse().status, 404)
                connection.close()
            finally:
                server.shutdown()
                worker.join()
