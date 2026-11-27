# Contrastive Output Evidence for Execution-Free Code Review

The Review Lab asks a model to audit the Python it wrote. It starts with the task description and generated function. You do not supply tests or expected returns. The lab reviews code as text and never executes it.

## Start the demo

- **Offline** Open `index.html` in a browser. In the research workspace, use `output/Contrastive-Output-Evidence-Demo.html`.
- **Live** Install Python 3.11 or later and [Grok Build](https://docs.x.ai/build/cli/reference). Sign in with `grok login` if needed. On Windows, double-click `Start-Live-Demo.cmd`. On any platform, run `python -m demo --live`. The page opens on loopback and uses your local Grok Build session for Grok 4.6. Live review uses your account's quota. The saved replay works offline.

## Show it in class

1. Open **Self-audit** and choose the first recorded example. Read the task and look at the generated function.
2. Click **Run recorded audit**. Compare the predicted task returns with the predictions from tracing the code. **Reveal offline check** shows the independently measured result for that example.
3. In live mode, type a short task with a signature and edge cases, then click **Generate code** and **Audit generated code**. For example, ask for the second largest distinct integer and specify `None` when there are fewer than two distinct values. The same signed-in model handles generation, planning, and three separate readings. Live responses can vary.
4. Use **Edit review** for the earlier Grok and GPT examples. **Wrong value, right verdict** shows two models agreeing that the first call changed while predicting different returns.

The **Study results** page distinguishes the same-model audit results from the earlier paper experiments. Agreement covers the chosen probes. Verified returns are available on the saved cases only. The `SELF_AUDIT.md` protocol describes the scoring rule and offline checks.

In the 16-program Grok pilot, three programs failed the selected offline tests. The self-audit flagged one of those three and showed the input that exposed it. Direct self-review gave a stronger overall ranking on this small cohort. The live confidence shown at generation is the model's own estimate and can be wrong.

## Build and check

```text
python -m demo
python -m unittest test_demo -v
python -m unittest test_self_audit -v
```

The build writes the standalone HTML to `output/Contrastive-Output-Evidence-Demo.html`. No Python packages are required. `demo/data.json` records the source hashes of the saved predictions and benchmark summaries. In the full research workspace, `python -m demo.prepare_data` refreshes that file from the original study artifacts. The GitHub-ready bundle includes `paper.pdf`.

## Example sources

- MBPP+ v0.2.0, as distributed by [EvalPlus](https://github.com/evalplus/evalplus). The bundled cases use benchmark functions and inputs with experimental one-line edits. See `third_party/MBPP-LICENSE`.
- `heapq.nlargest` from [CPython 3.13.5](https://github.com/python/cpython/tree/v3.13.5), with an experimental one-line edit. See `third_party/CPython-LICENSE`.
