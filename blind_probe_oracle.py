"""Audit generated probes offline using the existing isolated execution worker."""

import argparse
import ast
import hashlib
import json
import textwrap
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from cross_oracle import run_candidate
from spec_cross_data import ENTRY, WORK as SOURCE, dataset, function, normalize, save_json

WORK = Path("work/blind_probes")
PREDICTIONS = (
    Path("results/spec_cross_predictions.json"),
    Path("results/spec_cross_expanded_predictions.json"),
)


def read_json(path):
    return json.loads(path.read_bytes())


def typed_key(value):
    """Preserve literal type and sequence or mapping order."""
    kind = type(value)
    if kind in (list, tuple):
        return kind.__name__, tuple(map(typed_key, value))
    if kind is dict:
        return kind.__name__, tuple((typed_key(k), typed_key(v)) for k, v in value.items())
    if kind in (set, frozenset):
        return kind.__name__, frozenset(map(typed_key, value))
    if kind is float:
        return kind.__name__, value.hex()
    return kind.__name__, value


def official_input_keys(row):
    raw = row.get("inputs")
    if raw is None:
        raw = row["base_input"] + row["plus_input"]
    keys, unsupported = set(), 0
    for case in raw:
        try:
            if isinstance(case, list):
                args, kwargs = tuple(case), {}
            else:
                call = ast.parse(f"f({case})", mode="eval").body
                args = tuple(ast.literal_eval(arg) for arg in call.args)
                kwargs = {kw.arg: ast.literal_eval(kw.value) for kw in call.keywords}
                if None in kwargs:
                    raise ValueError("Unpacking is outside the supported literal format")
            keys.add(typed_key((args, kwargs)))
        except (SyntaxError, ValueError, TypeError, AttributeError):
            unsupported += 1
    return keys, unsupported


def encode_probe(probe):
    args, kwargs = probe["args"], probe["kwargs"]
    if not isinstance(args, list) or not isinstance(kwargs, dict):
        raise ValueError("Probe arguments must be a list and keyword arguments must be an object")
    encoded = repr((tuple(args), kwargs))
    if len(encoded) > 2000:
        raise ValueError("Probe exceeds the existing supported input limit")
    try:
        ast.literal_eval(encoded)
    except (SyntaxError, ValueError) as error:
        raise ValueError("Probe must contain finite supported literal values") from error
    return encoded


def contract_program(row):
    contract = (row.get("contract") or "").strip()
    if not contract:
        return None
    source = normalize(row["prompt"] + row["canonical_solution"], row["entry_point"])
    if source is None:
        raise ValueError(f"Cannot normalize contract entry for {row['task_id']}")
    tree = ast.parse(source)
    fn = function(tree, ENTRY)
    fn.name = "_probe_input_contract"
    fn.body = ast.parse(textwrap.dedent(row["contract"])).body
    wrapper = '''
import inspect

def audited_function(*args, **kwargs):
    try:
        inspect.signature(_probe_input_contract).bind(*args, **kwargs)
    except TypeError:
        return "rejected_signature"
    try:
        _probe_input_contract(*args, **kwargs)
    except AssertionError:
        return "rejected_contract"
    return "passed_contract"
'''
    tree.body.extend(ast.parse(wrapper).body)
    return ast.unparse(tree)


def contract_status(output):
    if output == ["ok", ["str", "passed_contract"]]:
        return True
    if output in (["ok", ["str", "rejected_signature"]], ["ok", ["str", "rejected_contract"]]):
        return False
    return None


def implementation_key(row):
    return row["task"], row["generator"], row["origin"]


def load_roster(oracle_tasks, predictions):
    sources = {
        (task["task"], program["generator"], program["origin"]): program["source"]
        for task in oracle_tasks for program in task["implementations"]
    }
    roster = {}
    keys = set()
    for row in predictions:
        key = implementation_key(row)
        if row["id"] in roster or key in keys:
            raise ValueError(f"Repeated candidate identifier or implementation key: {key}")
        keys.add(key)
        roster[row["id"]] = (key, sources[key])
    return roster


