import {action, createSchemaForm, fieldName, isRecord, node} from "./schema-form.js";

const byId = id => document.getElementById(id);
const controls = Object.fromEntries([
  "load-example", "upload-input", "save-input", "toggle-raw", "file-input",
  "input-form", "input-body", "input-notice", "visual-form", "schema-fields",
  "references", "reference-rows", "add-reference", "raw-editor", "raw-json",
  "errors", "error-list", "dismiss-errors", "run-calculation",
  "print-report", "save-html", "save-result", "report-frame", "preview-empty",
  "preview-message", "tool-meta", "input-heading", "result-status",
].map(id => [id, byId(id)]));

const tools = [...document.querySelectorAll("[data-tool]")];
const drafts = new Map();
let active;
let selection = 0;

function toolURL(operation, name) {
  return `/api/${operation}/${encodeURIComponent(name)}`;
}

async function requestJSON(url, options) {
  const response = await fetch(url, options);
  const data = await response.json();
  if (response.ok) return data;
  const detail = Array.isArray(data.detail) ? data.detail : [{msg: data.detail ?? "Request failed."}];
  throw Object.assign(new Error(detail[0]?.msg ?? "Request failed."), {detail, result: data.result});
}

function validateEnvelope(value) {
  if (!isRecord(value) || !isRecord(value.inputs) || ("refs" in value && !isRecord(value.refs))) {
    throw new Error("Expected a JSON object with an inputs object and optional refs object.");
  }
  return value;
}

function rowsFromRefs(refs) {
  return Object.entries(refs ?? {}).map(([key, value]) => ({
    key, json: typeof value !== "string",
    text: typeof value === "string" ? value : JSON.stringify(value),
  }));
}

function getRequest(draft) {
  if (draft.raw) {
    validateEnvelope(JSON.parse(draft.rawText));
    return draft.rawText;
  }

  for (const control of controls["schema-fields"].querySelectorAll("input, textarea")) {
    if (control.validity.customError) {
      const path = JSON.parse(control.closest("[data-path]")?.dataset.path ?? "[]");
      throw Object.assign(new Error(control.validationMessage), {detail: [{loc: path, msg: control.validationMessage}]});
    }
  }
  const refs = new Map();
  for (const row of draft.refs) {
    if (!row.key.trim()) throw new Error("Enter a key for each reference.");
    if (refs.has(row.key)) throw new Error(`Reference key "${row.key}" is repeated.`);
    try {
      refs.set(row.key, row.json ? JSON.parse(row.text) : row.text);
    } catch {
      throw Object.assign(new Error("Enter a valid JSON value for this reference."), {
        detail: [{loc: ["refs", row.key], msg: "Enter a valid JSON value for this reference."}],
      });
    }
  }
  return JSON.stringify({...draft.payload, refs: Object.fromEntries(refs)}, null, 2);
}

function clearErrors() {
  controls.errors.hidden = true;
  for (const element of controls["input-form"].querySelectorAll(".field-invalid, [aria-invalid]")) {
    element.classList.remove("field-invalid");
    element.removeAttribute("aria-invalid");
  }
}

function markPath(path) {
  const fields = [...controls["input-form"].querySelectorAll("[data-path]")];
  for (let size = path.length; size > 1; size -= 1) {
    const key = JSON.stringify(path.slice(0, size));
    const matches = fields.filter(element => element.dataset.path === key && !element.hidden);
    if (!matches.length) continue;
    for (const element of matches) {
      element.classList.add("field-invalid");
      element.setAttribute("aria-invalid", "true");
      for (let ancestor = element.parentElement; ancestor; ancestor = ancestor.parentElement) {
        if (ancestor.tagName === "DETAILS") ancestor.open = true;
      }
    }
    break;
  }
}

function showErrors(error) {
  clearErrors();
  const items = error.detail ?? [{msg: error.message}];
  controls["error-list"].replaceChildren();
  for (const {loc = [], msg} of items) {
    const path = loc.map(String).join(" › ");
    controls["error-list"].append(node("li", {text: path ? `${path} — ${msg}` : msg}));
    if (active?.raw) controls["raw-json"].setAttribute("aria-invalid", "true");
    else markPath(loc);
  }
  controls.errors.hidden = false;
  controls["input-body"].scrollTop = 0;
}

