"""Prepare archived Python programs and paired specification changes."""

import ast
import gzip
import hashlib
import io
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from zipfile import ZipFile

WORK = Path("work/spec_cross")
EVO = "https://github.com/evo-eval/evoeval_release/releases/download/v0.1.0"
CODE = "https://github.com/evo-eval/evoeval/releases/download/v0.1.0"
SOURCES = {
    "original.gz": "https://github.com/evalplus/humanevalplus_release/releases/download/v0.1.10/HumanEvalPlus.jsonl.gz",
    "subtle.gz": f"{EVO}/EvoEval_subtle.jsonl.gz",
    "concise.gz": f"{EVO}/EvoEval_concise.jsonl.gz",
    "starcoder.zip": f"{CODE}/starcoder2-3b_temp_0.0.zip",
    "deepseek.zip": f"{CODE}/deepseek-coder-6.7b-instruct_temp_0.0.zip",
    "gpt4.zip": f"{CODE}/gpt-4-turbo_temp_0.0.zip",
}
MODELS = ("starcoder", "deepseek", "gpt4")
ENTRY = "audited_function"


def stable(value):
    return hashlib.sha256(value.encode()).hexdigest()


def load_jsonl(path):
    return [json.loads(line) for line in path.read_bytes().splitlines()]


def save_json(path, value):
    path.write_text(json.dumps(value, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8")


def dataset(raw):
    return {r["task_id"]: r for r in (json.loads(line) for line in gzip.decompress(raw).splitlines())}


class Normalize(ast.NodeTransformer):
    def __init__(self, entry):
        self.entry = entry

    @staticmethod
    def drop_doc(node):
        if ast.get_docstring(node, clean=False) is not None:
            node.body.pop(0)
            if not node.body:
                node.body.append(ast.Pass())

    def visit_Module(self, node):
        self.drop_doc(node)
        # Archived submissions occasionally contain examples at module scope.
        node.body = [n for n in node.body if not isinstance(n, ast.Expr)]
        return self.generic_visit(node)

    def visit_FunctionDef(self, node):
        self.drop_doc(node)
        if node.name == self.entry:
            node.name = ENTRY
        return self.generic_visit(node)

    def visit_ClassDef(self, node):
        self.drop_doc(node)
        return self.generic_visit(node)

    def visit_Name(self, node):
        if node.id == self.entry:
            node.id = ENTRY
        return node


def function(tree, entry):
    return next((n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == entry), None)


def normalize(source, entry):
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return None
    if function(tree, entry) is None:
        return None
    return ast.unparse(Normalize(entry).visit(tree))


def specification(row):
    fn = function(ast.parse(row["prompt"]), row["entry_point"])
    if fn is None:
        raise ValueError("Missing entry point in specification")
    prose = ast.get_docstring(fn)
    if not prose:
        raise ValueError("Missing natural-language specification")
    signature = f"{ENTRY}({ast.unparse(fn.args)})"
    return dict(signature=signature, prose=prose.replace(row["entry_point"] + "(", ENTRY + "("))


def input_case(raw):
    if isinstance(raw, list):
        args, kwargs = tuple(raw), {}
    else:
        try:
            call = ast.parse(f"f({raw})", mode="eval").body
            args = tuple(ast.literal_eval(arg) for arg in call.args)
            kwargs = {arg.arg: ast.literal_eval(arg.value) for arg in call.keywords}
        except (SyntaxError, ValueError, AttributeError):
            return None
        if None in kwargs:
            return None
    encoded = repr((args, kwargs))
    if len(encoded) > 2000:
        return None
    try:
        ast.literal_eval(encoded)
    except (SyntaxError, ValueError):
        return None
    return encoded


def test_cases(row):
    raw = row.get("inputs")
    if raw is None:
        raw = row["base_input"] + row["plus_input"]
    return set(case for item in raw if (case := input_case(item)) is not None)


def archive_code(raw):
    with ZipFile(io.BytesIO(raw)) as z:
        return {tuple(name.split("/")[1:3]): z.read(name).decode("utf-8", errors="replace")
                for name in z.namelist() if name.endswith("/0.py")}


def read_source(item):
    name, url = item
    path = WORK / name
    if path.exists():
        return name, path.read_bytes()
    import requests

    r = requests.get(url, timeout=60)
    r.raise_for_status()
    path.write_bytes(r.content)
    return name, r.content


def main():
    WORK.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=6) as pool:
        raw = dict(pool.map(read_source, SOURCES.items()))
    original, subtle, concise = (dataset(raw[tag + ".gz"]) for tag in ("original", "subtle", "concise"))
    archives = {name: archive_code(raw[name + ".zip"]) for name in MODELS}
    rows = []
    exclusions = {}
    for new_id, changed in sorted(subtle.items()):
        parent = changed["parent"]
        old = original[parent]
        variants = (old, changed, concise[parent])
        try:
            specs = [specification(r) for r in variants]
        except (ValueError, SyntaxError) as err:
            exclusions[parent] = str(err)
            continue
        impls = [{"origin": i, "generator": "reference",
                  "source": normalize(row["prompt"] + row["canonical_solution"], row["entry_point"])}
                 for i, row in enumerate(variants[:2])]
        if any(r["source"] is None for r in impls):
            exclusions[parent] = "reference parse or missing callable"
            continue
        before, after = test_cases(old), test_cases(changed)
        shared = sorted(before & after, key=stable)[:64]
        if not shared:
            exclusions[parent] = "no shared supported upstream input"
            continue
        suites = [shared + sorted(items - set(shared), key=stable)[:64] for items in (before, after)]
        for model, archive in archives.items():
            sources = (("humaneval", parent.replace("/", "_")),
                       ("EvoEval_subtle", new_id.replace("/", "_")))
            for i, key in enumerate(sources):
                text = archive.get(key, "")
                code = normalize(text, variants[i]["entry_point"])
                impls.append(dict(origin=i, generator=model, source=code))
        rows.append(dict(task=parent, evolved_task=new_id, specs=specs, implementations=impls,
                         shared_count=len(shared), suites=suites, original_atol=old["atol"]))
    save_json(WORK / "prepared.json", rows)
    save_json(WORK / "sources.json", {
        "sources": {name: {"url": url, "sha256": hashlib.sha256(raw[name]).hexdigest()}
                    for name, url in SOURCES.items()},
        "preparation_excluded": exclusions,
    })
    print(f"Prepared {len(rows)} tasks from {len(subtle)} evolved tasks; exclusions {len(exclusions)}")


if __name__ == "__main__":
    main()
