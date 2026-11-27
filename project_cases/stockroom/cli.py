"""CLI: read one JSON object from stdin and emit the API result as JSON."""
from __future__ import annotations

import json
import sys
from typing import Any

from .api import audited_function


def main(argv: list[str] | None = None) -> int:
    del argv  # stdin-only interface
    try:
        raw = sys.stdin.read()
        payload: Any = json.loads(raw) if raw.strip() else None
        result = audited_function(payload)
    except json.JSONDecodeError as exc:
        print(f"invalid JSON: {exc}", file=sys.stderr)
        return 1
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except Exception as exc:  # pragma: no cover - unexpected failures
        print(f"error: {exc}", file=sys.stderr)
        return 1
    json.dump(result, sys.stdout, separators=(",", ":"))
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
