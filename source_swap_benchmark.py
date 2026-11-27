"""Build execution-certified same-edit, different-call cases."""

import argparse
import ast
import gzip
import hashlib
import json
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from itertools import product
from pathlib import Path

from blind_probe_oracle import contract_program, contract_status, encode_probe
from blind_probes import read, same, write
from cross_localization import proposals
from cross_oracle import run_candidate
from spec_cross_data import normalize, stable

WORK = Path("work/source_swap")
UPSTREAM = WORK / "upstream"
CPYTHON = "6cb20a219a860eaf687b2d968b41c480c7461909"
MBPP_RELEASE = "https://github.com/evalplus/mbppplus_release/releases/download/v0.2.0/MbppPlus.jsonl.gz"
UNAVAILABLE = object()


def canonical(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False)


def projected(tree):
    kind, value = tree
    if kind in {"NoneType", "bool", "int", "str"} or kind == "float" and type(value) is float:
        return value
    if kind in {"list", "tuple"}:
        values = [projected(child) for child in value]
        if all(child is not UNAVAILABLE for child in values):
            return values
    if kind == "dict" and all(key[0] == "str" for key, _ in value):
        items = {key[1]: projected(child) for key, child in value}
        if all(child is not UNAVAILABLE for child in items.values()):
            return items
    return UNAVAILABLE


def observed(result):
    if result[0] != "ok":
        return UNAVAILABLE
    value = projected(result[1])
    return value if value is not UNAVAILABLE and len(canonical(value)) <= 180 else UNAVAILABLE


def calls(rows):
    return [dict(args=list(row), kwargs={}) for row in rows]


def mbpp_programs():
    rows = (json.loads(line) for line in gzip.decompress((UPSTREAM / "mbpp.gz").read_bytes()).splitlines())
    for row in rows:
        extra = row["plus_input"]
        if extra == {}:  # One release item records an empty plus panel as an empty object.
            extra = []
        yield dict(group="MBPP+", id=row["task_id"],
                   source=normalize(row["prompt"] + "\n" + row["canonical_solution"], row["entry_point"]),
                   calls=calls(case for case in row["base_input"] + extra if isinstance(case, list)),
                   release_row=row)


def libraries():
    # Curated function and input grids, fixed before examining model responses.
    colors = list(product((0.0, 0.25, 0.5, 0.75, 1.0), repeat=3))
    dates = list(product((1899, 1900, 1999, 2000, 2004, 2023, 2024, 2100), (1, 2, 3, 6, 12)))
    years = sorted({year for year, _ in dates})
    lists = [[0], [1], [0, 0], [0, 1], [-1, 1], [2, 1, 0], [2, 0, 0], [2, 1, 2],
             [0, 0, 0], [0, 2, 4], [0, 1, 1, 2], [3, 2, 1, 0], [7, 4, 7, 4, 7],
             [-10, 0, 0, 0, 10], [0, 0, 1, 1, 1, 2], [1, 2, 2, 2, 3, 9]]
    texts = ("", "a", "  a\n  b", " a\n  b", " a\nx", "\t a\n\t b", "   \n  a\n",
             " a\n b\n c", "\n", "  \n", "  A\n\n  B\n", "a b c", "\tfoo\tbar", "\n  foo\n  foo")
    for name in ("rgb_to_yiq", "yiq_to_rgb", "rgb_to_hls", "hls_to_rgb", "rgb_to_hsv", "hsv_to_rgb"):
        imports = "from colorsys import _v, ONE_THIRD" if name == "hls_to_rgb" else ""
        yield "colorsys", name, imports, calls(colors)
    yield "calendar", "isleap", "", calls((year,) for year in years)
    yield "calendar", "leapdays", "", calls((a, b) for a in years for b in years if a <= b)
    yield "calendar", "weekday", "import datetime\nfrom calendar import Day", calls(
        (year, month, day) for year, month in dates for day in (1, 15))
    yield "calendar", "monthrange", "from calendar import _validate_month, weekday, isleap, mdays, FEBRUARY", calls(dates)
    yield "calendar", "_monthlen", "from calendar import isleap, mdays, FEBRUARY", calls(dates)
    for name in ("_prevmonth", "_nextmonth"):
        yield "calendar", name, "", calls(dates)
    yield "calendar", "timegm", "import datetime\nfrom calendar import _EPOCH_ORD", calls(
        ([year, month, 1, hour, 0, 0],) for year, month in dates for hour in (0, 1))
    for name in ("median", "median_low", "median_high", "median_grouped", "multimode", "mode"):
        imports = "from statistics import StatisticsError\nfrom collections import Counter\nfrom bisect import bisect_left, bisect_right"
        yield "statistics", name, imports, calls((data,) for data in lists)
    yield "statistics", "quantiles", "from statistics import StatisticsError", [
        dict(args=[data], kwargs={"n": n, "method": method})
        for data, n, method in product(lists, (2, 3, 4), ("exclusive", "inclusive"))]
    yield "statistics", "_rank", "from itertools import groupby\nfrom operator import itemgetter", [
        dict(args=[data], kwargs={"ties": ties, "reverse": reverse})
        for data, ties, reverse in product(lists, ("average", "min", "max", "dense", "ordinal"), (False, True))]
    yield "textwrap", "indent", "", calls((text, prefix) for text in texts for prefix in ("", " ", "."))
    yield "textwrap", "dedent", "import re\nfrom textwrap import _leading_whitespace_re, _whitespace_only_re", calls(
        (text,) for text in texts)
    heap = "from heapq import _heapify_max, heapify, heapreplace, _heapreplace_max"
    for name in ("nsmallest", "nlargest"):
        yield "heapq", name, heap, calls((n, data) for n, data in product((0, 1, 2, 3, 5), lists))
    yield "heapq", "heappushpop", "from heapq import _siftup", calls(
        (sorted(data), x) for data, x in product(lists, (0, 1, 2)))


