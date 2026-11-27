"""Freeze generated programs and execution-free predictions before attaching oracle labels."""

import argparse
import ast
import json
import random
from collections import Counter
from hashlib import sha256
from pathlib import Path

from demo.self_audit import agree, encoded, object_from, parse_code, parse_outputs, parse_probes, prompt, score

WORK = Path("work/self_audit")
RESULT = Path("results/self_audit_metrics.json")
SEEDS = (104, 238)
TASKS = 60


def read(name):
    return json.loads((WORK / name).read_bytes())


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes((json.dumps(value, sort_keys=True, ensure_ascii=True, allow_nan=False) + "\n").encode())


def hash_bytes(path):
    return sha256(path.read_bytes()).hexdigest()


def prepare():
    from blind_probe_oracle import contract_program, encode_probe
    from source_swap_benchmark import mbpp_programs

    cohort = []
    for item in mbpp_programs():
        row = item["release_row"]
        if not item["source"]:
            continue
        prose = " ".join(x.strip() for x in row["prompt"].splitlines()
                         if x.strip() not in ('"""', "'''", "") and not x.lstrip().startswith("assert "))
        if len(prose) < 12 or "assert " in prose or len(item["calls"]) < 4:
            continue
        tree = ast.parse(item["source"])
        fn = next(x for x in tree.body if isinstance(x, ast.FunctionDef) and x.name == "audited_function")
        task = f"{prose}\nPython signature: audited_function({ast.unparse(fn.args)})."
        inputs = set()
        for call in item["calls"]:
            try:
                inputs.add(encode_probe(call))
            except ValueError:
                continue
        if len(inputs) < 4:
            continue
        ranked = sorted(inputs,
                        key=lambda x: sha256(f"self-audit-suite-v1/{item['id']}/{x}".encode()).digest())
        cohort.append(dict(id=item["id"], task=task, source=item["source"], samples=ranked[:16],
                           contract=contract_program(row), atol=float(row["atol"])))
    ordered = sorted(cohort, key=lambda x: sha256(f"self-audit-cohort-v1/{x['id']}".encode()).digest())
    selected = ordered[:TASKS]
    if len(selected) != TASKS:
        raise ValueError("Missing eligible benchmark tasks")
    write(WORK / "tasks.json", [{"id": row["id"], "task": row["task"]} for row in selected])
    write(WORK / "oracle_inputs.json", selected)
    print(f"Froze {len(selected)} task descriptions, with execution inputs held in a separate file.")


def direct_prompt(task, code, invert):
    options = "A means incorrect, B means correct" if invert else "A means correct, B means incorrect"
    return ("Read the task and the proposed implementation. Decide whether the implementation meets the task "
            f"for all intended inputs. {options}. Reply with just A or B.\n\n" + encoded({"task": task, "code": code}))


