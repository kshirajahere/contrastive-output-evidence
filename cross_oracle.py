"""Label specification/code pairs in an isolated evaluation process."""

import argparse
import ast
import contextlib
import io
import json
import math
import signal
import subprocess
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


def value_tree(value, depth=0):
    if depth > 12:
        raise ValueError("Result nesting limit exceeded")
    kind = type(value)
    if kind is float:
        return ["float", value if math.isfinite(value) else str(value)]
    if kind in (int, bool, type(None), str):
        if kind is str and len(value) > 12000:
            raise ValueError("Result text limit exceeded")
        return [kind.__name__, value]
    if kind in (list, tuple, set, frozenset):
        if len(value) > 3000:
            raise ValueError("Result length limit exceeded")
        items = [value_tree(x, depth + 1) for x in value]
        if kind in (set, frozenset):
            items.sort(key=repr)
        return [kind.__name__, items]
    if kind is dict:
        if len(value) > 3000:
            raise ValueError("Result length limit exceeded")
        pairs = [[value_tree(k, depth + 1), value_tree(v, depth + 1)] for k, v in value.items()]
        return ["dict", sorted(pairs, key=lambda kv: repr(kv[0]))]
    raise ValueError("Unsupported result type")


class Discard(io.TextIOBase):
    def write(self, text):
        return len(text)


def alarm(signum, frame):
    raise TimeoutError("Case deadline exceeded")


def isolated_worker():
    import resource

    if Path(__file__).resolve() != Path("/worker.py"):
        raise RuntimeError("The worker must run inside the isolated benchmark runner")
    resource.setrlimit(resource.RLIMIT_AS, (470_000_000, 470_000_000))
    resource.setrlimit(resource.RLIMIT_CPU, (5, 6))
    resource.setrlimit(resource.RLIMIT_FSIZE, (1_000_000, 1_000_000))
    payload = json.load(sys.stdin)
    signal.signal(signal.SIGALRM, alarm)
    out = []
    with contextlib.redirect_stdout(Discard()), contextlib.redirect_stderr(Discard()):
        try:
            signal.setitimer(signal.ITIMER_REAL, 0.50)
            namespace = {"__name__": "__candidate__"}
            exec(compile(payload["code"], "<benchmark candidate>", "exec"), namespace)
            fn = namespace["audited_function"]
        except BaseException as err:
            out = [["error", type(err).__name__] for _ in payload["inputs"]]
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
        if not out:
            for example in payload["inputs"]:
                args, kwargs = ast.literal_eval(example)
                try:
                    signal.setitimer(signal.ITIMER_REAL, payload["case_timeout"])
                    out.append(["ok", value_tree(fn(*args, **kwargs))])
                except BaseException as err:
                    out.append(["error", type(err).__name__])
                finally:
                    signal.setitimer(signal.ITIMER_REAL, 0)
    print(json.dumps(out, allow_nan=False))


def compare(a, b, atol=1e-6):
    if a[0] != b[0] or a[0] != "ok":
        return False
    return compare_tree(a[1], b[1], atol)


def compare_tree(a, b, atol):
    kind, value = a
    other_kind, other = b
    if kind != other_kind:
        return False
    if kind == "float" and isinstance(value, float) and isinstance(other, float):
        return abs(value - other) <= atol + 1e-5 * abs(other)
    if kind in ("list", "tuple"):
        return len(value) == len(other) and all(compare_tree(x, y, atol) for x, y in zip(value, other))
    if kind == "dict":
        return len(value) == len(other) and all(
            x[0] == y[0] and compare_tree(x[1], y[1], atol) for x, y in zip(value, other)
        )
    return value == other


