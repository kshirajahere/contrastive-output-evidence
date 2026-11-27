"use strict";

const auditData = JSON.parse($("audit-data").textContent);
const projectData = JSON.parse($("project-data").textContent);
const examples = [...projectData, ...auditData.examples];
const oversightData = JSON.parse($("oversight-data").textContent).reviews;
const recordedReviews = new Map(oversightData.map(row => [row.candidate, row]));
projectData.forEach(example => recordedReviews.set(example.candidate, example.oversight));
const own = {example: examples[0], code: "", model: "", confidence: null, run: null, oversight: null, reveal: false, busy: false};

const exampleNames = {
  "Mbpp/576/grok": "Sublist check · Grok",
  "Mbpp/62/grok": "Smallest number · Grok",
  "Mbpp/424/grok": "Last characters · Grok",
  "Mbpp/102/104": "Snake case to camel case · Qwen",
};

function showSource(code) {
  const panel = $("audit-code");
  const tokens = /((?:#|\/\/)[^\n]*|\b(?:def|func|class|if|not|return|for|in|while|else|elif|from|import|export|let|const|var|and|or|is|lambda)\b|\b(?:True|False|None|true|false|null|nil|\d+)\b)/g;
  let sourceLine = 1;
  panel.replaceChildren(...code.split("\n").map(line => {
    const excerpt = own.example?.includes_excerpts && line.match(/^\/\/ \S+:(\d+)–(\d+)$/);
    const row = element("span", "python-line");
    const gutter = element("span", "python-gutter", excerpt ? "" : String(sourceLine++));
    gutter.setAttribute("aria-hidden", "true");
    const source = element("span", "python-text");
    if (excerpt) {
      sourceLine = Number(excerpt[1]);
      line = `// Lines ${excerpt[1]}–${excerpt[2]}`;
    }
    line.split(tokens).forEach((part, i) => {
      if (i % 2) source.append(element("span", part.startsWith("#") || part.startsWith("//") ? "python-comment" : "python-token", part));
      else source.append(part);
    });
    row.append(gutter, source);
    return row;
  }));
}

function auditValue(title, readings, kind, structured) {
  const cell = element("div", `value ${kind || ""}`);
  cell.append(element("span", "", title));
  const shown = readings.map(item => known(item) ? JSON.stringify(item.value, null, structured ? 1 : 0) : "Unsure");
  if (structured) cell.classList.add("structured-value");
  cell.append(element("code", "", shown[0]));
  if (shown[0] !== shown[1]) cell.append(element("small", "diagnostic", `Second reading: ${shown[1]}`));
  return cell;
}

function renderOversight() {
  const panel = $("oversight-evidence");
  panel.hidden = !own.oversight;
  if (!own.oversight) {
    panel.replaceChildren();
    return;
  }
  const result = own.oversight;
  const header = element("div", "call-header");
  header.append(element("h3", "", "Jev’s independent review"),
    element("span", result.decision === "No issue flagged" ? "state" : "state review", result.decision));
  const detail = element("p", "diagnostic",
    `${Math.round(result.support * 100)}% task support · ${Math.round(result.violation * 100)}% estimated violation`);
  panel.replaceChildren(header, detail);
}

function renderAudit() {
  const project = own.example?.files;
  $("self-source-title").textContent = own.example?.includes_excerpts ? "Task and source code" : "Task and generated code";
  $("audit-model").hidden = !own.code;
  $("audit-model").textContent = own.example?.includes_excerpts ? own.example.provenance : own.code
    ? `Written by ${own.model}${project ? ` · ${own.example.provenance}` : ""}` : "";
  $("audit-program").hidden = !own.code;
  if (own.code) {
    const scroller = $("audit-code-box");
    const scrollTop = scroller.scrollTop;
    showSource(own.code);
    scroller.scrollTop = scrollTop;
  }
  $("audit-spec").hidden = !own.example;
  $("audit-spec").textContent = own.example?.includes_excerpts
    ? "Can esbuild lower a TypeScript constructor property to JavaScript for ES2021?"
    : project ? own.example.task.split(".")[0] + "."
    : own.example?.task.split("\nPython signature:")[0].replace("Write a python function", "Write a Python function") || "";
  $("project-contract").hidden = !project;
  $("project-requirements").textContent = project ? own.example.task : "";
  $("project-file").hidden = !project;
  $("custom-task").hidden = Boolean(own.example);
  $("audit-custom").hidden = !state.live || !own.example;
  $("audit-confidence").hidden = own.confidence === null;
  $("audit-confidence").textContent = own.confidence === null ? "" : `Grok's self-rated confidence ${own.confidence}%`;
  $("audit-run").hidden = !own.code || Boolean(own.run);
  $("audit-run").textContent = own.example ? "Reveal the model’s audit →" : "Audit generated code →";
  $("audit-oversight").hidden = !own.code || Boolean(own.oversight) ||
    !(own.example ? own.run && recordedReviews.has(own.example.candidate) : state.jev);
  $("audit-oversight").className = $("audit-run").hidden ? "primary" : "secondary";
  $("audit-oversight").textContent = own.example ? "Show Jev’s review" : "Ask Jev to review";
  $("audit-check").hidden = !own.example || !own.run || own.reveal;
  $("audit-check").className = $("audit-oversight").hidden ? "primary" : "text-button";
  $("audit-reset").hidden = !own.run && !own.oversight;
  $("audit-tag").hidden = !own.run;
  $("audit-tag").textContent = own.run?.verdict || "";
  $("audit-tag").className = `tag ${own.run?.verdict === "Probes agree" ? "agreed" : "review"}`;
  ["audit-task", "audit-example", "audit-custom", "audit-generate", "audit-restore", "audit-run", "audit-oversight", "audit-reset", "audit-check", "project-file"].forEach(id => { $(id).disabled = own.busy; });
  renderOversight();
  const body = $("audit-evidence");
  if (!own.run) {
    body.replaceChildren();
    if (!own.code) body.append(element("p", "audit-preview", "Generate a function to start."));
    return;
  }
  const reading = element("p", "audit-summary", `${own.run.conflicts} ${own.run.conflicts === 1 ? "conflict" : "conflicts"} · ${own.run.unresolved} unresolved`);
  const probes = own.run.rows.map((row, i) => {
    const section = element("article", `call audit-probe ${row.outcome === "Conflict" ? "probe-conflict" : ""}`);
    const header = element("div", "call-header");
    const status = row.outcome === "Conflict" ? "review" : row.outcome === "Supports code" ? "agreed" : "";
    const witness = own.example?.witnesses[i];
    const inputHeading = element("h3", "", project ? witness.name : undefined);
    if (!project) inputHeading.append(element("code", "call-input", `audited_function(${row.args.map(arg => JSON.stringify(arg)).join(", ")})`));
    header.append(inputHeading, element("span", `state ${status}`, row.outcome));
    section.append(header);
    if (project) {
      const input = element("details", "project-input");
      const payload = element("pre", "", JSON.stringify(row.args[0], null, 2));
      input.append(element("summary", "", "Input JSON"), payload);
      section.append(input);
    }
    const track = element("div", "evidence-track split-evidence");
    const structured = project && !own.example.includes_excerpts;
    if (own.example?.includes_excerpts) section.append(element("p", "diagnostic", "Does the output contain a bare parameter field?"));
    track.append(auditValue("Task only", [row.expected, row.confirmed], "task-reading", structured),
      auditValue("Code only", [row.first, row.second], row.outcome === "Conflict" ? "wrong" : "", structured));
    section.append(track);
    if (row.task_agrees && row.code_agrees) {
      section.append(element("p", "diagnostic", "Two readings agree on each side."));
    }
    if (own.reveal) {
      const checked = witness;
      if (project) {
        const proof = element("details", "project-input project-proof");
        const values = {expected: checked.expected, actual: checked.observed};
        if ("fixed" in checked) values.fixed = {value: checked.fixed};
        proof.append(element("summary", "", checked.mismatch ? "Bug confirmed" : "Outputs match"),
          element("pre", "", JSON.stringify(values, null, 2)));
        section.append(proof);
        return section;
      }
      const text = checked?.available ? `Expected ${JSON.stringify(checked.expected.value)} · actual ${JSON.stringify(checked.observed.value)}` : "Offline check unavailable for this input.";
      const proof = element("p", "truth probe-proof");
      if (checked?.available) proof.append(element("strong", "", checked.mismatch ? "Bug confirmed" : "Returns match"), " · ");
      proof.append(text);
      section.append(proof);
    }
    return section;
  });
  const focus = own.run.rows.findIndex(row => row.outcome === "Conflict");
  const featured = focus < 0 ? probes[0] : probes[focus];
  const other = probes.filter(probe => probe !== featured);
  const moreOpen = body.querySelector("details")?.open;
  body.replaceChildren();
  if (featured) body.append(featured);
  if (own.run.unresolved || own.run.conflicts > 1) body.append(reading);
  if (own.reveal) {
    const {failed, tests} = own.example;
    body.append(element("p", "audit-offline", failed ? `Failed ${failed} of ${tests} held-out checks.` : `Passed all ${tests} held-out checks.`));
  }
  if (other.length) {
    const details = element("details", "other-probes");
    details.open = Boolean(moreOpen);
    details.append(element("summary", "", `See ${other.length} more ${other.length === 1 ? "input" : "inputs"}`), ...other);
    body.append(details);
  }
}

function auditStatus(text, fail = false) {
  $("audit-status").textContent = text;
  $("audit-status").dataset.error = fail;
}

function selectAudit(index) {
  const example = examples[index];
  const file = $("project-file");
  file.replaceChildren(...Object.keys(example.files || {}).map(name => {
    const choice = element("option", "", name.split("/").at(-1));
    choice.value = name;
    return choice;
  }));
  file.value = example.entry || "";
  showCodeLanguage(example, file.value);
  $("project-contract").open = false;
  Object.assign(own, {example, code: example.files?.[example.entry] || example.code, model: example.model, confidence: null, run: null, oversight: null, reveal: false});
  $("audit-example").value = String(index);
  $("audit-task").value = example.task;
  renderAudit();
  $("audit-code-box").scrollTop = 0;
  if (example.includes_excerpts) {
    const start = [...$("audit-code").children].find(line => line.textContent.includes("Initialize TypeScript constructor parameter fields"));
    if (start) $("audit-code-box").scrollTop = start.offsetTop - $("audit-code").offsetTop;
  }
  auditStatus("");
}

async function selfRequest(phase) {
  own.busy = true;
  renderAudit();
  const reviewing = phase === "oversight";
  auditStatus(reviewing ? "Jev is reviewing…" :
    phase === "generate" ? "Generating Python…" : "Checking the task and code separately…");
  let next;
  try {
    const response = await fetch(reviewing ? "/api/oversight" : "/api/self-audit", {method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({phase, sample: {task: $("audit-task").value, code: own.code}})});
    const result = await response.json();
    if (!response.ok) throw new Error(result.error);
    auditStatus("");
    if (phase === "generate") {
      Object.assign(own, {example: null, code: result.code, model: result.model, confidence: result.confidence ?? null, run: null, oversight: null, reveal: false});
      next = $("audit-run");
    } else if (reviewing) {
      own.oversight = result;
      next = own.run ? $("audit-reset") : $("audit-run");
    } else {
      own.run = result;
      next = !state.jev || own.oversight ? $("audit-reset") : $("audit-oversight");
    }
  } catch (error) {
    auditStatus(responseError(error), true);
  } finally {
    own.busy = false;
    renderAudit();
    next?.focus();
  }
}

for (const [label, group] of [["Projects", projectData], ["Short examples", auditData.examples]]) {
  const choices = element("optgroup", "");
  choices.label = label;
  for (const example of group) {
    const option = element("option", "", exampleNames[example.candidate] || example.title);
    option.value = String(examples.indexOf(example));
    choices.append(option);
  }
  $("audit-example").append(choices);
}
$("audit-example").addEventListener("change", e => selectAudit(Number(e.target.value)));
function showCodeLanguage(example, file) {
  const language = file.endsWith(".go") ? "Go" : file.endsWith(".ts") ? "TypeScript" : "Python";
  $("code-language").textContent = example.includes_excerpts ? `${language} excerpts` : language;
}
$("project-file").addEventListener("change", e => {
  own.code = own.example.files[e.target.value];
  showCodeLanguage(own.example, e.target.value);
  showSource(own.code);
  $("audit-code-box").scrollTop = 0;
});
$("audit-restore").addEventListener("click", () => selectAudit(Number($("audit-example").value)));
$("audit-custom").addEventListener("click", () => {
  Object.assign(own, {example: null, code: "", confidence: null, run: null, oversight: null, reveal: false});
  $("code-language").textContent = "Python";
  renderAudit();
  $("audit-task").focus();
  auditStatus("Write a Python task to send it to the signed-in Grok model.");
});
$("audit-task").addEventListener("input", () => {
  Object.assign(own, {example: null, code: "", confidence: null, run: null, oversight: null, reveal: false});
  renderAudit();
  auditStatus("");
});
$("audit-generate").addEventListener("click", () => selfRequest("generate"));
$("audit-run").addEventListener("click", () => {
  if (!own.example) return selfRequest("audit");
  own.run = own.example.audit;
  renderAudit();
  auditStatus("");
  ($("audit-oversight").hidden ? $("audit-check") : $("audit-oversight")).focus();
});
$("audit-oversight").addEventListener("click", () => {
  if (!own.example) return selfRequest("oversight");
  own.oversight = recordedReviews.get(own.example.candidate);
  renderAudit();
  auditStatus("");
  if (!$("audit-check").hidden) $("audit-check").focus();
});
$("audit-check").addEventListener("click", () => {
  own.reveal = true;
  renderAudit();
  auditStatus("");
  $("audit-reset").focus();
});
$("audit-reset").addEventListener("click", () => {
  Object.assign(own, {run: null, oversight: null, reveal: false});
  renderAudit();
  $("audit-run").focus();
  auditStatus("");
});

const m = auditData.metrics;
$("audit-study-caption").textContent = `${m.candidates} Python functions generated and audited by ${m.model}.`;
const catchCount = element("div", "catch-count");
catchCount.append(element("strong", "", `${m.flagged_failed} of ${m.failed}`), element("span", "", "failing functions flagged"));
$("audit-study-chart").replaceChildren(catchCount);
$("audit-study-note").textContent = `Direct self-review ranked failures better on this pilot (AUROC ${m.auroc.direct.toFixed(3)} vs. ${m.auroc.risk.toFixed(3)}).`;

const generators = [...new Set(oversightData.map(row => row.generator))];
$("oversight-chart").replaceChildren(...generators.map(generator => {
  const rows = oversightData.filter(row => row.generator === generator && row.failed !== null);
  const failed = rows.filter(row => row.failed);
  const flagged = failed.filter(row => row.decision !== "No issue flagged").length;
  const passingHeld = rows.filter(row => !row.failed && row.decision !== "No issue flagged").length;
  const panel = element("div", "oversight-stat");
  panel.append(element("h3", "", generator), element("strong", "", `${flagged} of ${failed.length}`),
    element("p", "", "failing functions flagged or held"),
    element("p", "diagnostic", `${rows.length} graded · ${passingHeld} passing functions also flagged or held`));
  return panel;
}));

const gateData = JSON.parse($("gate-data").textContent);
$("gate-caption").textContent = `${gateData.prompts.toLocaleString("en-US")} prompts from ${gateData.tasks} problems · Within-task AUROC (higher is better)`;
$("gate-chart").replaceChildren(...[["grok", "Grok 4.6"], ["jev", "Jev 1.14"], ["qwen", "Qwen 2.5"]].map(([key, label], i) => {
  const value = gateData.direct[key];
  return bar(label, value, 1, i ? "muted-bar" : "", value.toFixed(4));
}));
const [lower, upper] = gateData.paired.map(value => (100 * value).toFixed(2));
$("gate-note").textContent = `Grok vs. Jev remains inconclusive (95% interval: ${lower} to +${upper} percentage points).`;
window.addEventListener("live-ready", renderAudit);
selectAudit(0);
