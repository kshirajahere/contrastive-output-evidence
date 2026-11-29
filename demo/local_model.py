"""Run a local GGUF model through llama.cpp with no hosted inference."""

import json
import os
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory


class LocalModel:
    def __init__(self, model, executable="llama-completion"):
        self.path = Path(model).expanduser().resolve()
        if not self.path.is_file():
            raise ValueError(f"GGUF model not found at {self.path}")
        with self.path.open("rb") as stream:
            if stream.read(4) != b"GGUF":
                raise ValueError(f"Expected a GGUF model at {self.path}")
        program = shutil.which(os.path.expanduser(executable))
        if program is None:
            raise ValueError("Install llama-completion or pass its path with --llama.")
        self.executable = Path(program).resolve()
        self.label = self.path.stem

    def __call__(self, prompt, schema):
        with TemporaryDirectory(prefix="coe-local-") as directory:
            folder = Path(directory)
            prompt_file, schema_file = folder / "prompt.txt", folder / "schema.json"
            prompt_file.write_text(prompt, encoding="utf-8")
            schema_file.write_text(json.dumps(schema), encoding="utf-8")
            argv = [
                str(self.executable), "-m", str(self.path), "-f", str(prompt_file),
                "--json-schema-file", str(schema_file), "--jinja", "--single-turn",
                "--no-display-prompt", "--color", "off", "--no-warmup",
                "-ngl", "0", "-c", "8192", "-n", "1024", "--temp", "0", "--seed", "42",
                "-t", str(min(4, os.cpu_count() or 1)),
            ]
            env = {k: v for k, v in os.environ.items() if not k.startswith("LLAMA_ARG_")}
            result = subprocess.run(argv, cwd=folder, stdin=subprocess.DEVNULL,
                                    capture_output=True, encoding="utf-8", errors="replace",
                                    timeout=180, env=env)
        if result.returncode:
            error = result.stderr.strip().splitlines()
            detail = f" {error[-1][:300]}" if error else ""
            raise RuntimeError(f"llama-completion exited with code {result.returncode}.{detail}")
        answer = result.stdout.strip().removesuffix("[end of text]").rstrip()
        try:
            value, end = json.JSONDecoder().raw_decode(answer)
            if isinstance(value, dict) and not answer[end:].strip():
                return json.dumps(value, allow_nan=False)
        except ValueError:
            pass
        raise RuntimeError("The local model did not return a complete JSON object.")


def model_options(parser):
    parser.add_argument("--model", type=Path, default=os.environ.get("COE_MODEL"),
                        help="Local instruction-tuned GGUF file (or set COE_MODEL)")
    parser.add_argument("--llama", default=os.environ.get("COE_LLAMA", "llama-completion"),
                        help="Path to llama-completion (or set COE_LLAMA)")


def model_from_args(parser, args):
    if not args.model:
        parser.error("pass --model /path/to/model.gguf or set COE_MODEL")
    try:
        return LocalModel(args.model, args.llama)
    except ValueError as error:
        parser.error(str(error))