def run_candidate(source, inputs, case_timeout=0.10):
    if source is None:
        return [["error", "UnavailableParsedSource"]] * len(inputs)
    sandbox = [
        "bwrap", "--unshare-all", "--die-with-parent", "--new-session", "--clearenv",
        "--ro-bind", "/usr", "/usr", "--symlink", "usr/lib", "/lib",
        "--symlink", "usr/lib64", "/lib64", "--proc", "/proc", "--dev", "/dev",
        "--tmpfs", "/tmp", "--ro-bind", str(Path(__file__).resolve()), "/worker.py",
        "--", "/usr/bin/python3", "-I", "/worker.py", "--worker",
    ]
    try:
        p = subprocess.run(sandbox, input=json.dumps(dict(code=source, inputs=inputs, case_timeout=case_timeout)),
                           text=True, capture_output=True, timeout=8)
    except subprocess.TimeoutExpired:
        return [["error", "ProcessTimeout"]] * len(inputs)
    if p.returncode != 0:
        if p.stderr.startswith("bwrap:"):
            raise RuntimeError(p.stderr.strip())
        return [["error", "ProcessFailure"]] * len(inputs)
    result = json.loads(p.stdout)
    if len(result) != len(inputs):
        raise ValueError("Execution returned an incomplete observation vector")
    return result


def evaluate(row, case_timeout=0.10):
    tol = row["original_atol"] or 0.0
    suites = row["suites"]
    inputs = list(dict.fromkeys(suites[0] + suites[1]))
    indices = {item: i for i, item in enumerate(inputs)}
    ref = [run_candidate(r["source"], inputs, case_timeout) for r in row["implementations"][:2]]
    for i in (0, 1):
        if any(ref[i][indices[x]][0] != "ok" for x in suites[i]):
            return None, f"reference {i} could not run the selected suite"
    shared = suites[0][:row["shared_count"]]
    witnesses = []
    for item in shared:
        i = indices[item]
        a, b = ref[0][i], ref[1][i]
        if a[0] == b[0] == "ok" and not compare(a, b, max(tol, 1e-6)):
            witnesses.append(dict(input=item, expected_original=a[1], expected_changed=b[1]))
    if not witnesses:
        return None, "no different reference outputs on a tested common input"
    result = []
    for j, impl in enumerate(row["implementations"]):
        values = ref[j] if j < 2 else run_candidate(impl["source"], inputs, case_timeout)
        passed = []
        differences = []
        for spec, suite in enumerate(suites):
            failed = [item for item in suite if not compare(
                values[indices[item]], ref[spec][indices[item]], tol if spec == 0 else 1e-6
            )]
            passed.append(not failed)
            differences.append(len(failed))
        result.append(dict(origin=impl["origin"], generator=impl["generator"], source=impl["source"],
                           passed=passed, failed_cases=differences,
                           execution_errors=dict(Counter(value[1] for value in values if value[0] == "error"))))
    return dict(task=row["task"], evolved_task=row["evolved_task"], specs=row["specs"],
                witnesses=witnesses[:3], witnesses_total=len(witnesses),
                suite_sizes=list(map(len, suites)), shared_count=len(shared), implementations=result), None


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("--case-timeout", type=float, default=0.10)
    args = cli.parse_args()
    if not 0 < args.case_timeout <= 1:
        cli.error("--case-timeout must lie in (0, 1]")
    directory = Path("work/spec_cross")
    rows = json.loads((directory / "prepared.json").read_text(encoding="utf-8"))
    output, excluded = [], {}
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = pool.map(lambda row: evaluate(row, args.case_timeout), rows)
        for i, (item, (label, failure)) in enumerate(zip(rows, results, strict=True), 1):
            if label is not None:
                output.append(label)
            else:
                excluded[item["task"]] = failure
            if i % 20 == 0:
                print(f"{i}/{len(rows)} task groups evaluated", flush=True)
    result = dict(tasks=output, oracle_excluded=excluded)
    (directory / "oracle.json").write_text(json.dumps(result, allow_nan=False) + "\n", encoding="utf-8")
    print(f"{len(output)} task groups with certified differing outputs; {len(excluded)} excluded")


if __name__ == "__main__":
    isolated_worker() if "--worker" in sys.argv[1:] else main()
