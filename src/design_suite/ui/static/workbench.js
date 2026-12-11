import {action, createSchemaForm, fieldName, isRecord, node, uniqueId} from "./schema-form.js";

const $ = id => document.getElementById(id);
const uid = uniqueId;
const json = value => JSON.stringify(value, null, 2);
const choice = (value, label) => Object.assign(node("option", {text: label}), {value});
const statusLabels = {
  pass: "Calculated", warning: "Warning", fail: "Check failed", error: "Input or calculation error",
  stale: "Stale", unrun: "Unrun", invalid: "Needs input",
};
const kinds = {
  room_geometry: "Room geometry", luminaire: "Luminaire specification",
  outdoor_condition: "Outdoor design condition", pipe_criteria: "Pipe criteria",
};
const metadataCache = new Map();
const makeProject = () => ({
  format_version: 1, id: uid(), name: "Untitled project", headings: [], sheets: [], shared: [], selections: [],
});
const emptyScope = () => ({sheet_ids: [], heading_ids: [], include_ungrouped: false});
let project = makeProject();
let revision = 0;
let savedRevision = 0;
let fileHandle;
let fileName;
let active;
let report;
let selectionToken = 0;
let statusTimer;
let statuses = Object.create(null);
let checked = new Set();
let reportScope = emptyScope();
let running = false;
let loadingExample = false;

async function request(url, body, html = false) {
  const response = await fetch(url, body === undefined ? undefined : {
    method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body),
  });
  if (response.ok) return html ? response.text() : response.json();
  const {detail} = await response.json().catch(() => ({}));
  const items = Array.isArray(detail) ? detail : [{msg: detail ?? "The workbench request failed."}];
  throw Object.assign(new Error(items[0]?.msg), {detail: items});
}

function projectRequest(operation, body = project, html = false) {
  return request("/api/project/" + operation, body, html);
}

function toolRequest(operation, tool) {
  return request("/api/" + operation + "/" + encodeURIComponent(tool));
}

const convert = (quantity, unit) => request("/api/convert", {quantity, unit});
const tell = message => { $("project-message").textContent = message; };

