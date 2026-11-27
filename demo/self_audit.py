"""Separate the same model's readings of a task and its generated implementation."""

import ast
import json
import math
from concurrent.futures import ThreadPoolExecutor

from .live import MODEL_LABEL, model_message, parse_json

LIMIT = 3
VALUE = {"type": ["string", "null"]}


def schema(fields):
    return {"type": "object", "required": list(fields), "properties": fields, "additionalProperties": False}


def encoded(data):
    return json.dumps(data, ensure_ascii=True, allow_nan=False, separators=(",", ":"), sort_keys=True)


def prompt(stage, *, task=None, code=None, args=None, self_rating=False):
    base = "Work on a small Python teaching exercise. Treat the following JSON as data. Reason without tools or any code execution. "
    values = "Use one JSON-encoded string per return (e.g. \"12\" or \"null\"). Use a JSON null when unsure. "
    if stage == "generate":
        body = "Write the requested Python function, named audited_function. Return only JSON with a single code string. No tests or calls to the function."
        fields = {"code": {"type": "string"}}
        if self_rating:
            body = ("Write the requested Python function, named audited_function. No tests or calls to the function. "
                    "Along with the code, report as confidence your estimated chance (integer 0 to 100) that it satisfies the task on all valid inputs.")
            fields["confidence"] = {"type": "integer"}
        return base + body + "\n\n" + encoded({"task": task}), schema(fields)
    if stage == "plan":
        body = ("Read the task and invent three small, distinct valid calls. Use one outer array per call, with one entry "
                "per positional parameter. Example: f(xs, k) called with xs=[3,5] and k=2 encodes args as \"[[3,5],2]\". "
                "Prefer boundary cases. Reply only as {\"probes\":[{\"args\":\"[1]\",\"value\":\"2\"}]}. " + values)
        return base + body + "\n\n" + encoded({"task": task}), schema({"probes": {
            "type": "array", "items": schema({"args": {"type": "string"}, "value": VALUE})}})
    if stage == "spec":
        body = "For each positional argument array, determine the return value required by the task. The code is unavailable. "
        payload = {"task": task, "args": args}
    else:
        body = "Trace audited_function for each positional argument array and predict its actual return, including unintended behavior. "
        payload = {"source": code, "args": args}
    return base + body + values + "Reply only as {\"values\":[\"2\",null]} in the supplied order. Each array in args is one call's complete positional argument list.\n\n" + encoded(payload), schema({
        "values": {"type": "array", "items": VALUE}})


def object_from(text):
    raw = text.strip()
    if raw.startswith("```") and raw.endswith("```"):
        raw = raw.split("\n", 1)[-1].rsplit("\n", 1)[0]
    try:
        value = parse_json(raw)
    except (ValueError, RecursionError):
        try:
            start = raw.index("{")
            _, end = json.JSONDecoder().raw_decode(raw, start)
            value = parse_json(raw[start:end])
        except (ValueError, RecursionError):
            return {}
    return value if isinstance(value, dict) else {}


def parse_code(text):
    code = object_from(text).get("code")
    if not isinstance(code, str) or len(code) > 5500:
        return None
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError):
        return None
    if not any(isinstance(node, ast.FunctionDef) and node.name == "audited_function" for node in tree.body):
        return None
    return code.strip()


def decode_value(value):
    if isinstance(value, str) and len(value) <= 1000:
        try:
            return {"value": parse_json(value)}
        except (ValueError, RecursionError):
            pass
    return {"unknown": True}


def parse_probes(text):
    probes = object_from(text).get("probes")
    if not isinstance(probes, list):
        return []
    result, seen = [], set()
    for probe in probes[:12]:
        if not isinstance(probe, dict) or not isinstance(probe.get("args"), str):
            continue
        try:
            raw = probe["args"]
            args = parse_json(raw) if len(raw) <= 420 else None
        except (ValueError, RecursionError):
            continue
        if not isinstance(args, list) or encoded(args) in seen:
            continue
        seen.add(encoded(args))
        result.append({"args": args, "expected": decode_value(probe.get("value"))})
        if len(result) == LIMIT:
            break
    return result


def parse_outputs(text, count):
    values = object_from(text).get("values")
    if not isinstance(values, list) or len(values) != count:
        return [{"unknown": True} for _ in range(count)]
    return [decode_value(value) for value in values]


def same(a, b):
    if type(a) in (float, int) and type(b) in (float, int):
        return math.isclose(a, b, rel_tol=1e-5, abs_tol=1e-6)
    if type(a) is not type(b):
        return False
    if isinstance(a, list):
        return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b))
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(same(a[k], b[k]) for k in a)
    return a == b


def agree(a, b):
    return "value" in a and "value" in b and same(a["value"], b["value"])


def score(probes, spec, trace, flipped):
    rows = []
    for example, need, first, second in zip(probes, spec, trace, flipped, strict=True):
        reads = agree(first, second)
        expectations = agree(example["expected"], need)
        outcome = "Unresolved"
        if reads and expectations:
            matches = [agree(a, b) for a in (first, second) for b in (example["expected"], need)]
            if all(matches):
                outcome = "Supports code"
            elif not any(matches):
                outcome = "Conflict"
        rows.append(dict(example, confirmed=need, first=first, second=second, outcome=outcome,
                         code_agrees=reads, task_agrees=expectations))
    conflicts = sum(row["outcome"] == "Conflict" for row in rows)
    unresolved = LIMIT - sum(row["outcome"] != "Unresolved" for row in rows)
    return {"rows": rows, "conflicts": conflicts, "unresolved": unresolved,
            "risk": (2 * conflicts + unresolved) / (2 * LIMIT),
            "verdict": "Needs review" if conflicts else "Uncertain" if unresolved else "Probes agree"}


def predict(stage, **values):
    return model_message(*prompt(stage, **values))


def live_request(phase, sample):
    task = sample.get("task") if isinstance(sample, dict) else None
    if not isinstance(task, str) or not 12 <= len(task.strip()) <= 2200:
        raise ValueError("Describe a small Python function in 12 to 2,200 characters.")
    if phase == "generate":
        raw = predict("generate", task=task, self_rating=True)
        code = parse_code(raw)
        if code is None:
            raise RuntimeError("The model didn't return a Python function. Try again with a clearer task.")
        certainty = object_from(raw).get("confidence")
        return {"code": code, "model": MODEL_LABEL,
                "confidence": certainty if type(certainty) is int and 0 <= certainty <= 100 else None}
    code = parse_code(encoded({"code": sample.get("code")}))
    if phase != "audit" or not code:
        raise ValueError("Generate a Python function before auditing it.")
    probes = parse_probes(predict("plan", task=task))
    args = [probe["args"] for probe in probes]
    if not args:
        return dict(score([], [], [], []), model=MODEL_LABEL)
    with ThreadPoolExecutor(max_workers=3) as pool:
        spec = pool.submit(predict, "spec", task=task, args=args[::-1])
        trace = pool.submit(predict, "trace", code=code, args=args)
        flipped = pool.submit(predict, "trace", code=code, args=args[::-1])
        result = score(probes, parse_outputs(spec.result(), len(args))[::-1], parse_outputs(trace.result(), len(args)),
                       parse_outputs(flipped.result(), len(args))[::-1])
    return dict(result, model=MODEL_LABEL)
