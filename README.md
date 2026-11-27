# Contrastive Output Evidence for Execution-Free Code Review

Can an AI flag a bug in code it wrote before anyone runs it? The demo compares two blinded predictions for the same input. One prompt asks what the task requires. A separate prompt asks what the generated code actually returns. Agreement within each view makes a disagreement across views concrete enough to inspect.

Jev independently reviews code from Grok and Qwen. It estimates task support and the chance of a concrete violation. The rule flags strong violations and holds inconclusive cases for human review. An unflagged result can miss a bug.

## Open the demo

Open `index.html` for the offline demo. Start with **esbuild · TypeScript lowering**. Browse the Go and TypeScript excerpts and reveal the audit, independent review, and execution checks. The picker also includes two runnable five-module Python projects. See [the project cases](project_cases/README.md) for code and evidence, [the classroom walkthrough](PRESENTATION.md), and the [IEEE paper](paper.pdf) for the earlier studies.

For a live run, install Python 3.11 or later and [Grok Build](https://docs.x.ai/build/cli/reference). Sign in using `grok login` if needed. Set `TYPESAFE_API_KEY` in your terminal environment to enable live Jev oversight. Start with `python -m demo --live` or double-click `Start-Live-Demo.cmd` on Windows. Choose **Try your own task** and generate a function. The live path uses Grok as the generator and offers both the Grok audit and, when configured, the independent Jev review. It sends your task and generated code to the corresponding providers, and it uses your account quota. The saved examples need no accounts.

![A verified disagreement between task and code predictions](demo/classroom-preview.png)

## Read the results

- **Generated-code oversight.** Jev reviewed 134 frozen generations from Grok 4.6 and Qwen2.5-Coder. The scored pilot covers 130 functions with offline labels. [OVERSIGHT.md](OVERSIGHT.md) gives the policy and the exact denominators.
- **Same-model self-audit.** Grok generated and audited 16 functions. Its blinded comparison exposed one of three failing programs. Direct self-review ranked failures better on this small pilot. See [SELF_AUDIT.md](SELF_AUDIT.md).
- **External reviewer comparison.** Grok, Jev, and Qwen all acted as reviewers on the same 10,000 archived task-and-code prompts. See [results/reviewer_gate_10000.json](results/reviewer_gate_10000.json).

## Build and check

```text
python -m demo
python -m unittest test_demo test_self_audit test_oversight test_project_cases -v
```

The build writes a standalone HTML file. The demo uses the Python standard library. It reads snippets as text and never executes the candidate. Saved execution outcomes were collected separately.

The replay uses MBPP+ benchmark functions and inputs as distributed by [EvalPlus](https://github.com/evalplus/evalplus). Edit review also includes a version of `heapq.nlargest` from [CPython 3.13.5](https://github.com/python/cpython/tree/v3.13.5). Licenses are in `third_party/`.