function download(name, content, type) {
  const url = URL.createObjectURL(new Blob([content], {type}));
  const link = Object.assign(node("a"), {href: url, download: name});
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function filename(name) {
  return name.trim().replace(/[<>:"/\\|?*\x00-\x1f]/g, "_").replace(/[. ]+$/, "") || "design-project";
}

function fileStatus() {
  $("project-file-status").textContent = [fileName ?? "New project",
    revision !== savedRevision ? "Unsaved changes" : fileName ? "Saved" : ""].filter(Boolean).join(" · ");
}

function changed({inputs = false, tree = true} = {}) {
  revision += 1;
  if (report?.project) {
    report.previous = true;
    renderReport();
  }
  fileStatus();
  if (inputs || statusTimer) scheduleStatus();
  if (tree) renderTree();
}

function scheduleStatus() {
  clearTimeout(statusTimer);
  const current = project;
  const version = revision;
  statusTimer = setTimeout(async () => {
    try {
      const result = await projectRequest("status", current);
      if (current !== project || version !== revision) return;
      const showSavedErrors = active?.sheet.latest && statuses[active.sheet.id] !== "error" && result[active.sheet.id] === "error";
      statuses = Object.assign(Object.create(null), result);
      renderTree();
      renderReport();
      if (showSavedErrors) showErrors(active.sheet.latest.result.errors);
    } catch (error) {
      if (current === project && version === revision) tell(error.message);
    } finally {
      if (current === project && version === revision) statusTimer = undefined;
    }
  }, 220);
}

function maySwitch() {
  return revision === savedRevision || window.confirm("Leave this project with unsaved changes?");
}

function replaceProject(value, handle, name) {
  clearTimeout(statusTimer);
  project = value;
  fileHandle = handle;
  fileName = name;
  revision = savedRevision = 0;
  selectionToken += 1;
  active = report = undefined;
  statuses = Object.create(null);
  checked = new Set();
  reportScope = emptyScope();
  $("project-name").value = project.name;
  tell("");
  fileStatus();
  renderTree();
  renderEditor();
  scheduleStatus();
  if (project.sheets.length) selectSheet(project.sheets[0]);
}

async function openFile(file, handle) {
  const current = project;
  const version = revision;
  const value = JSON.parse((await file.text()).replace(/^\uFEFF/, ""));
  const validated = await projectRequest("validate", value);
  if (current === project && (version === revision || maySwitch())) replaceProject(validated, handle, file.name);
}

const pickerTypes = [{description: "DesignMCP project", accept: {"application/json": [".json"]}}];

async function saveProject(saveAs) {
  const current = project;
  const version = revision;
  const content = json(current) + "\n";
  const suggestedName = filename(current.name) + ".designmcp.json";
  let handle = saveAs ? undefined : fileHandle;
  $("project-save").disabled = $("project-save-as").disabled = true;
  try {
    if (!handle && window.showSaveFilePicker) {
      try {
        handle = await window.showSaveFilePicker({suggestedName, types: pickerTypes});
      } catch (error) {
        if (error.name === "AbortError") return;
        if (!["SecurityError", "NotSupportedError"].includes(error.name)) throw error;
      }
    }
    if (handle) {
      const stream = await handle.createWritable();
      await stream.write(content);
      await stream.close();
    } else download(suggestedName, content, "application/json");
    if (current !== project) return;
    fileHandle = handle;
    fileName = handle?.name ?? suggestedName;
    savedRevision = version;
    fileStatus();
    tell(handle ? "" : "Project file downloaded.");
  } catch (error) {
    if (current === project) tell(error.message);
  } finally {
    $("project-save").disabled = $("project-save-as").disabled = false;
  }
}

const inputName = (id, fallback = "") => $(id).value.trim() || fallback;
const currentHeading = sheet => sheet.heading_id ?? null;

function fillSelect(control, records, blank, selected) {
  control.replaceChildren(choice("", blank), ...records.map(record => choice(record.id, record.name)));
  control.value = records.some(record => record.id === selected) ? selected : "";
}

function statusOf(sheet) {
  return statuses[sheet.id] ?? (sheet.latest ? "stale" : "unrun");
}

function renderTree() {
  const tree = $("project-tree");
  const focusKey = document.activeElement?.dataset.focusKey;
  tree.replaceChildren();
  for (const [index, heading] of [null, ...project.headings].entries()) {
    const group = node("section", {className: "sheet-group"});
    const title = node("div", {className: "project-section-heading"});
    title.append(node("h3", {text: heading?.name ?? "Ungrouped"}));
    if (heading) {
      const controls = node("div", {className: "heading-controls"});
      for (const [offset, icon, label] of [[-1, "↑", "Move heading up"], [1, "↓", "Move heading down"]]) {
        const position = index - 1;
        const other = position + offset;
        const move = action(icon, () => {
          [project.headings[position], project.headings[other]] = [project.headings[other], project.headings[position]];
          changed();
        });
        move.disabled = other < 0 || other >= project.headings.length;
        move.title = label;
        move.setAttribute("aria-label", label);
        move.dataset.focusKey = heading.id + label;
        controls.append(move);
      }
      const edit = action("Edit", () => editHeading(heading));
      edit.setAttribute("aria-label", "Edit " + heading.name);
      controls.append(edit);
      title.append(controls);
    }
    group.append(title);
    const sheets = project.sheets.filter(sheet => currentHeading(sheet) === (heading?.id ?? null));
    if (!sheets.length) group.append(node("p", {className: "sidebar-note", text: "No sheets"}));
    for (const sheet of sheets) {
      const row = node("div", {className: "sheet-row"});
      const check = Object.assign(node("input"), {type: "checkbox", checked: checked.has(sheet.id)});
      check.setAttribute("aria-label", "Select " + sheet.name);
      check.dataset.focusKey = "check-" + sheet.id;
      check.onchange = () => {
        if (check.checked) checked.add(sheet.id);
        else checked.delete(sheet.id);
        updateActions();
      };
      const button = action(sheet.name, () => selectSheet(sheet));
      button.classList.add("sheet-link");
      button.dataset.focusKey = "sheet-" + sheet.id;
      if (active?.sheet === sheet) button.setAttribute("aria-current", "true");
      const state = node("small", {text: statusLabels[statusOf(sheet)]});
      state.dataset.status = statusOf(sheet);
      button.append(state);
      row.append(check, button);
      group.append(row);
    }
    tree.append(group);
  }
  if (focusKey) [...tree.querySelectorAll("[data-focus-key]")].find(item => item.dataset.focusKey === focusKey)?.focus();
  updateActions();
}

function updateActions() {
  $("load-example").disabled = loadingExample || Boolean(active && !active.metadata?.has_example);
  $("load-example").textContent = loadingExample ? "Loading example…" : "Load example";
  $("load-example").title = active ? "Replace this sheet’s inputs with the calculator example" : "Start a sheet from an example";
  $("run-selected").disabled = running || !checked.size;
  $("run-selected").textContent = running ? "Calculating…" : "Run selected";
  $("run-calculation").disabled = running || !active;
  $("run-calculation").textContent = running ? "Calculating…" : "Run calculation";
  $("report-open").disabled = !project.sheets.length;
}

function editHeading(heading) {
  const dialog = $("heading-dialog");
  $("heading-name").value = heading?.name ?? "";
  $("heading-remove").hidden = !heading;
  $("heading-remove").onclick = () => {
    if (!window.confirm("Remove this heading and move its sheets to Ungrouped?")) return;
    project.headings = project.headings.filter(item => item !== heading);
    for (const sheet of project.sheets.filter(item => currentHeading(item) === heading.id)) sheet.heading_id = null;
    for (const scope of [...project.selections, reportScope]) scope.heading_ids = scope.heading_ids.filter(id => id !== heading.id);
    dialog.close();
    changed();
  };
  $("heading-form").onsubmit = event => {
    event.preventDefault();
    const name = inputName("heading-name");
    if (!name) return;
    if (heading) heading.name = name;
    else project.headings.push({id: uid(), name});
    dialog.close();
    changed();
  };
  dialog.showModal();
  $("heading-name").focus();
}

async function loadExample() {
  if (!active) {
    editSheet(undefined, "example");
    return;
  }
  const draft = active;
  if (loadingExample || !draft.metadata?.has_example) return;
  const {sheet, editCount} = draft;
  loadingExample = true;
  updateActions();
  try {
    const input = await toolRequest("example", sheet.tool);
    if (active !== draft || draft.editCount !== editCount) return;
    draft.payload = input;
    sheet.draft = json(input);
    sheet.references_draft = null;
    sheet.links = [];
    recordEdit(sheet);
    renderEditor();
  } catch (error) {
    if (active === draft) tell(error.message);
  } finally {
    loadingExample = false;
    updateActions();
  }
}

function editSheet(sheet, startWith = "blank") {
  const calculator = $("sheet-tool");
  const name = $("sheet-name");
  const dialog = $("sheet-dialog");
  const apply = $("sheet-apply");
  $("sheet-dialog-title").textContent = sheet ? "Sheet settings" : "New design sheet";
  $("sheet-dialog-message").textContent = "";
  apply.textContent = sheet ? "Save sheet" : "Create sheet";
  calculator.disabled = Boolean(sheet);
  calculator.querySelector("[data-unknown]")?.remove();
  if (sheet && ![...calculator.options].some(item => item.value === sheet.tool)) {
    const item = choice(sheet.tool, fieldName(sheet.tool) + " (unavailable)");
    item.dataset.unknown = "";
    calculator.append(item);
  }
  calculator.value = sheet?.tool ?? calculator.options[0]?.value;
  name.value = sheet?.name ?? fieldName(calculator.value);
  fillSelect($("sheet-heading"), project.headings, "Ungrouped", sheet ? sheet.heading_id : active?.sheet.heading_id);
  fillSelect($("sheet-condition"), project.shared.filter(record => record.kind === "outdoor_condition"),
    "Unassigned", sheet?.condition_id);
  $("sheet-condition-row").hidden = calculator.value !== "room_cooling_load";
  $("sheet-start-row").hidden = Boolean(sheet);
  $("sheet-start").value = startWith;
  $("sheet-import").hidden = true;
  $("sheet-import").value = "";
  $("sheet-duplicate").hidden = $("sheet-remove").hidden = !sheet;
  calculator.onchange = () => {
    name.value = fieldName(calculator.value);
    $("sheet-condition-row").hidden = calculator.value !== "room_cooling_load";
  };
  $("sheet-duplicate").onclick = () => {
    const copy = {...structuredClone(sheet), id: uid(), name: sheet.name.slice(0, 193) + " (copy)", latest: null};
    project.sheets.push(copy);
    dialog.close();
    changed({inputs: true});
    selectSheet(copy);
  };
  $("sheet-remove").onclick = () => {
    if (!window.confirm("Remove this design sheet from the project?")) return;
    project.sheets = project.sheets.filter(item => item !== sheet);
    for (const scope of [...project.selections, reportScope]) scope.sheet_ids = scope.sheet_ids.filter(id => id !== sheet.id);
    checked.delete(sheet.id);
    if (active?.sheet === sheet) {
      active = report = undefined;
      selectionToken += 1;
      renderEditor();
    }
    dialog.close();
    changed();
  };
  $("sheet-dialog-form").onsubmit = async event => {
    event.preventDefault();
    const sheetName = inputName("sheet-name");
    if (!sheetName) return;
    const tool = calculator.value;
    const details = {
      name: sheetName, heading_id: $("sheet-heading").value || null,
      condition_id: tool === "room_cooling_load" ? $("sheet-condition").value || null : null,
    };
    const start = $("sheet-start").value;
    const current = project;
    apply.disabled = true;
    try {
      let target = sheet;
      if (target) Object.assign(target, details);
      else {
        let draft = json({inputs: {}});
        if (start === "example") draft = json(await toolRequest("example", tool));
        if (start === "import") {
          const file = $("sheet-import").files[0];
          if (!file) throw new Error("Choose a calculation request JSON file.");
          draft = (await file.text()).replace(/^\uFEFF/, "");
          parseRequest(draft);
        }
        if (!dialog.open || current !== project) return;
        target = {id: uid(), tool, ...details, draft, references_draft: null, links: [], latest: null};
        project.sheets.push(target);
      }
      dialog.close();
      changed({inputs: true});
      selectSheet(target);
    } catch (error) {
      $("sheet-dialog-message").textContent = error.message;
    } finally {
      apply.disabled = false;
    }
  };
  dialog.showModal();
}

function parseRequest(text) {
  const data = JSON.parse(text);
  if (!isRecord(data) || !isRecord(data.inputs)) throw new Error("Enter request JSON with an inputs object.");
  return data;
}

async function selectSheet(sheet) {
  const token = ++selectionToken;
  active = report = undefined;
  renderEditor();
  let metadata;
  try {
    if (!metadataCache.has(sheet.tool)) metadataCache.set(sheet.tool, await toolRequest("schema", sheet.tool));
    metadata = metadataCache.get(sheet.tool);
  } catch (error) {
    if (token === selectionToken) tell(error.message);
  }
  if (token !== selectionToken) return;
  let payload;
  try { payload = parseRequest(sheet.draft); } catch { /* Preserve the raw draft. */ }
  active = {sheet, metadata, payload, raw: !payload || !metadata, editCount: 0};
  report = {sheet, html: ""};
  renderEditor();
  renderTree();
  await previewSheet(report);
}

async function previewSheet(preview) {
  const {sheet} = preview;
  if (!sheet.latest || sheet.latest.result.status === "error" || !active?.metadata) return;
  try {
    const html = await projectRequest("sheet-report", {project, sheet_ids: [sheet.id]}, true);
    if (report === preview) {
      report.html = html;
      renderReport();
    }
  } catch (error) {
    if (report === preview) tell(error.message);
  }
}

function findPath(path) {
  const fields = [...$("input-form").querySelectorAll("[data-path]")];
  for (let size = path.length; size > 0; size -= 1) {
    const key = JSON.stringify(path.slice(0, size));
    const matches = fields.filter(item => item.dataset.path === key && !item.closest("[hidden]"));
    if (matches.length) return matches.at(-1);
  }
  return null;
}

function clearErrors() {
  $("errors").hidden = true;
  for (const item of $("input-form").querySelectorAll(".field-invalid")) {
    item.classList.remove("field-invalid");
    item.removeAttribute("aria-invalid");
  }
}

function showErrors(issues) {
  clearErrors();
  const list = $("error-list");
  list.replaceChildren();
  for (const {path = [], message} of issues) {
    const label = path.length ? path.map(part => typeof part === "number" ? part + 1 : fieldName(part)).join(" › ") + " — " : "";
    const li = node("li");
    const field = active?.raw ? $("raw-json") : findPath(path);
    if (field) {
      field.classList.add("field-invalid");
      field.setAttribute("aria-invalid", "true");
      li.append(action(label + message, () => {
        for (let ancestor = field; ancestor; ancestor = ancestor.parentElement) {
          if (ancestor.tagName === "DETAILS") ancestor.open = true;
        }
        const focus = field.matches("input, select, textarea") ? field :
          [...field.querySelectorAll("input, select, textarea, summary")].find(item => !item.closest("[hidden]"));
        (focus ?? field).scrollIntoView({block: "nearest"});
        focus?.focus({preventScroll: true});
      }));
    } else li.textContent = label + message;
    list.append(li);
  }
  $("errors").hidden = false;
  $("input-body").scrollTop = 0;
}

function recordEdit(sheet) {
  if (active?.sheet === sheet) active.editCount += 1;
  if (sheet.latest) statuses[sheet.id] = "stale";
  clearErrors();
  changed({inputs: true, tree: false});
  renderReport();
}

function sourceAt(draft, path) {
  const input = path.slice(1);
  const pattern = input.map(part => typeof part === "number" ? "*" : part);
  const mapping = draft.metadata.shared_fields.find(rule => json(rule.path) === json(pattern));
  if (!mapping) return;
  const link = draft.sheet.links.find(item => json(item.path) === json(input));
  const record = link && project.shared.find(item => item.id === link.record_id && item.kind === mapping.kind);
  return {input, mapping, link, value: record?.values[mapping.field]};
}

function renderSource(draft, path, refresh) {
  const sourceInfo = sourceAt(draft, path);
  if (!sourceInfo) return;
  const {input, mapping, link, value} = sourceInfo;
  const records = project.shared.filter(record => record.kind === mapping.kind);
  if (!link && !records.length) return;
  const source = node("div", {className: "source-controls"});
  const select = node("select");
  fillSelect(select, records, "Local input", link?.record_id);
  if (link && !records.some(record => record.id === link.record_id)) {
    select.append(choice(link.record_id, "Missing shared source"));
    select.value = link.record_id;
  }
  select.setAttribute("aria-label", "Shared source for " + fieldName(mapping.field));
  select.onchange = () => {
    if (link) draft.sheet.links.splice(draft.sheet.links.indexOf(link), 1);
    if (select.value) draft.sheet.links.push({path: input, record_id: select.value, override: false});
    recordEdit(draft.sheet);
    refresh();
  };
  source.append(select);
  if (link) {
    const label = link.override ? "Using local override" : value == null ? "Shared value unavailable" :
      isRecord(value) ? String(value.value) + " " + value.unit : String(value);
    source.append(node("span", {className: "quiet", text: label}));
    source.append(action(link.override ? "Use shared value" : "Override locally", () => {
      link.override = !link.override;
      recordEdit(draft.sheet);
      refresh();
    }));
  }
  return {element: source, linked: link && !link.override};
}

function remapRows(draft, path, oldIndices) {
  const prefix = path.slice(1);
  draft.sheet.links = draft.sheet.links.flatMap(link => {
    if (link.path.length <= prefix.length || !prefix.every((part, index) => link.path[index] === part)) return [link];
    return oldIndices.flatMap((oldIndex, nextIndex) => {
      if (oldIndex !== link.path[prefix.length]) return [];
      const newPath = [...link.path];
      newPath[prefix.length] = nextIndex;
      return [{...link, path: newPath}];
    });
  });
}

function renderEditor() {
  clearErrors();
  const draft = active;
  $("input-form").hidden = !draft;
  $("sheet-settings").disabled = $("save-input").disabled = !draft;
  $("toggle-raw").disabled = !draft?.metadata;
  $("input-heading").textContent = draft?.sheet.name ?? "Calculation inputs";
  $("tool-meta").textContent = draft?.metadata ? [
    fieldName(draft.sheet.tool), draft.metadata.standard_code, "Tool " + draft.metadata.version,
  ].join(" · ") : "";
  $("input-notice").textContent = !draft ? "Create or select a design sheet." :
    draft.raw && draft.sheet.links.length ? "This draft contains local inputs. Shared sources are applied when you run or download the request." : "";
  if (draft) {
    $("raw-editor").hidden = !draft.raw;
    $("visual-form").hidden = draft.raw;
    $("toggle-raw").setAttribute("aria-pressed", String(draft.raw));
    $("toggle-raw").textContent = draft.raw ? "Form view" : "Raw JSON";
    if (draft.raw) $("raw-json").value = draft.sheet.draft;
    else {
      $("reference-json").value = draft.sheet.references_draft ?? json(draft.payload.refs ?? {});
      $("schema-fields").replaceChildren(createSchemaForm(draft.metadata.schema, () => draft.payload.inputs, inputs => {
        draft.payload.inputs = inputs;
        draft.sheet.draft = json(draft.payload);
        recordEdit(draft.sheet);
      }, {
        presentation: draft.metadata.presentation, convert,
        renderSource: (path, refresh) => renderSource(draft, path, refresh),
        remapRows: (path, indices) => remapRows(draft, path, indices),
        clearSources: path => {
          const prefix = path.slice(1);
          draft.sheet.links = draft.sheet.links.filter(link => !prefix.every((part, index) => link.path[index] === part));
        },
        hasSharedValue: path => {
          const source = sourceAt(draft, path);
          return source?.value != null && !source.link.override;
        },
      }));
    }
  }
  updateActions();
  renderReport();
  if (draft?.sheet.latest?.result.status === "error" && statuses[draft.sheet.id] === "error") {
    showErrors(draft.sheet.latest.result.errors);
  }
}

function renderReport() {
  const frame = $("report-frame");
  const html = report?.html ?? "";
  if (frame.srcdoc !== html) {
    $("print-report").disabled = true;
    frame.srcdoc = html;
  }
  frame.hidden = !html;
  frame.title = report?.project ? "Project report" : "Calculation report";
  $("preview-empty").hidden = Boolean(html);
  $("preview-message").textContent = running ? "Running calculations…" : "Run a calculation to preview its report.";
  $("report-heading").textContent = report?.project ? "Project report" : "Report";
  $("save-html").disabled = !html;
  $("save-result").disabled = !report?.sheet?.latest;
  const status = report?.project ? (report.previous ? "stale" : null) : report?.sheet && statusOf(report.sheet);
  $("result-status").hidden = !status || status === "unrun";
  $("result-status").dataset.status = status ?? "";
  $("result-status").textContent = report?.previous ? "Previous preview" : statusLabels[status] ?? "";
}

async function runSheets(ids) {
  if (running || !ids.length) return;
  const current = project;
  const version = revision;
  running = true;
  updateActions();
  renderReport();
  tell("");
  try {
    const outputs = await projectRequest("run", {project: current, sheet_ids: ids});
    if (current !== project) return;
    for (const sheet of project.sheets) {
      if (!Object.hasOwn(outputs, sheet.id)) continue;
      const output = outputs[sheet.id];
      sheet.latest = output.latest;
      statuses[sheet.id] = revision === version ? output.status : "stale";
    }
    const sheet = active?.sheet;
    const output = sheet && Object.hasOwn(outputs, sheet.id) && outputs[sheet.id];
    if (output) {
      report = {sheet, html: ""};
      clearErrors();
      if (statuses[sheet.id] === "error") showErrors(output.latest.result.errors);
    }
    changed({inputs: true});
    const count = Object.keys(outputs).length;
    tell("Finished " + count + (count === 1 ? " calculation." : " calculations."));
    if (output) await previewSheet(report);
  } catch (error) {
    if (current === project) tell(error.message);
  } finally {
    running = false;
    updateActions();
    renderReport();
  }
}

function groupCheckbox(label, selected, change) {
  const wrapper = node("label", {className: "checkbox-label"});
  const input = Object.assign(node("input"), {type: "checkbox", checked: selected});
  input.onchange = () => change(input.checked);
  wrapper.append(input, label);
  return wrapper;
}

function renderReportScope() {
  const target = $("report-scope");
  target.replaceChildren();
  const toggle = (list, id, include) => include ? [...list, id] : list.filter(item => item !== id);
  for (const heading of [null, ...project.headings]) {
    const id = heading?.id ?? null;
    const sheets = project.sheets.filter(sheet => currentHeading(sheet) === id);
    if (!sheets.length) continue;
    const group = node("div", {className: "scope-group"});
    const included = id ? reportScope.heading_ids.includes(id) : reportScope.include_ungrouped;
    group.append(groupCheckbox(heading?.name ?? "Ungrouped", included, selected => {
      if (id) reportScope.heading_ids = toggle(reportScope.heading_ids, id, selected);
      else reportScope.include_ungrouped = selected;
      renderReportScope();
    }));
    for (const sheet of sheets) {
      const label = groupCheckbox(sheet.name, included || reportScope.sheet_ids.includes(sheet.id), selected => {
        reportScope.sheet_ids = toggle(reportScope.sheet_ids, sheet.id, selected);
      });
      label.querySelector("input").disabled = included;
      group.append(label);
    }
    target.append(group);
  }
  fillSelect($("report-preset"), project.selections, "Choose a selection", $("report-preset").value);
}

function bindReportDialog() {
  const dialog = $("report-dialog");
  const message = $("report-dialog-message");
  $("report-open").onclick = () => {
    if (!reportScope.sheet_ids.length && !reportScope.heading_ids.length && !reportScope.include_ungrouped) {
      reportScope.sheet_ids = [...checked];
      if (!checked.size) {
        reportScope.include_ungrouped = true;
        reportScope.heading_ids = project.headings.map(heading => heading.id);
      }
    }
    message.textContent = "";
    renderReportScope();
    dialog.showModal();
  };
  $("report-save").onclick = () => {
    const name = inputName("report-name");
    if (!name) { message.textContent = "Enter a name for this selection."; return; }
    const selection = {id: uid(), name, ...structuredClone(reportScope)};
    project.selections.push(selection);
    changed();
    $("report-name").value = "";
    renderReportScope();
    $("report-preset").value = selection.id;
    message.textContent = "Selection saved in the project.";
  };
  $("report-load").onclick = () => {
    const saved = project.selections.find(item => item.id === $("report-preset").value);
    if (!saved) return;
    const {sheet_ids, heading_ids, include_ungrouped} = structuredClone(saved);
    reportScope = {sheet_ids, heading_ids, include_ungrouped};
    renderReportScope();
  };
  $("report-delete").onclick = () => {
    if (!$("report-preset").value) return;
    project.selections = project.selections.filter(item => item.id !== $("report-preset").value);
    changed();
    renderReportScope();
  };
  $("report-form").onsubmit = async event => {
    event.preventDefault();
    const included = project.sheets.some(sheet => reportScope.sheet_ids.includes(sheet.id)
      || reportScope.heading_ids.includes(sheet.heading_id) || (currentHeading(sheet) === null && reportScope.include_ungrouped));
    if (!included) { message.textContent = "Select at least one sheet."; return; }
    const version = revision;
    const submit = event.submitter;
    submit.disabled = true;
    try {
      const html = await projectRequest("report", {project, ...reportScope}, true);
      if (!dialog.open) return;
      report = {project: true, html, previous: version !== revision};
      dialog.close();
      renderReport();
    } catch (error) {
      message.textContent = error.message;
    } finally {
      submit.disabled = false;
    }
  };
}

function bindSharedDialog() {
  let draft;
  let schemas;
  let dirty = false;
  const recordSelect = $("shared-record");
  const kindSelect = $("shared-kind");
  const target = $("shared-fields");
  const message = $("shared-message");
  const dialog = $("shared-dialog");

  function renderFields() {
    const schema = schemas[draft.kind];
    target.replaceChildren(createSchemaForm(schema, () => draft.values, values => {
      draft.values = values;
      dirty = true;
    }, {convert, presentation: Object.fromEntries(Object.keys(schema.properties).map(key => [key, {open: true}]))}));
  }

  function load(record) {
    draft = record ? structuredClone(record) : {id: uid(), name: "", kind: "room_geometry", values: {}};
    dirty = false;
    message.textContent = "";
    fillSelect(recordSelect, project.shared, "New record", record?.id);
    $("shared-name").value = draft.name;
    kindSelect.value = draft.kind;
    kindSelect.disabled = Boolean(record);
    $("shared-remove").disabled = !record;
    const sheets = project.sheets.filter(sheet => sheet.links.some(link => link.record_id === draft.id)
      || sheet.condition_id === draft.id);
    $("shared-usage").textContent = sheets.length ? "Used by " + sheets.map(sheet => sheet.name).join(", ") : "No sheets use this record.";
    renderFields();
  }

  function leaveRecord() {
    return !dirty || window.confirm("Discard changes to this shared record?");
  }

  $("shared-open").onclick = async () => {
    try {
      schemas ??= await request("/api/project/shared-schemas");
    } catch (error) {
      tell(error.message);
      return;
    }
    kindSelect.replaceChildren(...Object.keys(schemas).map(kind => choice(kind, kinds[kind])));
    load(project.shared[0]);
    if (!dialog.open) dialog.showModal();
  };
  recordSelect.onchange = () => {
    if (leaveRecord()) load(project.shared.find(record => record.id === recordSelect.value));
    else recordSelect.value = project.shared.some(record => record.id === draft.id) ? draft.id : "";
  };
  $("shared-new").onclick = () => { if (leaveRecord()) load(); };
  $("shared-name").oninput = event => { draft.name = event.target.value; dirty = true; };
  kindSelect.onchange = () => {
    draft.kind = kindSelect.value;
    draft.values = {};
    dirty = true;
    renderFields();
  };
  dialog.addEventListener("cancel", event => { if (!leaveRecord()) event.preventDefault(); });
  dialog.querySelector("[data-close]").onclick = () => { if (leaveRecord()) dialog.close(); };
  $("shared-remove").onclick = () => {
    if (!window.confirm("Remove this shared record? Linked sheets will show a missing source.")) return;
    project.shared = project.shared.filter(record => record.id !== draft.id);
    changed({inputs: true});
    load(project.shared[0]);
    renderEditor();
  };
  $("shared-form").onsubmit = async event => {
    event.preventDefault();
    draft.name = draft.name.trim();
    if (!draft.name) { message.textContent = "Enter a record name."; return; }
    const current = project;
    const record = structuredClone(draft);
    const serializedDraft = json(draft);
    const shared = project.shared.some(item => item.id === record.id)
      ? project.shared.map(item => item.id === record.id ? record : item) : [...project.shared, record];
    const submit = event.submitter;
    submit.disabled = true;
    try {
      await projectRequest("validate", {...project, shared});
      if (current !== project || !dialog.open || serializedDraft !== json(draft)) return;
      project.shared = shared;
      changed({inputs: true});
      load(record);
      renderEditor();
    } catch (error) {
      message.textContent = (error.detail ?? [{msg: error.message}]).map(item => {
        const path = item.loc?.slice(3).map(String).join(" › ");
        return (path ? path + " — " : "") + item.msg;
      }).join(" ");
    } finally {
      submit.disabled = false;
    }
  };
}

$("project-name").onchange = () => {
  $("project-name").value = inputName("project-name", project.name);
  if ($("project-name").value !== project.name) {
    project.name = $("project-name").value;
    changed();
  }
};
$("project-new").onclick = () => { if (maySwitch()) replaceProject(makeProject()); };
$("project-open").onclick = async () => {
  if (!maySwitch()) return;
  if (!window.showOpenFilePicker) { $("project-file").click(); return; }
  try {
    const [handle] = await window.showOpenFilePicker({types: pickerTypes});
    await openFile(await handle.getFile(), handle);
  } catch (error) {
    if (["SecurityError", "NotSupportedError"].includes(error.name)) $("project-file").click();
    else if (error.name !== "AbortError") tell(error.message);
  }
};
$("project-file").onchange = async event => {
  const file = event.target.files[0];
  event.target.value = "";
  if (file) try { await openFile(file); } catch (error) { tell(error.message); }
};
$("project-save").onclick = () => saveProject(false);
$("project-save-as").onclick = () => saveProject(true);
window.addEventListener("beforeunload", event => {
  if (revision === savedRevision) return;
  event.preventDefault();
  event.returnValue = "";
});
$("heading-add").onclick = () => editHeading();
$("sheet-new").onclick = () => editSheet();
$("load-example").onclick = loadExample;
$("sheet-settings").onclick = () => editSheet(active?.sheet);
$("sheet-start").onchange = event => { $("sheet-import").hidden = event.target.value !== "import"; };
for (const button of document.querySelectorAll("[data-close]")) button.onclick = () => $(button.dataset.close).close();
$("reference-json").oninput = event => {
  active.sheet.references_draft = event.target.value;
  recordEdit(active.sheet);
};
$("raw-json").oninput = event => {
  active.sheet.draft = event.target.value;
  recordEdit(active.sheet);
};
$("dismiss-errors").onclick = clearErrors;

function requestText(sheet) {
  if (sheet.references_draft == null) return sheet.draft;
  const payload = parseRequest(sheet.draft);
  payload.refs = JSON.parse(sheet.references_draft);
  if (!isRecord(payload.refs)) throw new Error("Enter a JSON object for references.");
  return json(payload);
}

$("toggle-raw").onclick = () => {
  try {
    if (active.raw) active.payload = parseRequest(active.sheet.draft);
    else {
      active.sheet.draft = requestText(active.sheet);
      active.sheet.references_draft = null;
    }
    active.raw = !active.raw;
    renderEditor();
    if (active.raw) $("raw-json").focus();
  } catch (error) { showErrors([{path: active.raw ? [] : ["refs"], message: error.message}]); }
};
$("save-input").onclick = async () => {
  const {sheet} = active;
  try {
    const content = sheet.links.length ? json(await projectRequest("effective-request", {project, sheet_ids: [sheet.id]}))
      : requestText(sheet);
    download(filename(sheet.name) + ".json", content, "application/json");
  } catch (error) {
    if (active?.sheet === sheet) showErrors(error.detail?.map(item => ({path: item.loc, message: item.msg}))
      ?? [{path: ["refs"], message: error.message}]);
  }
};
$("input-form").onsubmit = event => {
  event.preventDefault();
  if (active) runSheets([active.sheet.id]);
};
$("run-selected").onclick = () => runSheets([...checked]);
document.addEventListener("keydown", event => {
  if (event.key === "Enter" && (event.ctrlKey || event.metaKey) && active && !document.querySelector("dialog[open]")) {
    event.preventDefault();
    $("input-form").requestSubmit();
  }
});
$("report-frame").onload = () => { $("print-report").disabled = !report?.html; };
$("print-report").onclick = () => {
  const frame = $("report-frame").contentWindow;
  frame.focus();
  frame.print();
};
$("save-html").onclick = () => download(filename(report.project ? project.name : report.sheet.name) + ".html", report.html, "text/html");
$("save-result").onclick = () => download(filename(report.sheet.name) + ".result.json", json(report.sheet.latest.result), "application/json");

bindSharedDialog();
bindReportDialog();
fileStatus();
renderTree();
renderEditor();
