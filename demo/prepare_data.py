"""Extract the classroom examples from the project's recorded study artifacts."""

import json
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CASES = {
    "Mbpp/468": ("Wrong value, right verdict", "The edit flips the comparison in the minimum-tracking branch."),
    "Mbpp/296": ("Counting a duplicate", "Changing > to >= now counts equal pairs as well as inversions."),
    "heapq.nlargest": ("An untouched branch", "Both calls ask for two items, so neither enters the edited n == 1 branch."),
    "Mbpp/558": ("Both calls change", "The function adds corresponding digits where it used to subtract them."),
    "Mbpp/781": ("A model abstention", "This edit changes the rule for counting divisors. The reviewers can leave a call unresolved."),
}
MODELS = {"grok-4.6": "Grok 4.6", "gpt-6.2-sol": "GPT-6.2-Sol"}


def build():
    digests = {}

    def load(name):
        data = (ROOT / name).read_bytes()
        digests[name] = sha256(data).hexdigest()
        return json.loads(data)

    selected = {}
    folder = "work/hosted_hard"
    for part in (0, 1):
        prompts = load(f"{folder}/batch{part}.json")
        labels = {row["id"]: row for row in load(f"{folder}/key{part}.json")}
        answers = {
            kind: {model: {row["id"]: row[kind] for row in load(f"{folder}/{model}_{kind}_{part}.json")}
                   for model in MODELS}
            for kind in ("verdict", "returns")
        }
        for prompt in prompts:
            label = labels[prompt["id"]]
            parent = label["parent"]
            if parent not in CASES:
                continue
            title, note = CASES[parent]
            selected[parent] = dict(prompt, parent=parent, dataset=label["group"], title=title, note=note,
                                    actual=label["after"], changed=label["gold"], reviewers=[
                dict(name=name, verdict=answers["verdict"][model][prompt["id"]],
                     returns=answers["returns"][model][prompt["id"]]) for model, name in MODELS.items()
            ])

    hosted = load("results/hosted_hard_metrics.json")
    ablation = load("results/option_context_metrics.json")
    study = dict(
        models=list(MODELS.values()),
        calls=2 * hosted["gpt-6.2-sol"]["metrics"]["returns"]["pairs"],
        gates=hosted["gates"],
        qwen=[dict(label=label, total=row["raw"]["calls"],
                   standalone=round(row["raw"]["score"] * row["raw"]["calls"]),
                   displayed=round(row["offered"]["score"] * row["offered"]["calls"]))
              for label, panel in (("Reference-assisted", "witness"), ("Planner-assisted", "contrast"))
              for row in [ablation[panel]["both_correct"]]],
    )
    output = dict(cases=[selected[parent] for parent in CASES], study=study, source_sha256=digests)
    (ROOT / "demo/data.json").write_text(json.dumps(output, indent=2, ensure_ascii=False) + "\n",
                                        encoding="utf-8", newline="\n")


if __name__ == "__main__":
    build()
