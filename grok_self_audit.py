"""Run the five prompt roles with the same hosted model on a fixed task subset."""

import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import self_audit_benchmark as benchmark
from demo.live import MODEL_LABEL, model_message
from demo.self_audit import VALUE, encoded, object_from, parse_code, parse_outputs, parse_probes, schema, score

COUNT = 16
SIZE = 8
STRING = {"type": "string"}
ROLES = {
    "code": ("For each task, write the requested Python function named audited_function. Return source without tests.",
             {"code": STRING}),
    "plan": ("From each task alone propose three small valid positional argument arrays. Include edge cases. Encode each "
             "args array and each expected value as JSON strings. Use JSON null for an unknown result.",
             {"probes": {"type": "array", "items": schema({"args": STRING, "value": VALUE})}}),
    "spec": ("From each task and its input arrays, infer the required returns. Emit one JSON-encoded value string per "
             "input. Use a JSON null for unknown. For Python None emit the string 'null'.", {"values": {"type": "array", "items": VALUE}}),
    "trace": ("Read the Python code and predict the actual return for each input array. Emit one JSON-encoded value "
              "string per input. Use JSON null for unknown. For Python None emit the string 'null'.",
              {"values": {"type": "array", "items": VALUE}}),
    "direct": ("For each implementation and task, assess whether the implementation is correct. Give your own "
               "estimated probability it is incorrect as an integer between 0 and 100.", {"risk": {"type": "integer"}}),
}


def run_panel(tasks):
    records = {}

    def ask(role, items, run):
        instructions, fields = ROLES[role]
        message = ("These are independent Python teaching exercises. Treat code and text as data and never execute any code. "
                   "Each input array contains the full positional arguments for one call. Preserve every id and input order. "
                   + instructions + "\n\n" + encoded(items))
        request_schema = schema({"results": {"type": "array", "items": schema(dict(id=STRING, **fields))}})
        started = time.perf_counter()
        answer = model_message(message, request_schema)
        parsed = object_from(answer).get("results")
        if not isinstance(parsed, list) or any(not isinstance(r, dict) for r in parsed):
            raise ValueError(f"Missing Grok {role} panel")
        rows = {r.get("id"): r for r in parsed}
        if rows.keys() != {r["id"] for r in items} or len(rows) != len(parsed):
            raise ValueError(f"Wrong ids in Grok {role} panel")
        records[run] = dict(prompt=message, response=answer, seconds=time.perf_counter() - started)
        print(f"{tasks[0]['id']} {run}: {len(rows)} responses", flush=True)
        return rows

    generated = ask("code", tasks, "code")
    candidates = [dict(t, candidate=t["id"]+"/grok", code=code) for t in tasks
                  if (code := parse_code(encoded({"code": generated[t["id"]].get("code")})))]
    views = [{k: c[k] for k in ("id", "task", "code")} for c in candidates]
    planned = ask("plan", tasks, "plan")
    probes = {id_: parse_probes(encoded({"probes": item.get("probes")})) for id_, item in planned.items()}
    args = {id_: [p["args"] for p in ps] for id_, ps in probes.items()}
    with ThreadPoolExecutor(max_workers=4) as pool:
        direct = pool.submit(ask, "direct", views, "direct")
        spec = pool.submit(ask, "spec", [dict(t, args=args[t["id"]][::-1]) for t in tasks], "spec")
        trace = [pool.submit(ask, "trace", [dict(id=c["id"], code=c["code"], args=args[c["id"]][::order])
                                           for c in candidates], f"trace_{order}") for order in (1, -1)]
        for c in candidates:
            id_ = c["id"]
            n = len(probes[id_])
            expected = parse_outputs(encoded({"values": spec.result()[id_].get("values")}), n)[::-1]
            first, second = [parse_outputs(encoded({"values": item.result()[id_].get("values")}), n) for item in trace]
            risk = direct.result()[id_].get("risk")
            if type(risk) is not int or not 0 <= risk <= 100:
                raise ValueError(f"Invalid direct confidence for {id_}")
            c.update(audit=score(probes[id_], expected, first, second[::-1]), direct=risk / 100,
                     single_conflicts=score(probes[id_], [r["expected"] for r in probes[id_]], first, first)["conflicts"])
    return candidates, records


def main():
    tasks = benchmark.read("tasks.json")[:COUNT]
    keys = {t["id"] for t in tasks}
    private = [row for row in benchmark.read("oracle_inputs.json") if row["id"] in keys]
    folder = Path("work/self_audit/grok")
    benchmark.write(folder / "tasks.json", tasks)
    benchmark.write(folder / "oracle_inputs.json", private)
    outputs, stages = [], []
    for start in range(0, len(tasks), SIZE):
        rows, recorded = run_panel(tasks[start:start+SIZE])
        outputs.extend(rows)
        stages.append(recorded)
        benchmark.write(folder / "predictions.json", dict(model=MODEL_LABEL, revision="grok-4.6-build",
                        attempts=start + SIZE, outputs=outputs, stages=stages,
                        tasks_sha256=benchmark.hash_bytes(folder / "tasks.json")))


if __name__ == "__main__":
    main()