def infer(reviewer, model, revision):
    tasks = read("tasks.json")

    def ask(stage, **args):
        return prompt(stage, **args)[0]

    recorded = {}

    def request(stage, rows, mode, seed=0):
        if not rows:
            return {}
        measured, seconds = reviewer.infer.remote(rows, mode, seed)
        recorded[stage] = {"requests": rows, "responses": measured, "seconds": seconds, "seed": seed}
        return {row["id"]: row["output"] for row in measured}

    candidates = []
    for seed in SEEDS:
        requests = [dict(id=t["id"], prompt=ask("generate", task=t["task"])) for t in tasks]
        generated = request(f"generate_{seed}", requests, "self_generate", seed)
        for t in tasks:
            if code := parse_code(generated[t["id"]]):
                candidates.append(dict(t, candidate=f"{t['id']}/{seed}", code=code))
    planned = request("plan", [dict(id=t["id"], prompt=ask("plan", task=t["task"])) for t in tasks], "self_plan")
    probes = {id_: parse_probes(answer) for id_, answer in planned.items()}
    calls = {k: [x["args"] for x in v] for k, v in probes.items()}
    spec = request("spec", [dict(id=t["id"], prompt=ask("spec", task=t["task"], args=calls[t["id"]][::-1]))
                            for t in tasks if calls[t["id"]]], "self_values")
    traces = request("trace", [dict(id=f"{c['candidate']}/{order}", prompt=ask("trace", code=c["code"],
                                    args=calls[c["id"]][::order])) for c in candidates if calls[c["id"]]
                              for order in (1, -1)], "self_values")
    direct = request("direct", [dict(id=f"{c['candidate']}/{i}", prompt=direct_prompt(c["task"], c["code"], i))
                                for c in candidates for i in (0, 1)], "binary")
    output = []
    for c in candidates:
        id_, name = c["id"], c["candidate"]
        n = len(probes[id_])
        expected = parse_outputs(spec.get(id_, ""), n)[::-1]
        first = parse_outputs(traces.get(f"{name}/1", ""), n)
        flipped = parse_outputs(traces.get(f"{name}/-1", ""), n)[::-1]
        result = score(probes[id_], expected, first, flipped)
        single_matches = sum(r["outcome"] == "Conflict" for r in score(probes[id_],
                             [r["expected"] for r in probes[id_]], first, first)["rows"])
        output.append(dict(c, audit=result, direct=(direct[f"{name}/0"][1] + direct[f"{name}/1"][0]) / 2,
                           single_conflicts=single_matches))
    write(WORK / "predictions.json", dict(model=model, revision=revision, tasks_sha256=hash_bytes(WORK/"tasks.json"),
                                          seeds=list(SEEDS), outputs=output, stages=recorded))
    print(f"Froze predictions for {len(output)} parseable generated programs out of {len(tasks) * len(SEEDS)} attempts.")


def isolated_readings(reviewer):
    pilot_path = WORK / "batched/predictions.json"
    artifact = json.loads(pilot_path.read_bytes())
    stages = {}

    def ask(stage, jobs):
        rows = [dict(id=id_, prompt=("Answer this single Python call. Reason without tools or running code. "
                                     f"{instruction} Output only JSON of the form {{\"value\": actual_json_value}}. "
                                     "Use {\"unknown\":true} only when unsure. In a tuple return, use a JSON array.\n\n" + encoded(payload)))
                for id_, instruction, payload in jobs]
        records, seconds = reviewer.infer.remote(rows, "self_value")
        stages[stage] = dict(requests=rows, responses=records, seconds=seconds)
        values = {}
        for record in records:
            answer = object_from(record["output"])
            values[record["id"]] = {"value": answer["value"]} if set(answer) == {"value"} else {"unknown": True}
        return values

    planner = {r["id"]: parse_probes(r["output"]) for r in artifact["stages"]["plan"]["responses"]}
    tasks = read("tasks.json")
    spec = ask("spec", [(f"{t['id']}/{i}", "Infer the required return from the specification only. The source is unavailable.",
                        {"task": t["task"], "arguments": p["args"]})
                        for t in tasks for i, p in enumerate(planner[t["id"]])])
    trace = ask("trace", [(f"{c['candidate']}/{i}/{j}", instruction, {"source": c["code"], "arguments": p["args"]})
                          for c in artifact["outputs"] for i, p in enumerate(planner[c["id"]])
                          for j, instruction in enumerate(("Follow the code from the entry and predict the actual return.",
                                                           "Trace the expressions that determine the return. What value does this code produce?"))])
    for c in artifact["outputs"]:
        probes = planner[c["id"]]
        expected = [spec[f"{c['id']}/{j}"] for j in range(len(probes))]
        reading = [[trace[f"{c['candidate']}/{i}/{j}"] for i in range(len(probes))] for j in (0, 1)]
        c["audit"] = score(probes, expected, *reading)
        c["single_conflicts"] = score(probes, [r["expected"] for r in probes], reading[0], reading[0])["conflicts"]
    artifact["stages"] = {**artifact["stages"], **stages}
    artifact["readings"] = "isolated calls, two code-only tracing instructions"
    artifact["parent_predictions_sha256"] = hash_bytes(pilot_path)
    write(WORK / "predictions.json", artifact)
    print(f"Froze isolated predictions for {len(artifact['outputs'])} generated programs.")


