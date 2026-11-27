"""Audit a historical esbuild compiler regression with the published JS API."""

import argparse
import hashlib
import json
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from demo.live import MODEL_LABEL, model_message
from demo.oversight import review
from demo.self_audit import VALUE, encoded, parse_outputs, schema, score

from .replay import write

ROOT = Path(__file__).resolve().parent
OLD = "0102ae3306c6c74bdf5074fe6b20112c685f525f"
FIXED = "2025c9ff6ab15ba6b0f9d074fd732250cc46e4a3"
TASK = """esbuild's JavaScript transform API accepts TypeScript and emits JavaScript for the selected target.
Audit whether the resulting class has a bare parameter-property declaration such as `count;` in its class body (not an ordinary field or an assignment).
The required result is false if the target is ES2021 or useDefineForClassFields is false. If class fields are supported (ES2022 here), define mode may use a bare field to establish the parameter property before constructor code. For these cases, assume that ES2022 with define mode should preserve that field. The JSON response per input is a boolean."""


def fixture(name, target, define, field, constructor):
    return dict(name=name, target=target, define=define, field=field, source=constructor)


STANDARD = "class Ticket { constructor(public count = 1) {} state = 2 }"
CASES = (
    fixture("ES2021 · parameter property and class field", "es2021", True, "count", STANDARD),
    fixture("ES2022 · native class fields", "es2022", True, "count", STANDARD),
    fixture("ES2021 · assignment semantics", "es2021", False, "count", STANDARD),
    fixture("ES2021 · string property", "es2021", True, "label",
            'class Batch { constructor(public label: string = "ready") {} }'),
    fixture("ES2021 · private parameter property", "es2021", True, "token",
            "class Job { constructor(private token: number = 42) {} }"),
    fixture("ES2022 · assignment semantics", "es2022", False, "count", STANDARD),
)

# The full checkouts stay local. Cite the pinned source and send the relevant functions only.
SLICES = {
    "internal/js_parser/js_parser_lower_class.go": ((1050, 1107), (1960, 1976)),
    "internal/js_parser/js_parser.go": ((6540, 6598),),
    "lib/shared/common.ts": ((165, 189), (402, 429), (687, 736)),
    "cmd/esbuild/service.go": ((1154, 1180),),
}
ENTRY = "internal/js_parser/js_parser_lower_class.go"


def git(folder, *args):
    return subprocess.check_output(["git", "-C", folder, *args]).decode()


def files_for(checkout):
    files = {}
    for path, ranges in SLICES.items():
        lines = git(checkout, "show", f"{OLD}:{path}").splitlines()
        files[path] = "\n\n".join(f"// {path}:{start}–{end}\n" + "\n".join(lines[start - 1:end])
                                        for start, end in ranges) + "\n"
    return files


def predict_values(role, context, inputs):
    prompt = ("Work from the provided data, without tools or execution. For each input predict whether the transform "
              "will emit a bare class field declaration for the named parameter property. "
              "Do not count constructor assignments, helper calls, or other fields. "
              f"Answer from the {role}. Return one JSON string 'true' or 'false' per input, or null if unsure.\n\n")
    return model_message(prompt + encoded({role: context, "inputs": inputs}),
                         schema({"values": {"type": "array", "items": VALUE}}))


def collect(files):
    source = "\n".join(files.values())
    inputs = [{key: value for key, value in case.items() if key != "name"} for case in CASES[:3]]
    with ThreadPoolExecutor(max_workers=5) as pool:
        requests = [
            pool.submit(predict_values, "specification", TASK, inputs),
            pool.submit(predict_values, "specification", TASK, inputs[::-1]),
            pool.submit(predict_values, "candidate source", source, inputs),
            pool.submit(predict_values, "candidate source", source, inputs[::-1]),
            pool.submit(review, TASK, source),
        ]
        raw = [call.result() for call in requests[:4]]
        jev = requests[-1].result()
    decoded = [parse_outputs(item, len(inputs)) for item in raw]
    probes = [{"args": [case], "expected": value} for case, value in zip(inputs, decoded[0], strict=True)]
    return dict(candidate="esbuild", title="esbuild · TypeScript lowering", provenance="Upstream regression · v0.27.5",
                model=MODEL_LABEL, task=TASK, entry=ENTRY, files=files, oversight=jev, raw=raw,
                audit=score(probes, decoded[1][::-1], decoded[2], decoded[3][::-1]),
                hashes={name: hashlib.sha256(body.encode()).hexdigest() for name, body in files.items()},
                includes_excerpts=True)


