"use strict";

const auditData = JSON.parse($("audit-data").textContent);
const own = {example: auditData.examples[0], code: "", model: "", confidence: null, run: null, reveal: false, busy: false};

function auditValue(title, readings, kind) {
  const cell = element("div", `value ${kind || ""}`);
  cell.append(element("span", "", title));
  const shown = readings.map(item => known(item) ? JSON.stringify(item.value) : "Unsure");
  cell.append(element("code", "", shown[0]));
  cell.append(element("small", "diagnostic", `Second reading ${shown[1]}`));
  return cell;
}

function renderAudit() {
  $("audit-model").textContent = own.code ? `${own.model} · ${own.example ? "recorded generation" : "fresh generation"}` : state.live ? `${state.live} · live` : "Choose a recorded generation";
  $("audit-code").textContent = own.code || "Generated code will appear here.";
  $("audit-confidence").hidden = own.confidence === null;
  $("audit-confidence").textContent = own.confidence === null ? "" : `Grok's self-rated confidence ${own.confidence}%`;
  $("audit-task").readOnly = !state.live;
  $("audit-generate").hidden = !state.live;
  $("audit-run").hidden = !own.code || Boolean(own.run);
  $("audit-run").textContent = own.example ? "Run recorded audit →" : "Audit generated code →";
  $("audit-check").hidden = !own.example || !own.run || own.reveal;
  $("audit-reset").hidden = !own.run;
  $("audit-tag").textContent = own.run ? own.run.verdict : "Awaiting review";
  $("audit-tag").className = `tag ${own.run && own.run.verdict !== "Probes agree" ? "review" : ""}`;
  $("audit-restore").hidden = Boolean(own.example) || !state.live;
  ["audit-task", "audit-example", "audit-generate", "audit-restore", "audit-run", "audit-reset", "audit-check"].forEach(id => { $(id).disabled = own.busy; });
  ["stage-code", "stage-audit", "stage-check"].forEach((id, i) => {
    const active = own.reveal ? 2 : own.run ? 1 : 0;
    if (i === active) $(id).setAttribute("aria-current", "step");
    else $(id).removeAttribute("aria-current");
  });
  const body = $("audit-evidence");
  if (!own.run) {
    body.replaceChildren(element("div", "audit-empty", "The audit will compare what the task requires with what the generated function appears to return."));
    return;
  }
  const reading = element("p", "audit-summary", `${own.run.conflicts} stable ${own.run.conflicts === 1 ? "conflict" : "conflicts"} · ${own.run.unresolved} unresolved probe slots`);
  body.replaceChildren(reading, ...own.run.rows.map((row, i) => {
    const section = element("article", "call audit-probe");
    const header = element("div", "call-header");
    const status = row.outcome === "Conflict" ? "review" : row.outcome === "Supports code" ? "agreed" : "";
    header.append(element("h3", "", `Probe ${i + 1}`), element("span", `state ${status}`, row.outcome));
    const call = element("code", "call-input", `audited_function(${row.args.map(arg => JSON.stringify(arg)).join(", ")})`);
    const track = element("div", "evidence-track split-evidence");
    track.append(auditValue("Task predicts", [row.expected, row.confirmed], ""),
      auditValue("Code predicts", [row.first, row.second], row.outcome === "Conflict" ? "wrong" : ""));
    section.append(header, call, track);
    if (own.reveal) {
      const checked = own.example.witnesses[i];
      const text = checked?.available ? `Offline check · expected ${JSON.stringify(checked.expected.value)}, observed ${JSON.stringify(checked.observed.value)}` : "Offline check unavailable for this probe.";
      section.append(element("p", "truth", text));
    }
    return section;
  }));
  if (own.reveal) {
    const {failed, tests} = own.example;
    body.append(element("p", "audit-offline", failed ? `The generated code failed ${failed} of ${tests} held-out checks.` : `The generated code passed all ${tests} held-out checks.`));
  }
}

function auditStatus(text, fail = false) {
  $("audit-status").textContent = text;
  $("audit-status").dataset.error = fail;
}

function selectAudit(index) {
  const example = auditData.examples[index];
  Object.assign(own, {example, code: example.code, model: example.model, confidence: null, run: null, reveal: false});
  $("audit-example").value = String(index);
  $("audit-task").value = example.task;
  renderAudit();
  auditStatus("The answer is hidden until you reveal the offline check.");
}

async function selfRequest(phase) {
  own.busy = true;
  renderAudit();
  auditStatus(phase === "generate" ? "Writing Python from your task…" : "Planning probes, then checking the task and code in separate sessions…");
  try {
    const response = await fetch("/api/self-audit", {method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({phase, sample: {task: $("audit-task").value, code: own.code}})});
    const result = await response.json();
    if (!response.ok) throw new Error(result.error);
    if (phase === "generate") {
      Object.assign(own, {example: null, code: result.code, model: result.model, confidence: result.confidence ?? null, run: null, reveal: false});
      auditStatus("Code generated. Audit it to see where the model's readings disagree.");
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
  const option = element("option", "", example.title);
  option.value = String(index);
  return option;
}));
$("audit-example").addEventListener("change", e => selectAudit(Number(e.target.value)));
$("audit-restore").addEventListener("click", () => selectAudit(Number($("audit-example").value)));
$("audit-task").addEventListener("input", () => {
  Object.assign(own, {example: null, code: "", confidence: null, run: null, reveal: false});
  renderAudit();
  auditStatus("Generate a function for your edited task.");
});
$("audit-generate").addEventListener("click", () => selfRequest("generate"));
$("audit-run").addEventListener("click", () => {
  if (!own.example) return selfRequest("audit");
  own.run = own.example.audit;
  renderAudit();
  auditStatus("Recorded model responses. Reveal the offline check to verify this case.");
  $("audit-check").focus();
});
$("audit-check").addEventListener("click", () => {
  own.reveal = true;
  renderAudit();
  auditStatus("These execution results were collected separately for evaluation.");
  $("audit-reset").focus();
});
$("audit-reset").addEventListener("click", () => {
  Object.assign(own, {run: null, reveal: false});
  renderAudit();
  $("audit-run").focus();
  auditStatus("Ready to audit again.");
});

const m = auditData.metrics;
$("audit-study-caption").textContent = `${m.model.replace("Qwen/", "")} generated and audited ${m.candidates} programs across ${m.task_count} tasks. ${m.failed} failed offline checks.`;
$("audit-study-chart").replaceChildren(bar("Self-audit triage AUROC × 100", Math.round(100 * m.auroc.risk), 100, ""),
  bar("Direct self-review AUROC × 100", Math.round(100 * m.auroc.direct), 100, "muted-bar"));
$("audit-study-note").textContent = `Stable conflicts caught ${m.flagged_failed} of ${m.failed} failing programs. ${m.flagged - m.flagged_failed} passing programs were flagged. ${m.certified_conflicts} of ${m.conflict_probes} stable conflicts matched an offline disagreement. This small pilot does not show an overall ranking improvement over direct self-review.`;
window.addEventListener("live-ready", renderAudit);
selectAudit(0);