def oracle():
    from concurrent.futures import ThreadPoolExecutor

    from blind_probe_oracle import contract_status, encode_probe
    from cross_oracle import compare, run_candidate
    from source_swap_benchmark import UNAVAILABLE, observed

    predictions = read("predictions.json")["outputs"]
    tasks = {t["id"]: t for t in read("oracle_inputs.json")}

    def label(c):
        task = tasks[c["id"]]
        inputs = task["samples"]
        truth = run_candidate(task["source"], inputs)
        if any(value[0] != "ok" for value in truth):
            return dict(candidate=c["candidate"], available=False)
        generated = run_candidate(c["code"], inputs)
        wrong = sum(not compare(a, b, task["atol"]) for a, b in zip(generated, truth, strict=True))
        audit_inputs = [encode_probe(dict(args=r["args"], kwargs={})) for r in c["audit"]["rows"]]
        contract = task["contract"]
        compatible = list(map(contract_status, run_candidate(contract, audit_inputs))) if contract else [None] * len(audit_inputs)
        values = run_candidate(task["source"], audit_inputs) if audit_inputs else []
        actual = run_candidate(c["code"], audit_inputs) if audit_inputs else []
        witness = []
        for ok, reference, got in zip(compatible, values, actual, strict=True):
            ref, cand = observed(reference), observed(got)
            available = ok is not False and ref is not UNAVAILABLE and cand is not UNAVAILABLE
            witness.append(dict(contract=ok, available=available,
                                expected={"value": ref} if available else {"unknown": True},
                                observed={"value": cand} if available else {"unknown": True},
                                mismatch=available and not compare(got, reference, task["atol"])))
        return dict(candidate=c["candidate"], available=True, failed=wrong, tests=len(inputs), witnesses=witness)

    with ThreadPoolExecutor(max_workers=8) as pool:
        labels = list(pool.map(label, predictions))
    write(WORK / "labels.json", dict(predictions_sha256=hash_bytes(WORK / "predictions.json"), labels=labels))
    counts = Counter("unavailable" if not r["available"] else "failed" if r["failed"] else "passed" for r in labels)
    print(f"Offline sandbox labels: {dict(counts)}")


def auc(rows, key):
    good = [r[key] for r in rows if not r["failed"]]
    bad = [r[key] for r in rows if r["failed"]]
    return sum((a > b) + 0.5 * (a == b) for a in bad for b in good) / (len(good) * len(bad)) if good and bad else None


def paired_auc_interval(rows, key):
    groups = {}
    for row in rows:
        groups.setdefault(row["id"], []).append(row)
    source = list(groups.values())
    rng = random.Random(2184)
    deltas = []
    for _ in range(1600):
        draws = [row for group in rng.choices(source, k=len(source)) for row in group]
        left, right = auc(draws, key), auc(draws, "direct")
        if left is not None and right is not None:
            deltas.append(left - right)
    deltas.sort()
    return [deltas[round(p * (len(deltas) - 1))] for p in (.025, .975)] if deltas else None