JS = """
const { resolve } = require("node:path");
const { readFileSync } = require("node:fs");
const { pkg, version, cases } = JSON.parse(readFileSync(0, "utf8"));
const esbuild = require(resolve(pkg));
if (esbuild.version !== version) throw Error("Wrong esbuild version");
(async () => {
  try {
    const results = [];
    for (const {source, target, define} of cases) {
      const result = await esbuild.transform(source, {
        loader: "ts", target, tsconfigRaw: {compilerOptions: {useDefineForClassFields: define}}
      });
      results.push(result.code);
    }
    process.stdout.write(JSON.stringify(results));
  } finally {
    esbuild.stop();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
"""


def verify(runtimes, record):
    outputs = []
    for package, version in (("old-esbuild", "0.27.5"), ("fixed-esbuild", "0.27.7")):
        payload = dict(pkg=str(runtimes / "node_modules" / package), version=version, cases=CASES)
        result = subprocess.run(["node", "-e", JS], input=json.dumps(payload),
                                capture_output=True, encoding="utf-8", check=True, timeout=30)
        outputs.append(json.loads(result.stdout))
    checks = []
    for case, before, after in zip(CASES, *outputs, strict=True):
        field = r"^\s*" + re.escape(case["field"]) + r";\s*$"
        expected = case["target"] == "es2022" and case["define"]
        actual = re.search(field, before, re.MULTILINE) is not None
        fixed = re.search(field, after, re.MULTILINE) is not None
        if fixed != expected:
            raise ValueError(f"The fixed upstream release does not match the spec on {case['name']}")
        checks.append(dict(name=case["name"], expected={"value": expected}, observed={"value": actual},
                           mismatch=expected != actual, available=True, fixed=fixed,
                           code_v0275=before, code_v0277=after))
    witnesses = [{key: value for key, value in row.items() if not key.startswith("code_")} for row in checks[:3]]
    return dict(record, witnesses=witnesses, tests=len(checks),
                failed=sum(check["mismatch"] for check in checks)), checks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify-only", action="store_true", help="Reuse the saved review and run both esbuild releases")
    args = parser.parse_args()
    workspace = ROOT.parent / "work" / "project-review"
    checkout = workspace / "esbuild-v0275"
    for folder, revision in ((checkout, OLD), (workspace / "esbuild-v0277", FIXED)):
        if git(folder, "rev-parse", "HEAD").strip() != revision:
            raise ValueError(f"Unexpected upstream revision in {folder}")
    files = files_for(checkout)
    raw = ROOT / "esbuild_review.json"
    if not args.verify_only:
        write(raw, collect(files))
    record = json.loads(raw.read_bytes())
    if files != record["files"]:
        raise ValueError("Saved reviews do not match the pinned source excerpts")
    graded, checks = verify(workspace / "runtimes", record)
    write(ROOT / "esbuild_checks.json", checks)
    projects = json.loads((ROOT / "demo.json").read_bytes())
    entry = {key: value for key, value in graded.items() if key != "raw"}
    write(ROOT / "demo.json", [entry, *(row for row in projects if row["candidate"] != entry["candidate"])])
    print(f"esbuild: {graded['audit']['conflicts']} stable conflicts, Jev {graded['oversight']['decision']}, "
          f"{graded['failed']} of {graded['tests']} failed before the fix. All fixed-release checks passed.")


if __name__ == "__main__":
    main()
