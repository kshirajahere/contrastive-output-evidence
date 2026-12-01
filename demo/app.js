"use strict";

const $ = id => document.getElementById(id);
const data = JSON.parse($("demo-data").textContent);
const state = {example: data.cases[0], custom: null, replay: false, truth: false, primary: null, audit: null,
               live: null, busy: false};
const callLabel = index => `Call ${index === 0 ? "A" : "B"}`;
const known = entry => entry != null && Object.hasOwn(entry, "value");

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function same(a, b) {
  if (a === b) return true;
  if (typeof a === "number" && typeof b === "number") {
    return Math.abs(a - b) <= Math.max(1e-6, 1e-5 * Math.max(Math.abs(a), Math.abs(b)));
  }
  if (!a || !b || typeof a !== "object" || typeof b !== "object" || Array.isArray(a) !== Array.isArray(b)) return false;
  const keys = Object.keys(a);
  return keys.length === Object.keys(b).length && keys.every(k => Object.hasOwn(b, k) && same(a[k], b[k]));
}

function verdict(value) {
  return value === true ? "Changed" : value === false ? "Unchanged" : "Unsure";
}

function readout(index) {
  const c = state.example;
  if (state.replay) {
    const [a, b] = c.reviewers.map(model => model.returns[index]);
    const labels = c.reviewers.map(model => model.verdict[index]);
    const agreedLabel = labels[0] !== null && labels[0] === labels[1];
    const agree = known(a) && known(b) && same(a.value, b.value) && same(a.value, c.original_return) === same(b.value, c.original_return);
    const detail = agreedLabel
      ? `Both reviewers said ${verdict(labels[0]).toLowerCase()}.`
      : c.reviewers.map((model, i) => `${model.name} said ${verdict(labels[i]).toLowerCase()}`).join(" · ") + ".";
    return { badge: agree ? "Values agree" : "Hold for review", status: agree ? "agreed" : "review",
      detail: agreedLabel && !agree ? `${detail} The return predictions differ or are incomplete.` : detail, entries: [a, b] };
  }
  const first = state.primary?.calls[index].after;
  const check = state.audit?.calls[index];
  if (!check) {
    return { badge: state.primary ? "First pass" : "Awaiting evidence", status: "",
      detail: known(first) ? `${verdict(!same(first.value, c.original_return))} relative to the original return.` : "",
      entries: [first, null] };
  }
  const baselineMatches = known(check.before) && same(check.before.value, c.original_return);
  const afterMatches = known(first) && known(check.after) && same(first.value, check.after.value) &&
      same(first.value, c.original_return) === same(check.after.value, c.original_return);
  const baselineMessage = known(check.before) ? `Blind baseline ${JSON.stringify(check.before.value)} ${baselineMatches ? "matches" : "differs from"} your expectation.` : "The second pass could not reconstruct the baseline.";
  const outputMessage = afterMatches ? ` Both predict ${verdict(!same(first.value, c.original_return)).toLowerCase()} against your expectation.` : " The edited predictions are missing or disagree.";
  const branchMessage = check.reached === null ? "" : ` The cross-check predicts the original call ${check.reached ? "reached" : "skipped"} the edited line.`;
  return { badge: baselineMatches && afterMatches ? "Cross-check agrees" : "Hold for review",
    status: baselineMatches && afterMatches ? "agreed" : "review", detail: baselineMessage + outputMessage + branchMessage,
    entries: [first, check.after] };
}

function valueCell(label, entry, index) {
  const cell = element("div", "value");
  const value = known(entry) ? JSON.stringify(entry.value) : entry ? "Unsure" : "—";
  cell.append(element("span", "", label), element("code", "", value));
  if (!entry) cell.classList.add("pending");
  if (state.truth && known(entry) && label !== "Original return") {
    cell.classList.add(same(entry.value, state.example.actual[index]) ? "match" : "wrong");
  }
  return cell;
}

function showRows() {
  const c = state.example;
  const labels = state.replay || (!state.primary && c.reviewers && !state.live)
    ? c.reviewers.map(model => model.name) : ["First pass", "Blind cross-check"];
  $("review-context").textContent = state.replay ? "Recorded predictions" : state.primary ? `${state.primary.model} · fresh predictions` : "Both inputs share an original return";
  $("review-rows").replaceChildren(...c.calls.map((call, i) => {
    const row = element("article", "call");
    const header = element("div", "call-header");
    const result = readout(i);
    header.append(element("h3", "", callLabel(i)), element("span", `state ${result.status}`, result.badge));
    const args = [...call.args.map(x => JSON.stringify(x)), ...Object.entries(call.kwargs).map(([k, v]) => `${k}=${JSON.stringify(v)}`)];
    const displayCall = element("code", "call-input", `audited_function(${args.join(", ")})`);
    const track = element("div", "evidence-track");
    track.append(valueCell("Original return", {value: c.original_return}, i), ...result.entries.map((item, j) => valueCell(labels[j], item, i)));
    row.append(header, displayCall, track);
    if (result.detail) row.append(element("p", "diagnostic", result.detail));
    if (state.truth) {
      const truth = element("p", "truth", "Verified edited return ");
      truth.append(element("code", "", JSON.stringify(c.actual[i])), ` · ${verdict(c.changed[i])}`);
      row.append(truth);
    }
    return row;
  }));
  const started = state.replay || state.primary;
  $("replay").hidden = !c.reviewers || Boolean(started);
  $("live").hidden = !state.live || Boolean(started);
  $("live").className = c.reviewers ? "secondary" : "primary";
  $("audit").hidden = !state.primary || Boolean(state.audit);
  $("truth").hidden = !started || !c.actual || state.truth;
  $("download").hidden = !started;
  ["case-select", "edit-toggle", "live", "audit", "truth", "download", "replay", "apply-edit", "reset-review"].forEach(id => {
    $(id).disabled = state.busy;
  });
  $("reset-review").hidden = !started;
}