function showResult(draft) {
  const response = draft?.output;
  const html = response?.html;
  const status = controls["result-status"];
  const frame = controls["report-frame"];
  const previous = response && draft.revision !== draft.resultRevision;
  status.hidden = !response;
  status.dataset.status = response?.status ?? "";
  const calculated = response?.status === "pass" && !response.result.checks.length;
  status.textContent = response ? (previous ? "Previous run" : calculated ? "Calculated" : fieldName(response.status)) : "";
  if (frame.srcdoc !== (html ?? "")) {
    controls["print-report"].disabled = true;
    frame.srcdoc = html ?? "";
  }
  frame.hidden = !html;
  controls["preview-empty"].hidden = Boolean(html);
  controls["preview-message"].textContent = draft?.pending
    ? "Running calculation…"
    : response?.status === "error"
      ? "Resolve the input errors and run the calculation again."
      : "Run a calculation to preview its report.";
  controls["save-html"].disabled = !html;
  controls["save-result"].disabled = !response?.result;
  if (!html) controls["print-report"].disabled = true;
}

function updateToolbar() {
  controls["load-example"].disabled = !active?.metadata.has_example || active.loadingExample;
  controls["upload-input"].disabled = !active;
  controls["save-input"].disabled = !active;
  controls["toggle-raw"].disabled = !active;
  controls["run-calculation"].disabled = !active || active.pending;
  controls["run-calculation"].textContent = active?.pending ? "Calculating…" : "Run calculation";
}

function changed(draft) {
  draft.revision += 1;
  clearErrors();
  showResult(draft);
}

function renderReferences() {
  const draft = active;
  const parent = controls["reference-rows"];
  parent.replaceChildren();
  for (const [index, reference] of draft.refs.entries()) {
    const row = node("div", {className: "reference-row"});
    const key = node("input");
    key.placeholder = "Reference key";
    key.value = reference.key;
    key.setAttribute("aria-label", `Reference ${index + 1} key`);
    key.addEventListener("input", () => {
      reference.key = key.value;
      row.dataset.path = JSON.stringify(["refs", reference.key]);
      changed(draft);
    });
    row.dataset.path = JSON.stringify(["refs", reference.key]);

    const valueEditor = node("div", {className: "reference-value"});
    const value = node(reference.json ? "textarea" : "input");
    value.placeholder = reference.json ? "JSON value" : "Value";
    value.value = reference.text;
    value.setAttribute("aria-label", `Reference ${index + 1} value`);
    value.addEventListener("input", () => {
      reference.text = value.value;
      changed(draft);
    });
    const modeLabel = node("label");
    const mode = node("input");
    mode.type = "checkbox";
    mode.checked = reference.json;
    mode.addEventListener("change", () => {
      reference.json = mode.checked;
      if (mode.checked) reference.text = JSON.stringify(reference.text);
      else {
        try {
          const parsed = JSON.parse(reference.text);
          if (typeof parsed === "string") reference.text = parsed;
        } catch {
          // Keep the text available when leaving an unfinished JSON value.
        }
      }
      changed(draft);
      renderReferences();
    });
    modeLabel.append(mode, " JSON value");
    valueEditor.append(value, modeLabel);
    const remove = action("Remove", () => {
      draft.refs.splice(index, 1);
      changed(draft);
      renderReferences();
    });
    row.append(key, valueEditor, remove);
    parent.append(row);
  }
}

function renderEditor() {
  clearErrors();
  controls["input-form"].hidden = !active;
  updateToolbar();
  if (!active) {
    showResult();
    return;
  }
  const draft = active;
  const {name, standard_code, version} = draft.metadata;
  controls["input-heading"].textContent = fieldName(name);
  controls["tool-meta"].textContent = `${standard_code} · Tool ${version}`;
  controls["input-notice"].textContent = "";
  controls["raw-editor"].hidden = !draft.raw;
  controls["visual-form"].hidden = draft.raw;
  controls["toggle-raw"].setAttribute("aria-pressed", String(draft.raw));
  controls["toggle-raw"].textContent = draft.raw ? "Form view" : "Raw JSON";
  if (draft.raw) {
    controls["raw-json"].value = draft.rawText;
  } else {
    controls["schema-fields"].replaceChildren(createSchemaForm(
      draft.metadata.schema, () => draft.payload.inputs, inputs => {
        draft.payload.inputs = inputs;
        changed(draft);
      },
    ));
    renderReferences();
    controls.references.open = false;
  }
  showResult(draft);
}

async function selectTool(button) {
  const name = button.dataset.tool;
  const token = ++selection;
  for (const tool of tools) tool.setAttribute("aria-pressed", String(tool === button));
  active = undefined;
  controls["input-heading"].textContent = fieldName(name);
  controls["tool-meta"].textContent = "";
  controls["input-notice"].textContent = "Loading tool…";
  renderEditor();
  try {
    if (!drafts.has(name)) {
      const metadata = await requestJSON(toolURL("schema", name));
      drafts.set(name, {metadata, payload: {inputs: {}}, refs: [], raw: false, revision: 0});
    }
    if (token !== selection) return;
    active = drafts.get(name);
    renderEditor();
  } catch (error) {
    if (token !== selection) return;
    controls["input-notice"].textContent = "";
    showErrors(error);
  }
}

