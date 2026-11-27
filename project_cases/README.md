# Project audit cases

| Case | Source supplied to the reviewers | Stable conflicts on three illustrated inputs | Independent checks failed |
| --- | --- | ---: | ---: |
| esbuild TypeScript lowering | Four Go and TypeScript source excerpts from v0.27.5 | 1 | 3/6 |
| Release planner | Five Grok-generated Python modules, with a seeded scheduling fault | 2 | 3/13 |
| Warehouse reservations | Five Grok-generated Python modules as written | 1 | 2/13 |

Jev held the esbuild and warehouse cases for review and flagged the release planner. Each case uses two task-only prompts and two source-only prompts, with the second reading in each pair seeing the inputs in reverse order. Both sides receive identical inputs. Jev sees the task and source as an independent reviewer. None of the reviewers receives expected or executed returns. Probes were selected to illustrate specific requirements before querying. These cases cannot establish accuracy over arbitrary repositories.

## esbuild

The downloaded checkouts are [v0.27.5](https://github.com/evanw/esbuild/tree/0102ae3306c6c74bdf5074fe6b20112c685f525f) and [v0.27.7](https://github.com/evanw/esbuild/tree/2025c9ff6ab15ba6b0f9d074fd732250cc46e4a3). The [upstream release note](https://github.com/evanw/esbuild/releases/tag/v0.27.7) documents the parameter-property regression. This is a historical reproduction. Prior model knowledge is possible.

The JavaScript API sends TypeScript and its target configuration to the Go compiler. The audit asks whether a native parameter field is emitted. The verification runs six checks with each release's published JavaScript API and saves the generated JavaScript. All six checks pass on v0.27.7. Source excerpts are covered by [esbuild's MIT license](ESBUILD-LICENSE).

From the repository root, to repeat the hosted review and the independent checks, with Node, Git, Grok Build, and `TYPESAFE_API_KEY` configured:

```sh
git clone --depth 1 --branch v0.27.5 https://github.com/evanw/esbuild.git work/project-review/esbuild-v0275
git clone --depth 1 --branch v0.27.7 https://github.com/evanw/esbuild.git work/project-review/esbuild-v0277
npm install --prefix work/project-review/runtimes --ignore-scripts --no-audit --no-fund --no-save old-esbuild@npm:esbuild@0.27.5 fixed-esbuild@npm:esbuild@0.27.7
python -m project_cases.esbuild_case
```

`esbuild_review.json` records the four raw model responses and every excerpt's SHA-256. `esbuild_checks.json` records the target rule and observed output of both releases.
Use `python -m project_cases.esbuild_case --verify-only` to repeat the execution checks with the saved review, without calling model providers.

## Python projects

Both projects run from the repository root and read a JSON object from standard input:

```sh
python -m project_cases.workflow.cli < project_cases/workflow/example.json
python -m project_cases.stockroom.cli < project_cases/stockroom/example.json
```

The seeded planner variant sums prerequisite finish times instead of taking their maximum. In the warehouse project, a rejected reservation for an unknown SKU inserts that SKU into the returned ledger. `checks.py` lists the independent acceptance cases. `reviews.json` records the raw reviews and source hashes. To verify the saved replay use `python -m unittest test_project_cases`. To re-collect the reviews and update the replay use `python -m project_cases.replay`.
