# Jev oversight of Grok and Qwen generations

Jev 1.14.0 reviewed the 16 Grok and 118 Qwen generations already frozen in the self-audit experiments. Each request included the task and one generated function. It omitted the generator name, confidence, audit outputs, and offline labels. No candidate code was executed by the demo or reviewer.

Two typed Noul questions estimate support for the task and the presence of a concrete specification violation. The same thresholds apply to both generators. Support of at least 0.65 and violation of at most 0.35 yields **No issue flagged**. Support of at most 0.35 and violation of at least 0.65 yields **Flagged**. The rest are **Hold for review**. A hold is a referral for further review.

| Code generator | Reviewed | Graded | Failing | Failing flagged | Failing held | Failing unflagged | Passing flagged or held |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Grok 4.6 | 16 | 16 | 3 | 0 | 0 | 3 | 3 |
| Qwen2.5-Coder | 118 | 114 | 39 | 8 | 16 | 15 | 12 |

Four Qwen candidates lack a usable offline label and are excluded from the decision counts. These cohorts have different sizes and problem mixes. The three Grok failures give little information about sensitivity on broader Grok output.

The first classroom case is a Grok function that Jev left unflagged and the blinded return comparison flagged. An independent check reproduced the disagreement. The second is a failing Qwen function flagged by Jev. The saved cases illustrate the decisions. The table uses all eligible functions.

[`results/jev_generated_oversight.json`](results/jev_generated_oversight.json) records the per-candidate scores, decisions, labels, and hashes of the frozen inputs and labels. `python -m unittest test_oversight -v` checks the scores and labels against the linked artifacts. The 10,000-prompt external reviewer comparison is a separate experiment where Grok, Qwen, and Jev each assess existing code.
