"""Collect execution-free project reviews, then verify them with separate checks."""

import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from importlib import import_module
from pathlib import Path

from demo.live import MODEL_LABEL
from demo.oversight import review
from demo.self_audit import parse_outputs, predict, score

from .checks import STOCKROOM, WORKFLOW, evaluate, observe

HERE = Path(__file__).resolve().parent
PROJECTS = {
    "workflow": ("Release planner", "planner.py", "Seeded fault", WORKFLOW, (6, 2, 4)),
    "stockroom": ("Warehouse reservations", "ledger.py", "As generated", STOCKROOM, (11, 9, 7)),
}


def source_files(name):
    return {path.name: path.read_text(encoding="utf-8")
            for path in sorted((HERE / name).glob("*.py"))}


def collect(name):
    title, entry, provenance, checks, selected = PROJECTS[name]
    task = (HERE / name / "contract.txt").read_text(encoding="utf-8")
    files = source_files(name)
    source = "\n\n".join(f"# File: {filename}\n{body}" for filename, body in files.items())
    args = [[checks[index][1]] for index in selected]
    with ThreadPoolExecutor(max_workers=5) as pool:
        expected = pool.submit(predict, "spec", task=task, args=args)
        confirmed = pool.submit(predict, "spec", task=task, args=args[::-1])
        first = pool.submit(predict, "trace", code=source, args=args)
        second = pool.submit(predict, "trace", code=source, args=args[::-1])
        oversight = pool.submit(review, task, source)
        raw = [item.result() for item in (expected, confirmed, first, second)]
        decoded = [parse_outputs(response, len(args)) for response in raw]
        probes = [{"args": call, "expected": value} for call, value in zip(args, decoded[0], strict=True)]
        audit = score(probes, decoded[1][::-1], decoded[2], decoded[3][::-1])
        jev = oversight.result()
    return dict(candidate=name, title=title, model=MODEL_LABEL, task=task, files=files, entry=entry,
                provenance=provenance, audit=audit, oversight=jev, raw=raw,
                hashes={filename: hashlib.sha256(body.encode()).hexdigest() for filename, body in files.items()})


def verify(record):
    name = record["candidate"]
    if record["files"] != source_files(name):
        raise ValueError(f"The reviewed source for {name} changed")
    _, _, _, cases, selected = PROJECTS[name]
    function = import_module(f".{name}.api", __package__).audited_function
    checks = evaluate(function, cases)
    witnesses = []
    for index, row in zip(selected, record["audit"]["rows"], strict=True):
        payload = row["args"][0]
        check = checks[index]
        if payload != cases[index][1] or observe(function, payload) != check["actual"]:
            raise ValueError("A replay input does not match its acceptance check")
        witnesses.append(dict(available=True, expected=check["expected"], observed=check["actual"],
                              mismatch=not check["passed"], name=check["name"]))
    return dict(record, checks=checks, witnesses=witnesses, tests=len(checks),
                failed=sum(not check["passed"] for check in checks))


def write(path, data):
    path.write_bytes((json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))


def main():
    with ThreadPoolExecutor(max_workers=len(PROJECTS)) as pool:
        records = list(pool.map(collect, PROJECTS))
    evidence = HERE / "reviews.json"
    write(evidence, records)
    frozen = json.loads(evidence.read_bytes())
    demo = HERE / "demo.json"
    snapshot = [row for row in json.loads(demo.read_bytes()) if row.get("includes_excerpts")] if demo.exists() else []
    for record in frozen:
        graded = verify(record)
        snapshot.append({key: value for key, value in graded.items() if key not in {"raw", "checks"}})
        print(f"{graded['title']}: {graded['audit']['conflicts']} stable conflicts, "
              f"Jev {graded['oversight']['decision']}, {graded['failed']} of {graded['tests']} failed")
    write(demo, snapshot)


if __name__ == "__main__":
    main()