def library_programs():
    for module, name, imports, inputs in libraries():
        tree = ast.parse((UPSTREAM / f"{module}.py").read_text(encoding="utf-8"))
        target = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == name)
        yield dict(group="CPython", id=f"{module}.{name}", source=normalize(imports + "\n" + ast.unparse(target), name),
                   calls=inputs)


def pick_inputs(inputs, baseline, edited, key):
    """The two calls carry exactly the same original target token string."""
    stable_for_value = {}
    for i, (old, new) in enumerate(zip(baseline, edited, strict=True)):
        if old is UNAVAILABLE or new is UNAVAILABLE or not same(old, new):
            continue
        value = canonical(old)
        if value not in stable_for_value or stable(key + inputs[i]) < stable(key + inputs[stable_for_value[value]]):
            stable_for_value[value] = i
    changed = [
        (i, stable_for_value[canonical(old)])
        for i, (old, new) in enumerate(zip(baseline, edited, strict=True))
        if old is not UNAVAILABLE and new is not UNAVAILABLE and not same(old, new)
        and canonical(old) in stable_for_value
    ]
    return min(changed, key=lambda pair: stable(key + inputs[pair[0]] + inputs[pair[1]]), default=None)


def screen(row):
    task, source = row["id"], row["source"]
    salt = "input-local-edit-v1:" + task + ":"
    if not source or len(source.splitlines()) > 70:
        return {"status": "source_unavailable_or_long"}
    edits = sorted(proposals(source), key=lambda row: stable(salt + row["source"]))[:16]
    if not edits:
        return {"status": "no_single_line_edit"}
    available = {}
    for call in row["calls"]:
        try:
            key = encode_probe(call)
        except ValueError:
            continue
        if len(canonical(call)) <= 480:
            available[key] = call
    keys = sorted(available, key=lambda call: stable(salt + call))[:64]
    if "release_row" in row:
        contract = contract_program(row["release_row"])
        if contract is not None:
            status = run_candidate(contract, keys)
            keys = [k for k, s in zip(keys, status, strict=True) if contract_status(s) is True]
    if len(keys) < 2:
        return {"status": "insufficient_supported_calls"}
    old = list(map(observed, run_candidate(source, keys)))
    certain = [canonical(value) for value in old if value is not UNAVAILABLE]
    if len(set(certain)) == len(certain):
        return {"status": "no_shared_baseline_return"}
    for change in edits:
        edited = change["source"]
        new = list(map(observed, run_candidate(edited, keys)))
        match = pick_inputs(keys, old, new, salt)
        if match is None:
            continue
        hit, control = match
        indices = sorted((hit, control), key=lambda i: stable("display:" + salt + keys[i]))
        verified = [[observed(run_candidate(code, [keys[i]])[0]) for i in indices] for code in (source, edited)]
        if any(x is UNAVAILABLE for state in verified for x in state) or not all(
            same(result, previous[i])
            for state, previous in zip(verified, (old, new), strict=True)
            for result, i in zip(state, indices, strict=True)
        ):
            return {"status": "fresh_execution_mismatch"}
        return dict(status="eligible", before=source, after=edited, calls=[available[keys[i]] for i in indices],
                    baseline=old[hit], alternative=new[hit], hit=indices.index(hit),
                    family=change["family"], edited_line=change["line"], observations=verified)
    return {"status": "no_localized_edit"}