function showSource() {
  const c = state.example;
  const lines = c.before.split("\n");
  const window = lines.length > 20 && c.parent ? Math.min(lines.length, Math.max(c.line + 7, 14)) : lines.length;
  $("source-id").textContent = c.parent ? `${c.dataset} · ${c.parent} · Python` : "Your example · Python";
  $("line-tag").textContent = `Line ${c.line}`;
  const block = [];
  function add(number, sign, content, color) {
    const row = element("span", `code-line ${color}`);
    row.append(element("span", "gutter", `${number} ${sign}`), element("span", "", content));
    block.push(row);
  }
  lines.slice(0, window).forEach((line, index) => {
    const n = index + 1;
    if (n === c.line) {
      add(n, "−", line, "removed");
      add(n, "+", c.replacement, "added");
    } else add(n, " ", line, "");
  });
  if (window < lines.length) block.push(element("button", "text-button code-more", `Show ${lines.length - window} more lines`));
  $("diff").replaceChildren(...block);
  $("diff").querySelector(".code-more")?.addEventListener("click", event => {
    block.length = 0;
    lines.slice(window).forEach((line, i) => add(window + i + 1, " ", line, ""));
    event.currentTarget.replaceWith(...block);
    $("diff").parentElement.focus();
  });
}

function setStatus(message, error = false) {
  $("status").textContent = message;
  $("status").dataset.error = error;
}

function resetReview(example = state.example) {
  Object.assign(state, {example, replay: false, truth: false, primary: null, audit: null});
  showSource();
  showRows();
  setStatus(example.reviewers ? "Predict which call changes, then reveal the model evidence."
    : state.live ? "Start a live review of your edited case." : "Start the local live demo to review your own code.");
}

function edit(open) {
  $("editor").hidden = !open;
  $("edit-toggle").setAttribute("aria-expanded", String(open));
  if (!open) return;
  $("editor-error").textContent = "";
  const c = state.example;
  $("source-input").value = c.before;
  $("line-input").value = c.line;
  $("replacement-input").value = c.replacement;
  $("baseline-input").value = JSON.stringify(c.original_return);
  $("call-inputs").replaceChildren(...c.calls.map((call, i) => {
    const label = element("label", "", `${callLabel(i)} arguments (JSON)`);
    const input = element("input");
    Object.assign(input, {type: "text", spellcheck: false, id: `args-${i}`, value: JSON.stringify(call.kwargs && Object.keys(call.kwargs).length ? call : call.args)});
    label.append(input);
    return label;
  }));
  $("source-input").focus();
}

function parse(text, label) {
  try {
    return JSON.parse(text, (_, value) => {
      if (typeof value === "number" && (!Number.isFinite(value) || (Number.isInteger(value) && !Number.isSafeInteger(value)))) throw new Error();
      return value;
    });
  } catch {
    throw new Error(`${label} needs valid JSON and finite numbers within browser precision.`);
  }
}

function requestData() {
  const {before, line, replacement, calls} = state.example;
  return {before, line, replacement, calls};
}

async function runLive(phase) {
  state.busy = true;
  showRows();
  setStatus(phase === "first" ? `Asking ${state.live} to trace the edited function…` : `Asking ${state.live} to reconstruct both versions in a fresh session…`);
  try {
    const response = await fetch("/api/review", {method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({phase, sample: requestData()})});
    const result = await response.json();
    if (!response.ok) throw new Error(result.error);
    if (phase === "first") state.primary = result;
    else state.audit = result;
    setStatus(phase === "first" ? "The first pass is in. Cross-check the baseline in a fresh review." : "Cross-check complete. Review any conflicting or missing evidence.");
  } catch (error) {
    setStatus(responseError(error), true);
  } finally {
    state.busy = false;
    showRows();
    const next = !$("audit").hidden ? $("audit") : $("download");
    if (!next.hidden) next.focus();
  }
}

const responseError = error => error instanceof TypeError ? "The local reviewer is unavailable. Reopen the live demo or use saved replay." : error.message;