def audit_task(item, case_timeout):
    task, probes, programs, release_rows = item
    inputs = [encode_probe(probe) for probe in probes]
    observed = {}

    def execute(source):
        if source not in observed:
            # Each call starts with fresh module state, as in the trace prompt.
            observed[source] = [run_candidate(source, [case], case_timeout)[0] for case in inputs]
        return observed[source]

    references = {program["origin"]: program["source"] for program in task["implementations"]
                  if program["generator"] == "reference"}
    reference_outputs = [execute(references[i]) for i in range(2)]
    contracts = [contract_program(row) for row in release_rows]
    contract_outputs = [execute(source) if source is not None else [None] * len(inputs) for source in contracts]
    official = [official_input_keys(row) for row in release_rows]
    records = []
    for i, encoded in enumerate(inputs):
        key = typed_key(ast.literal_eval(encoded))
        seen = [key in keys for keys, _ in official]
        checks = [contract_status(outputs[i]) for outputs in contract_outputs]
        records.append(dict(
            reference_outputs=[outputs[i] for outputs in reference_outputs],
            contract_valid=checks[0],
            contract_valid_by_version=checks,
            contract_observations=[outputs[i] for outputs in contract_outputs],
            seen_upstream=any(seen),
            seen_upstream_by_version=seen,
        ))
    candidates = {id_: execute(source) for id_, source in programs}
    audit = dict(
        probes=records, evolved_task=task["evolved_task"],
        published_contract_by_version=[source is not None for source in contracts],
        unmatched_literal_format_by_version=[unsupported for _, unsupported in official],
    )
    return task["task"], audit, candidates


def file_sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def audit(proposals, case_timeout):
    oracle_path = SOURCE / "oracle.json"
    original_path, revised_path = SOURCE / "original.gz", SOURCE / "subtle.gz"
    old, revised = (dataset(path.read_bytes()) for path in (original_path, revised_path))
    oracle_tasks = read_json(oracle_path)["tasks"]
    by_task = {row["task"]: row for row in oracle_tasks}
    predictions = [row for path in PREDICTIONS for row in read_json(path)]
    roster = load_roster(oracle_tasks, predictions)
    by_program = {}
    for id_, (key, source) in roster.items():
        by_program.setdefault(key[0], []).append((id_, source))
    jobs = []
    seen = set()
    for row in read_json(proposals):
        name, probes = row["task"], row["probes"]
        if name in seen or not isinstance(probes, list) or len(probes) > 3:
            raise ValueError(f"Expected a unique task and at most three probes: {name}")
        seen.add(name)
        task = by_task[name]
        jobs.append((task, probes, by_program.get(name, []), (old[name], revised[task["evolved_task"]])))
    result = dict(tasks={}, candidates={id_: [] for id_ in roster})
    with ThreadPoolExecutor(max_workers=8) as workers:
        for name, details, candidate_outputs in workers.map(lambda job: audit_task(job, case_timeout), jobs):
            result["tasks"][name] = details
            result["candidates"].update(candidate_outputs)
    result["provenance"] = dict(
        oracle_sha256=file_sha(oracle_path),
        proposals_sha256=file_sha(proposals),
        release_sha256_by_version=[file_sha(original_path), file_sha(revised_path)],
        nomination_sha256={path.name: file_sha(path) for path in PREDICTIONS},
        execution_worker_sha256=file_sha(Path(__file__).with_name("cross_oracle.py")),
        case_timeout_seconds=case_timeout,
        state_policy="fresh sandbox for each distinct source and call",
        roster_count=len(roster),
        contract_valid_field="original release contract only",
        seen_key="typed Python literal arguments in either full published roster; no positional/keyword aliasing",
    )
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--proposals", type=Path, default=WORK / "proposals.json")
    parser.add_argument("--output", type=Path, default=WORK / "oracle.json")
    parser.add_argument("--case-timeout", type=float, default=0.10)
    options = parser.parse_args()
    if not 0 < options.case_timeout <= 1:
        parser.error("--case-timeout must lie in (0, 1]")
    result = audit(options.proposals, options.case_timeout)
    options.output.parent.mkdir(parents=True, exist_ok=True)
    save_json(options.output, result)
    probes = sum(len(row["probes"]) for row in result["tasks"].values())
    predictions = sum(map(len, result["candidates"].values()))
    print(f"Audited {probes} probes across {len(result['tasks'])} tasks and {predictions} candidate calls.")


if __name__ == "__main__":
    main()
