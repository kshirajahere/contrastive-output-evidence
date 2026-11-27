"use strict";

const auditData = JSON.parse($("audit-data").textContent);
const oversightData = JSON.parse($("oversight-data").textContent).reviews;
const recordedReviews = new Map(oversightData.map(row => [row.candidate, row]));
const own = {example: auditData.examples[0], code: "", model: "", confidence: null, run: null, oversight: null, reveal: false, busy: false};

const exampleNames = {
  "Mbpp/576/grok": "Sublist check · Grok",
  "Mbpp/62/grok": "Smallest number · Grok",
  "Mbpp/424/grok": "Last characters · Grok",
  "Mbpp/102/104": "Snake case to camel case · Qwen",
};

function showPython(code) {
  const panel = $("audit-code");
  if (!code) {
    panel.textContent = "Generated code will appear here.";
    return;
  }
  const tokens = /(#[^\n]*|\b(?:def|if|not|return|for|in|while|else|elif|from|import|and|or|is|lambda)\b|\b(?:True|False|None|\d+)\b)/g;
  panel.replaceChildren(...code.split("\n").map((line, index) => {
    const row = element("span", "python-line");
    const gutter = element("span", "python-gutter", String(index + 1));
    gutter.setAttribute("aria-hidden", "true");
    const source = element("span", "python-text");
    line.split(tokens).forEach((part, i) => {
      if (i % 2) source.append(element("span", part.startsWith("#") ? "python-comment" : "python-token", part));
      else source.append(part);
    });
    row.append(gutter, source);
    return row;
  }));
}

function auditValue(title, readings, kind) {
  const cell = element("div", `value ${kind || ""}`);
  cell.append(element("span", "", title));
  const shown = readings.map(item => known(item) ? JSON.stringify(item.value) : "Unsure");
  cell.append(element("code", "", shown[0]));
  cell.append(element("small", "diagnostic", shown[0] === shown[1] && known(readings[0]) && known(readings[1])
    ? "Both readings agree" : `Second reading: ${shown[1]}`));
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
  const flagged = result.decision !== "No issue flagged";
  header.append(element("h3", "", "Jev’s independent review"),
    element("span", `state ${flagged ? "review" : "agreed"}`, result.decision));
  const detail = element("p", "diagnostic",
    `${Math.round(result.support * 100)}% task support · ${Math.round(result.violation * 100)}% estimated violation`);
  panel.replaceChildren(header, detail);
}

function renderAudit() {
  $("audit-model").textContent = own.code ? `${own.model} · ${own.example ? "recorded generation" : "fresh generation"}` : state.live;
  showPython(own.code);
  $("audit-spec").hidden = !own.example;
  $("audit-spec").textContent = own.example?.task.split("\nPython signature:")[0].replace("Write a python function", "Write a Python function") || "";
  $("custom-task").hidden = Boolean(own.example);
  $("audit-custom").hidden = !state.live || !own.example;
  $("audit-confidence").hidden = own.confidence === null;
  $("audit-confidence").textContent = own.confidence === null ? "" : `Grok's self-rated confidence ${own.confidence}%`;
  $("audit-run").hidden = !own.code || Boolean(own.run);
  $("audit-run").textContent = own.example ? "Reveal the model’s audit →" : "Audit generated code →";
  $("audit-oversight").hidden = !own.code || Boolean(own.oversight) ||
    !(own.example ? own.run && recordedReviews.has(own.example.candidate) : state.jev);
  $("audit-oversight").textContent = own.example ? "Show Jev’s review" : "Ask Jev to review";
  $("audit-check").hidden = !own.example || !own.run || own.reveal;
  $("audit-reset").hidden = !own.run && !own.oversight;
  $("audit-tag").hidden = !own.run;
  $("audit-tag").textContent = own.run?.verdict || "";
  $("audit-tag").className = `tag ${own.run?.verdict === "Probes agree" ? "agreed" : "review"}`;
  ["audit-task", "audit-example", "audit-custom", "audit-generate", "audit-restore", "audit-run", "audit-oversight", "audit-reset", "audit-check"].forEach(id => { $(id).disabled = own.busy; });
  renderOversight();
  const body = $("audit-evidence");
  if (!own.run) {
    const views = element("div", "audit-preview");
    for (const [label, text] of [["Task reading", "What should the function return?"], ["Code reading", "What would the function return?"]]) {
      const view = element("div", "preview-view");
      view.append(element("strong", "", label), element("p", "", text));
      views.append(view);
    }
    body.replaceChildren(views);
    return;
  }
  const reading = element("p", "audit-summary", `${own.run.conflicts} ${own.run.conflicts === 1 ? "conflict" : "conflicts"} · ${own.run.unresolved} unresolved`);
  const probes = own.run.rows.map((row, i) => {
    const section = element("article", `call audit-probe ${row.outcome === "Conflict" ? "probe-conflict" : ""}`);
    const header = element("div", "call-header");
    const status = row.outcome === "Conflict" ? "review" : row.outcome === "Supports code" ? "agreed" : "";
    header.append(element("h3", "", `Probe ${i + 1}`), element("span", `state ${status}`, row.outcome));
    const call = element("code", "call-input", `audited_function(${row.args.map(arg => JSON.stringify(arg)).join(", ")})`);
    const track = element("div", "evidence-track split-evidence");
    track.append(auditValue("Task predicts", [row.expected, row.confirmed], "task-reading"),
      auditValue("Code predicts", [row.first, row.second], row.outcome === "Conflict" ? "wrong" : ""));
    section.append(header, call, track);
    if (own.reveal) {
      const checked = own.example.witnesses[i];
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
  body.replaceChildren(reading);
  if (featured) body.append(featured);
  if (own.reveal) {
    const {failed, tests} = own.example;
    body.append(element("p", "audit-offline", failed ? `The generated code failed ${failed} of ${tests} held-out checks.` : `The generated code passed all ${tests} held-out checks.`));
  }
  if (other.length) {
    const details = element("details", "other-probes");
    details.append(element("summary", "", `See ${other.length} more ${other.length === 1 ? "input" : "inputs"}`), ...other);
    body.append(details);
  }
}

function auditStatus(text, fail = false) {
  $("audit-status").textContent = text;
  $("audit-status").dataset.error = fail;
}

function selectAudit(index) {
  const example = auditData.examples[index];
  Object.assign(own, {example, code: example.code, model: example.model, confidence: null, run: null, oversight: null, reveal: false});
  $("audit-example").value = String(index);
  $("audit-task").value = example.task;
  renderAudit();
  auditStatus("Start with the recorded predictions. Then check them against actual execution.");
}

async function selfRequest(phase) {
  own.busy = true;
  renderAudit();
  const reviewing = phase === "oversight";
  auditStatus(reviewing ? "Jev is reviewing the task and code…" :
    phase === "generate" ? "Writing Python from your task…" : "Planning probes, then checking the task and code in separate sessions…");
  try {
    const response = await fetch(reviewing ? "/api/oversight" : "/api/self-audit", {method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({phase, sample: {task: $("audit-task").value, code: own.code}})});
    const result = await response.json();
    if (!response.ok) throw new Error(result.error);
    if (phase === "generate") {
      Object.assign(own, {example: null, code: result.code, model: result.model, confidence: result.confidence ?? null, run: null, oversight: null, reveal: false});
      auditStatus("Code generated. Audit it to see where the model's readings disagree.");
    } else if (reviewing) {
      own.oversight = result;
      auditStatus("Jev reviewed the source as text. No code ran.");
    } else {
      own.run = result;
      auditStatus("Live predictions. Inspect the arguments and both readings before trusting the code.");
    }
  } catch (error) {
    auditStatus(responseError(error), true);
  } finally {
    own.busy = false;
    renderAudit();
  }
}

$("audit-example").replaceChildren(...auditData.examples.map((example, index) => {
  const option = element("option", "", exampleNames[example.candidate] || example.title);
  option.value = String(index);
  return option;
}));
$("audit-example").addEventListener("change", e => selectAudit(Number(e.target.value)));
$("audit-restore").addEventListener("click", () => selectAudit(Number($("audit-example").value)));
$("audit-custom").addEventListener("click", () => {
  Object.assign(own, {example: null, code: "", confidence: null, run: null, oversight: null, reveal: false});
  renderAudit();
  $("audit-task").focus();
  auditStatus("Write a Python task to send it to the signed-in Grok model.");
});
$("audit-task").addEventListener("input", () => {
  Object.assign(own, {example: null, code: "", confidence: null, run: null, oversight: null, reveal: false});
  renderAudit();
  auditStatus("Generate a function for your edited task.");
});
$("audit-generate").addEventListener("click", () => selfRequest("generate"));
$("audit-run").addEventListener("click", () => {
  if (!own.example) return selfRequest("audit");
  own.run = own.example.audit;
  renderAudit();
  auditStatus("The model made these predictions without executing the function.");
  ($("audit-oversight").hidden ? $("audit-check") : $("audit-oversight")).focus();
});
$("audit-oversight").addEventListener("click", () => {
  if (!own.example) return selfRequest("oversight");
  own.oversight = recordedReviews.get(own.example.candidate);
  renderAudit();
  auditStatus("Jev saw only the task and code. The offline check was held back.");
  if (!$("audit-check").hidden) $("audit-check").focus();
});
$("audit-check").addEventListener("click", () => {
  own.reveal = true;
  renderAudit();
  auditStatus("These execution results were collected separately for evaluation.");
  $("audit-reset").focus();
});
$("audit-reset").addEventListener("click", () => {
  Object.assign(own, {run: null, oversight: null, reveal: false});
  renderAudit();
  $("audit-run").focus();
  auditStatus("Ready to audit again.");
});

const m = auditData.metrics;
$("audit-study-caption").textContent = `${m.model} generated and audited ${m.candidates} Python functions. ${m.failed} failed the offline tests.`;
const catchCount = element("div", "catch-count");
catchCount.append(element("strong", "", `${m.flagged_failed} of ${m.failed}`), element("span", "", "failing functions flagged"));
$("audit-study-chart").replaceChildren(catchCount);
$("audit-study-note").textContent = `The flagged input exposed a real error. Direct self-review ranked failures better on this small pilot (AUROC ${m.auroc.direct.toFixed(3)} vs. ${m.auroc.risk.toFixed(3)}).`;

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
$("gate-caption").textContent = `${gateData.prompts.toLocaleString("en-US")} task-and-code prompts from ${gateData.tasks} problems. Higher within-task AUROC means better ranking of passing and failing candidates for the same task.`;
$("gate-chart").replaceChildren(...[["grok", "Grok 4.6"], ["jev", "Jev 1.14"], ["qwen", "Qwen 2.5"]].map(([key, label], i) => {
  const value = gateData.direct[key];
  return bar(label, value, 1, i ? "muted-bar" : "", value.toFixed(4));
}));
const [lower, upper] = gateData.paired.map(value => (100 * value).toFixed(2));
$("gate-note").textContent = `Grok led on this benchmark. The 95% interval for its lead over Jev runs from ${lower} to +${upper} percentage points, so the difference remains uncertain.`;
window.addEventListener("live-ready", renderAudit);
selectAudit(0);