function applyInput(draft, source) {
  draft.payload = validateEnvelope(JSON.parse(source));
  draft.refs = rowsFromRefs(draft.payload.refs);
  draft.rawText = source;
  changed(draft);
  renderEditor();
}

function download(filename, contents, mime) {
  const objectURL = URL.createObjectURL(new Blob([contents], {type: mime}));
  const link = node("a");
  link.href = objectURL;
  link.download = filename;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(objectURL), 1000);
}

controls["load-example"].addEventListener("click", async () => {
  const draft = active;
  const revision = draft.revision;
  draft.loadingExample = true;
  updateToolbar();
  try {
    const sample = await requestJSON(toolURL("example", draft.metadata.name));
    if (active === draft && draft.revision === revision) applyInput(draft, JSON.stringify(sample, null, 2));
  } catch (error) {
    if (active === draft) showErrors(error);
  } finally {
    draft.loadingExample = false;
    if (active === draft) updateToolbar();
  }
});

controls["upload-input"].addEventListener("click", () => controls["file-input"].click());
controls["file-input"].addEventListener("change", async event => {
  const file = event.target.files[0];
  const draft = active;
  const revision = draft?.revision;
  event.target.value = "";
  if (!file || !draft) return;
  try {
    const source = await file.text();
    if (active === draft && draft.revision === revision) applyInput(draft, source);
  } catch (error) {
    if (active === draft) showErrors(error);
  }
});

controls["save-input"].addEventListener("click", () => {
  try {
    download(`${active.metadata.name}_input.json`, getRequest(active), "application/json");
  } catch (error) {
    showErrors(error);
  }
});

controls["toggle-raw"].addEventListener("click", () => {
  try {
    const source = getRequest(active);
    if (active.raw) {
      active.payload = JSON.parse(source);
      active.refs = rowsFromRefs(active.payload.refs);
    } else active.rawText = source;
    active.raw = !active.raw;
    renderEditor();
    if (active.raw) controls["raw-json"].focus();
  } catch (error) {
    showErrors(error);
  }
});

controls["raw-json"].addEventListener("input", event => {
  active.rawText = event.target.value;
  changed(active);
});

controls["add-reference"].addEventListener("click", () => {
  active.refs.push({key: "", text: "", json: false});
  changed(active);
  renderReferences();
  controls["reference-rows"].lastElementChild?.querySelector("input")?.focus();
});

controls["dismiss-errors"].addEventListener("click", clearErrors);

controls["input-form"].addEventListener("submit", async event => {
  event.preventDefault();
  const draft = active;
  if (!draft || draft.pending) return;
  let payload;
  try {
    payload = getRequest(draft);
  } catch (error) {
    showErrors(error);
    return;
  }
  const revision = draft.revision;
  draft.pending = true;
  clearErrors();
  updateToolbar();
  showResult(draft);
  try {
    draft.output = await requestJSON(toolURL("run", draft.metadata.name), {
      method: "POST", headers: {"Content-Type": "application/json"}, body: payload,
    });
    draft.resultRevision = revision;
  } catch (error) {
    if (error.result) {
      draft.output = {status: "error", result: error.result};
      draft.resultRevision = revision;
    }
    if (active === draft && draft.revision === revision) showErrors(error);
  } finally {
    draft.pending = false;
    if (active === draft) {
      updateToolbar();
      showResult(draft);
    }
  }
});

document.addEventListener("keydown", event => {
  if (event.key === "Enter" && (event.ctrlKey || event.metaKey) && active) {
    event.preventDefault();
    controls["input-form"].requestSubmit();
  }
});

controls["report-frame"].addEventListener("load", () => {
  controls["print-report"].disabled = !active?.output?.html || controls["report-frame"].hidden;
});
controls["print-report"].addEventListener("click", () => {
  const frame = controls["report-frame"].contentWindow;
  frame.focus();
  frame.print();
});
controls["save-html"].addEventListener("click", () =>
  download(`${active.metadata.name}_report.html`, active.output.html, "text/html"),
);
controls["save-result"].addEventListener("click", () =>
  download(`${active.metadata.name}_result.json`, JSON.stringify(active.output.result, null, 2), "application/json"),
);

for (const tool of tools) tool.addEventListener("click", () => selectTool(tool));
if (tools.length) selectTool(tools[0]);