function bar(label, count, total, color, display = `${count}/${total}`) {
  const row = element("div", "chart-row");
  const name = element("div", "bar-label", label);
  name.append(element("span", "", display));
  const track = element("div", "meter");
  track.setAttribute("aria-hidden", "true");
  const fill = element("div", color);
  fill.style.setProperty("--fraction", `${100 * count / total}%`);
  track.append(fill);
  row.append(name, track);
  return row;
}

function showStudy() {
  const {gates, calls, models, qwen} = data.study;
  const verdicts = gates.direct_agreement;
  const values = gates.return_agreement;
  $("hosted-caption").textContent = `${models.join(" and ")} · ${calls} calls.`;
  $("hosted-chart").replaceChildren(bar("Agreed change verdict released", verdicts.committed, calls, "muted-bar"),
    bar("Agreed return value released", values.committed, calls, ""));
  $("hosted-note").textContent = `${values.rejected_agreeing_verdicts} calls had agreeing verdicts but different values. All ${values.committed} released values matched the saved execution results on this panel.`;
  $("qwen-chart").replaceChildren(...qwen.flatMap(panel => [element("h3", "", panel.label),
    bar("Standalone scoring", panel.standalone, panel.total, ""), bar("Both candidates displayed", panel.displayed, panel.total, "displayed-bar")]));
}

function showPage() {
  const active = ["#lab", "#results"].includes(location.hash) ? location.hash : "#self";
  ["self", "lab", "results"].forEach(id => { $(id).hidden = `#${id}` !== active; });
  document.querySelectorAll("nav a").forEach(link => {
    if (link.hash === active) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  });
}

$("case-select").replaceChildren(...data.cases.map((example, i) => {
  const option = element("option", "", example.title);
  option.value = String(i);
  return option;
}));
$("case-select").addEventListener("change", event => {
  edit(false);
  const selected = event.target.value;
  resetReview(selected === "custom" ? state.custom : data.cases[Number(selected)]);
});
$("edit-toggle").addEventListener("click", () => edit($("editor").hidden));
$("cancel-edit").addEventListener("click", () => { edit(false); $("edit-toggle").focus(); });
$("apply-edit").addEventListener("click", () => {
  try {
    const before = $("source-input").value.trimEnd();
    const line = Number($("line-input").value);
    const replacement = $("replacement-input").value;
    if (!/^def audited_function\(/m.test(before)) throw new Error("Name the function audited_function.");
    if (!Number.isInteger(line) || line < 1 || line > before.split("\n").length || !replacement.trim() || replacement === before.split("\n")[line - 1]) {
      throw new Error("Choose a valid line and enter a different replacement.");
    }
    const calls = [0, 1].map(i => {
      const input = parse($(`args-${i}`).value, `${callLabel(i)} arguments`);
      if (Array.isArray(input)) return {args: input, kwargs: {}};
      if (input && Array.isArray(input.args) && input.kwargs && typeof input.kwargs === "object" && !Array.isArray(input.kwargs)) return {args: input.args, kwargs: input.kwargs};
      throw new Error(`${callLabel(i)} needs an argument array or an object with args and kwargs.`);
    });
    const original_return = parse($("baseline-input").value, "Original return");
    if (!state.custom) {
      const option = element("option", "", "Your edited case");
      option.value = "custom";
      $("case-select").append(option);
    }
    state.custom = {before, line, replacement, calls, original_return, title: "Your edited case"};
    $("case-select").value = "custom";
    edit(false);
    resetReview(state.custom);
    $("edit-toggle").focus();
  } catch (error) {
    $("editor-error").textContent = error.message;
  }
});
$("replay").addEventListener("click", () => {
  state.replay = true;
  showRows();
  setStatus("Compare the change verdicts with the concrete predictions.");
  $("truth").focus();
});
$("truth").addEventListener("click", () => {
  state.truth = true;
  showRows();
  setStatus(state.example.note);
  $("download").focus();
});
$("live").addEventListener("click", () => runLive("first"));
$("audit").addEventListener("click", () => runLive("audit"));
$("reset-review").addEventListener("click", () => { resetReview(); ($("replay").hidden ? $("live") : $("replay")).focus(); });
$("download").addEventListener("click", () => {
  const report = {mode: state.replay ? "recorded responses" : "live review", sample: {...requestData(), original_return: state.example.original_return},
    evidence: [readout(0), readout(1)], recorded_responses: state.replay ? state.example.reviewers : undefined,
    first_pass: state.primary, cross_check: state.audit,
    verified_edited_returns: state.truth ? state.example.actual : undefined};
  const url = URL.createObjectURL(new Blob([JSON.stringify(report, null, 2)], {type: "application/json"}));
  const link = element("a");
  Object.assign(link, {href: url, download: "coe-review.json"});
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
});
window.addEventListener("hashchange", showPage);
showPage();
showStudy();
resetReview();

if (location.hostname === "127.0.0.1") {
  fetch("/api/status").then(response => response.json()).then(result => {
    if (!result.live) return;
    state.live = result.model;
    $("mode").textContent = "Local model ready";
    $("mode").dataset.live = "true";
    showRows();
    window.dispatchEvent(new Event("live-ready"));
  }).catch(() => {});
}
