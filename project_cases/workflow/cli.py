"""CLI: read one JSON object from stdin, write the plan as JSON."""
from __future__ import annotations

import json
import sys
from typing import Any

from .api import audited_function


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv:
        sys.stderr.write("usage: python -m workflow.cli < work.json\n")
        return 2
    try:
        raw = sys.stdin.read()
        if not raw.strip():
            sys.stderr.write("error: expected a JSON object on stdin\n")
            return 2
        payload: Any = json.loads(raw)
    except json.JSONDecodeError as exc:
        sys.stderr.write(f"error: invalid JSON: {exc}\n")
        return 2
    try:
        result = audited_function(payload)
    except ValueError as exc:
        sys.stderr.write(f"error: {exc}\n")
        return 1
    json.dump(result, sys.stdout, separators=(",", ":"))
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