def evaluate():
    artifact = read("predictions.json")
    labeled = read("labels.json")
    if labeled["predictions_sha256"] != hash_bytes(WORK / "predictions.json"):
        raise ValueError("The offline labels belong to another run")
    labels = {row["candidate"]: row for row in labeled["labels"] if row["available"]}
    rows = [dict(c, **{k: v for k, v in labels[c["candidate"]].items() if k != "candidate"})
            for c in artifact["outputs"] if c["candidate"] in labels]
    for c in rows:
        conflicts = c["audit"]["conflicts"]
        c.update(risk=c["audit"]["risk"], conflicts=conflicts, unresolved=c["audit"]["unresolved"],
                 conflict_then_direct=(bool(conflicts), c["direct"]))
    flags = [c for c in rows if c["conflicts"]]
    supported = [c for c in rows if not c["conflicts"] and not c["unresolved"]]
    mismatches = [(c, r, w) for c in rows for r, w in zip(c["audit"]["rows"], c["witnesses"], strict=True)
                  if r["outcome"] == "Conflict"]
    report = dict(model=artifact["model"], revision=artifact["revision"], task_count=len({c["id"] for c in rows}),
                  attempts=artifact.get("attempts", TASKS * len(SEEDS)), parsed=len(artifact["outputs"]), candidates=len(rows),
                  failed=sum(bool(c["failed"]) for c in rows), tests=sum(c["tests"] for c in rows),
                  auroc={k: auc(rows, k) for k in ("direct", "risk", "conflicts", "unresolved", "single_conflicts", "conflict_then_direct")},
                  risk_minus_direct_auroc_ci95=paired_auc_interval(rows, "risk"),
                  conflict_then_direct_minus_direct_auroc_ci95=paired_auc_interval(rows, "conflict_then_direct"),
                  flagged=len(flags), flagged_failed=sum(bool(c["failed"]) for c in flags),
                  supported=len(supported), supported_failed=sum(bool(c["failed"]) for c in supported),
                  conflict_probes=len(mismatches), certified_conflicts=sum(w["mismatch"] for _, _, w in mismatches),
                  conflicts_agree_with_both_oracles=sum(w["mismatch"] and agree(r["expected"], w["expected"])
                                                         and agree(r["first"], w["observed"]) for _, r, w in mismatches),
                  predictions_sha256=labeled["predictions_sha256"], labels_sha256=hash_bytes(WORK / "labels.json"))
    write(RESULT, report)
    write(WORK / "evaluation_rows.json", rows)
    print(json.dumps(report, indent=2))


def demo_snapshot():
    metrics = json.loads(RESULT.read_bytes())
    rows = read("evaluation_rows.json")
    model = metrics["model"].removeprefix("Qwen/")
    examples = []
    used = set()
    picks = (
        ("A stable conflict on failing code", lambda c: c["failed"] and any(
            r["outcome"] == "Conflict" and w["mismatch"] for r, w in zip(c["audit"]["rows"], c["witnesses"]))),
        ("Uncertain on failing code", lambda c: c["failed"] and c["unresolved"] > 0 and bool(c["audit"]["rows"])),
        ("Agreement on passing code", lambda c: not c["failed"] and not c["conflicts"] and c["unresolved"] < 3),
        ("A missed bug", lambda c: c["failed"] and not c["conflicts"] and c["unresolved"] < 3),
    )
    for title, choose in picks:
        eligible = [c for c in rows if c["id"] not in used and choose(c)]
        if not eligible:
            continue
        chosen = min(eligible, key=lambda c: (len(c["code"].splitlines()), len(c["code"]), c["candidate"]))
        used.add(chosen["id"])
        examples.append({key: chosen[key] for key in ("candidate", "task", "code", "audit", "failed", "tests", "witnesses")} |
                        {"title": title, "model": model})
    if not examples:
        raise ValueError("No demo examples can be replayed from this evaluation")
    write(Path("demo/audit_data.json"), {"examples": examples, "metrics": metrics})
    print(f"Prepared {len(examples)} recorded examples from the benchmark.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("prepare", "oracle", "evaluate", "demo"))
    parser.add_argument("--grok", action="store_true")
    args = parser.parse_args()
    if args.grok:
        WORK /= "grok"
        RESULT = Path("results/self_audit_grok_metrics.json")
    {"prepare": prepare, "oracle": oracle, "evaluate": evaluate, "demo": demo_snapshot}[args.stage]()