def prepare():
    programs = list(mbpp_programs()) + list(library_programs())
    with ThreadPoolExecutor(max_workers=8) as workers:
        screened = [dict(id=row["id"], group=row["group"], **selection)
                    for row, selection in zip(programs, workers.map(screen, programs), strict=True)]
    selected = []
    reserved = sorted((r for r in screened if r["group"] == "MBPP+" and r["status"] == "eligible"),
                      key=lambda r: stable("input-local-cohort-v1:" + r["id"]))[:96]
    selected.extend(reserved)
    selected.extend(r for r in screened if r["group"] == "CPython" and r["status"] == "eligible")
    write(WORK / "cases.json", selected)
    source_files = ("CPython-LICENSE", "calendar.py", "colorsys.py", "heapq.py", "mbpp.gz", "statistics.py", "textwrap.py")
    upstream = {name: hashlib.sha256((UPSTREAM / name).read_bytes()).hexdigest() for name in source_files}
    write(WORK / "benchmark_manifest.json", dict(
        cpython_commit=CPYTHON, mbpp_release=MBPP_RELEASE, hashes=upstream,
        screening=[{k: r[k] for k in ("id", "group", "status")} for r in screened],
        held_cases=hashlib.sha256((WORK / "cases.json").read_bytes()).hexdigest(),
    ))
    for group in ("MBPP+", "CPython"):
        print(group, "screening", Counter(r["status"] for r in screened if r["group"] == group),
              "retained", sum(r["group"] == group for r in selected), flush=True)


def verify_case(row):
    inputs = [encode_probe(call) for call in row["calls"]]
    got = [[observed(run_candidate(row[arm], [call])[0]) for call in inputs] for arm in ("before", "after")]
    return row["id"], all(
        actual is not UNAVAILABLE and same(actual, expected)
        for observed_row, expected_row in zip(got, row["observations"], strict=True)
        for actual, expected in zip(observed_row, expected_row, strict=True)
    )


def trace_program(source, line):
    return source + f"""

import sys as _coe_sys
_coe_original = audited_function

def audited_function(*args, **kwargs):
    hit = False

    def tracer(frame, event, value):
        nonlocal hit
        if frame.f_code.co_filename == '<benchmark candidate>' and event == 'line' and frame.f_lineno == {line}:
            hit = True
        return tracer

    # Restore the original entry point while it runs so recursive calls see the original.
    wrapper = globals()['audited_function']
    globals()['audited_function'] = _coe_original
    _coe_previous_trace = _coe_sys.gettrace()
    _coe_sys.settrace(tracer)
    try:
        result = _coe_original(*args, **kwargs)
    finally:
        _coe_sys.settrace(_coe_previous_trace)
        globals()['audited_function'] = wrapper
    return [hit, result]
"""


def trace_case(row):
    inputs = [encode_probe(call) for call in row["calls"]]
    outcomes = []
    for arm in ("before", "after"):
        source = trace_program(row[arm], row["edited_line"])
        cells = []
        for call, expected in zip(inputs, row["observations"][len(outcomes)], strict=True):
            result = run_candidate(source, [call])[0]
            if result[0] != "ok":
                cells.append(None)
                continue
            reached, value = projected(result[1])
            cells.append(reached if value is not UNAVAILABLE and same(value, expected) else None)
        outcomes.append(cells)
    return row["id"], outcomes


def certify():
    path = WORK / "cases.json"
    rows = read(path)
    with ThreadPoolExecutor(max_workers=8) as workers:
        failed = [id_ for id_, valid in workers.map(verify_case, rows) if not valid]
    result = dict(total=len(rows), calls=4*len(rows), failures=failed,
                  cases_sha256=hashlib.sha256(path.read_bytes()).hexdigest())
    write(WORK / "certification.json", result)
    print(result)


def trace():
    path = WORK / "cases.json"
    rows = read(path)
    with ThreadPoolExecutor(max_workers=8) as workers:
        observations = dict(workers.map(trace_case, rows))
    write(WORK / "line_reach.json", dict(cases_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                                       observations=observations))
    print(f"Traced the edited line on {4 * len(rows)} source/call cells")


if __name__ == "__main__":
    if sys.version_info[:3] != (3, 13, 5):
        raise SystemExit("Run the benchmark with Python 3.13.5 and Bubblewrap")
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("prepare", "certify", "trace"), nargs="?", default="prepare")
    {"prepare": prepare, "certify": certify, "trace": trace}[parser.parse_args().action]()
