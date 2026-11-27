# Classroom walkthrough

Open the standalone demo HTML in your browser. The saved responses work offline.

1. Keep **Sublist check · Grok** selected. Ask whether the code should return `true` for `([1, 2, 3, 4], [2, 3])`.
2. Click **Reveal the model’s audit**. Grok read the task and the code in separate prompts. Both task readings predicted `true`. Both code readings predicted `false`. The method flags that specific disagreement.
3. Click **Show Jev’s review**, then **Reveal offline check**. Jev flagged no issue. The independent check confirmed the predicted mismatch, and the function failed 5 of 16 held-out checks. The review methods never ran the candidate.
4. Switch to **Snake case to camel case · Qwen**. Repeat the three reveals. Jev now flags the function, which failed 15 of 16 held-out checks.
5. Open **Results**. On the generated-code pilot, Jev flagged or held 24 of 39 failing Qwen functions and none of the three failing Grok functions. The separate 10,000-prompt study compares reviewer rankings on archived code.

If asked what is original, point to the two blinded readings on the same input and their agreement rule. That produces an inspectable, input-level reason to hold code for review. Jev adds an independent check of the full function. Either method can miss an error.
