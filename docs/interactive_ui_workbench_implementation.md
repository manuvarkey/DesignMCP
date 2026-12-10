# Interactive UI Workbench — Implementation Guide

This document describes how to add a **generic, schema-driven local web UI** to `design-suite`. Instead of hand-coding a form for each engineering module, the workbench reads your existing plugin registry, auto-generates input forms from each tool's Pydantic v2 `input_schema`, executes `tool.execute()`, and displays the rendered Jinja2 HTML report side-by-side.

## Core Design Goals

1. **Zero Per-Module UI Code:** Any new module registered via `@register_tool` automatically appears in the workbench with a working form and report viewer.
2. **Offline-First & Zero Frontend Build Step:** Uses FastAPI + Jinja2 + plain vanilla JavaScript/CSS (no Node.js, npm, React build pipeline, or external CDN required).
3. **Optional Dependency Isolation:** Kept strictly inside `src/design_suite/ui/` under an optional `[ui]` extra in `pyproject.toml` so headless CLI, worker, and MCP execution remain lightweight.
4. **First-Class `Quantity` & `refs` Support:** Renders `{"value", "unit"}` fields as compact inline rows and provides a simple key-value editor for implementation-independent `refs`.
5. **Print-to-PDF Without WeasyPrint:** Isolates the Jinja2 report in an `<iframe>` and provides a browser **Print / Save PDF** button while WeasyPrint remains deferred.

---

## 1. Repository Layout Additions

Add the `ui/` subpackage alongside your existing `core/`, `reporting/`, and `modules/` folders:

```text
design-suite/
├── pyproject.toml
├── src/design_suite/
│   ├── core/                     # Existing framework (untouched)
│   ├── reporting/                # Existing Jinja2 HTMLReportRenderer (untouched)
│   ├── modules/
│   │   └── lightning_risk/
│   │       └── example_input.json # Optional sample payload for "Load Example"
│   └── ui/
│       ├── __init__.py
│       ├── app.py                # FastAPI app & JSON API endpoints
│       ├── static/
│       │   ├── workbench.css     # Split-pane layout & inline Quantity styles
│       │   └── workbench.js      # Recursive JSON Schema form renderer + API client
│       └── templates/
│           └── workbench.html    # App shell: Sidebar | Form Pane | Report Pane
└── tests/
    └── test_ui_api.py            # FastAPI TestClient smoke & validation tests
```

---

## 2. Dependencies (`pyproject.toml`)

Keep UI dependencies optional so headless environments do not install web server packages:

```toml
[project.optional-dependencies]
ui = [
    "fastapi>=0.115.0",
    "uvicorn[standard]>=0.32.0",
]
```

Install locally with:

```bash
pip install -e ".[ui]"
```

---

## 3. Backend Implementation (`src/design_suite/ui/app.py`)

Expose five minimal endpoints wrapping your existing registry and `HTMLReportRenderer`:

| Method | Endpoint | Purpose |
| :--- | :--- | :--- |
| `GET` | `/` | Renders `workbench.html` with the list of registered tools. |
| `GET` | `/api/tools` | Returns metadata (`name`, `version`, `discipline`) for all tools. |
| `GET` | `/api/schema/{tool_name}` | Returns `input_schema.model_json_schema()`, metadata, and whether an example fixture exists. |
| `GET` | `/api/example/{tool_name}` | Returns `modules/<tool_name>/example_input.json` (if available). |
| `POST` | `/api/run/{tool_name}` | Runs `tool.execute(payload)` and renders HTML via `HTMLReportRenderer`. |

### Starter Code (`ui/app.py`)

```python
from __future__ import annotations

import inspect
import json
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import ValidationError

from design_suite.core.registry import get_tool, list_tools
from design_suite.reporting.html_renderer import HTMLReportRenderer

UI_DIR = Path(__file__).parent

app = FastAPI(title="Design Suite Workbench")
app.mount("/static", StaticFiles(directory=UI_DIR / "static"), name="static")
templates = Jinja2Templates(directory=UI_DIR / "templates")
renderer = HTMLReportRenderer()


def _example_path(tool: Any) -> Path | None:
    module_file = Path(inspect.getfile(tool.__class__))
    candidate = module_file.parent / "example_input.json"
    return candidate if candidate.is_file() else None


def _get_tool_or_404(tool_name: str) -> Any:
    tool = get_tool(tool_name)
    if tool is None:
        raise HTTPException(status_code=404, detail=f"Unknown tool: {tool_name}")
    return tool


@app.get("/", response_class=HTMLResponse)
def index(request: Request) -> HTMLResponse:
    tools = list_tools()
    return templates.TemplateResponse(
        "workbench.html",
        {"request": request, "tools": tools},
    )


@app.get("/api/tools")
def api_list_tools() -> list[dict[str, Any]]:
    return [
        {
            "name": t.name,
            "version": getattr(t, "version", "0.1.0"),
            "discipline": getattr(t, "discipline", "general"),
            "standard_code": getattr(t, "standard_code", None),
        }
        for t in list_tools()
    ]


@app.get("/api/schema/{tool_name}")
def api_tool_schema(tool_name: str) -> dict[str, Any]:
    tool = _get_tool_or_404(tool_name)
    return {
        "name": tool.name,
        "version": getattr(tool, "version", "0.1.0"),
        "discipline": getattr(tool, "discipline", "general"),
        "has_example": _example_path(tool) is not None,
        "schema": tool.input_schema.model_json_schema(),
    }


@app.get("/api/example/{tool_name}")
def api_tool_example(tool_name: str) -> dict[str, Any]:
    tool = _get_tool_or_404(tool_name)
    path = _example_path(tool)
    if path is None:
        raise HTTPException(status_code=404, detail=f"No example input for: {tool_name}")
    return json.loads(path.read_text(encoding="utf-8"))


@app.post("/api/run/{tool_name}")
def api_run_tool(tool_name: str, payload: dict[str, Any]) -> dict[str, Any]:
    tool = _get_tool_or_404(tool_name)
    try:
        envelope = tool.execute(payload)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors()) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    # Adapt call signature if your HTMLReportRenderer accepts (envelope, tool=tool)
    html_report = renderer.render(envelope, tool=tool)
    return {
        "status": envelope.get("status", "unknown"),
        "result": envelope,
        "html": html_report,
    }
```

> **Note:** Adjust `get_tool`, `list_tools`, and `renderer.render(...)` imports/signatures to match your exact `core/registry.py` and `reporting/html_renderer.py`.

---

## 4. CLI Entry Point (`core/runner.py`)

Add a `ui` subcommand to your existing CLI so launching the workbench is a single command:

```bash
design-suite ui --host 127.0.0.1 --port 8000 --reload
```

Inside the subcommand handler, import `uvicorn` lazily so headless CLI commands still work when `[ui]` is not installed:

```python
def cmd_ui(host: str = "127.0.0.1", port: int = 8000, reload: bool = False) -> None:
    try:
        import uvicorn
    except ImportError as exc:
        raise SystemExit("UI dependencies not installed. Run: pip install -e '.[ui]'") from exc

    uvicorn.run("design_suite.ui.app:app", host=host, port=port, reload=reload)
```

---

## 5. Frontend Design (`workbench.html`, `workbench.js`, `workbench.css`)

### 5.1 Split-Pane Layout (`workbench.html`)

Use a three-region desktop layout:

```text
┌──────────────┬───────────────────────────┬───────────────────────────────┐
│ Tools        │ Inputs: lightning_risk    │ Report       [PASS]           │
│              │ [Load Example] [Upload]   │ [Print/PDF] [HTML] [JSON]     │
│ > lightning  │ [Download JSON] [Raw {}]  │                               │
│   _risk      ├───────────────────────────┤ ┌───────────────────────────┐ │
│              │ ▸ References (refs)       │ │                           │ │
│              │                           │ │   <iframe srcdoc="...">   │ │
│              │ Length (L)                │ │   (Isolated Jinja2 HTML   │ │
│              │ [ 40.0        ] [ m     ] │ │    calculation sheet)     │ │
│              │                           │ │                           │ │
│              │ Width (W)                 │ │                           │ │
│              │ [ 25.0        ] [ m     ] │ │                           │ │
│              │                           │ │                           │ │
│              │ Incoming Lines    [+ Add] │ │                           │ │
│              │   #1 ...       [Remove]   │ │                           │ │
│              ├───────────────────────────┤ └───────────────────────────┘ │
│              │ [    Run Calculation    ] │                               │
└──────────────┴───────────────────────────┴───────────────────────────────┘
```

### 5.2 Recursive Schema Renderer Rules (`workbench.js`)

Resolve `$ref` pointers against `schema.$defs` and map each JSON Schema node to a native HTML control:

1. **Inline `Quantity` Widget (Special Case):**
   * Detect when a property references `#/$defs/Quantity` (or is an object with exact required keys `["value", "unit"]`).
   * Render a **single horizontal flex row**: `<input type="number" step="any" data-qty="value">` + `<input type="text" data-qty="unit" placeholder="m">`.
   * If a field includes unit hints (e.g., via Pydantic `Field(json_schema_extra={"units": ["m", "mm", "ft"]})`), render a `<select>` dropdown instead of a free-text unit box.
2. **Optional / Nullable (`anyOf` with `{"type": "null"}`):**
   * Unwrap the non-null branch and mark the field optional (omit or send `null` when left empty).
3. **Enums (`enum`):**
   * Render a `<select>` dropdown populated with the allowed values.
4. **Primitives:**
   * `number` / `integer` → `<input type="number" step="any">` (or `step="1"` for integers).
   * `boolean` → `<input type="checkbox">`.
   * `string` → `<input type="text">`.
5. **Nested Objects (`type: "object"`):**
   * Render inside a collapsible `<fieldset><legend>...</legend></fieldset>` and recurse over `properties`.
6. **Dynamic Arrays (`type: "array"`):**
   * Render a list container with an **+ Add Item** button and a **Remove** button on each entry (essential for modules with variable numbers of incoming lines, zones, or circuits).

### 5.3 Implementation-Independent `refs` Editor

Place a collapsed `<details>` panel titled **References (`refs`)** above the tool inputs:
* Users can click **+ Add Ref** to enter arbitrary `key` / `value` pairs (e.g., `building_id`: `BLDG-01`, `project`: `Hospital Block A`).
* On submit, build the standard envelope:
  ```json
  {
    "refs": { "building_id": "BLDG-01" },
    "inputs": { "...collected from form..." }
  }
  ```

### 5.4 Report Pane & Utility Actions

* **CSS Isolation:** Assign the returned HTML string to `document.getElementById("report-frame").srcdoc = data.html`. Use `sandbox="allow-same-origin allow-modals"` so report styling never leaks into the workbench while still permitting `print()`.
* **Print / Save as PDF:**
  ```javascript
  document.getElementById("btn-print").addEventListener("click", () => {
    const frame = document.getElementById("report-frame");
    frame.contentWindow.focus();
    frame.contentWindow.print();
  });
  ```
* **Download HTML / Output JSON:** Create a `Blob` URL from the last API response (`data.html` or `JSON.stringify(data.result, null, 2)`) and trigger a download named `<tool_name>_report.html` / `<tool_name>_result.json`.
* **Save / Load Input JSON:** Export the current form payload (`{refs, inputs}`) to a `.json` file, and allow uploading a saved `.json` file to repopulate every input control and dynamic array.
* **Raw JSON Mode Toggle:** Provide a toggle between the visual form and a `<textarea>` holding the live `{refs, inputs}` JSON for quick copy-pasting or bulk edits.
* **Validation Error Display:** When `POST /api/run/{tool_name}` returns HTTP `422`, display each Pydantic error (`loc.join(" → "): msg`) in a dismissible error banner at the top of the form pane and highlight the matching field.
* **Keyboard Shortcut:** Bind `Ctrl+Enter` / `Cmd+Enter` to submit the active tool.

---

## 6. Optional: Unit Dropdown Hints in Pydantic Models

Without changing `core/units.py`, any module can optionally expose suggested units in its schema for better dropdown UX while still accepting any dimensionally compatible `pint` unit in raw JSON:

```python
from pydantic import Field
from design_suite.core.units import Quantity

length: Quantity = Field(
    default=Quantity(value=40.0, unit="m"),
    description="Structure length L",
    json_schema_extra={"units": ["m", "mm", "ft"]},
)
```

---

## 7. Implementation Checklist & Verification

1. Add `[project.optional-dependencies] ui` to `pyproject.toml` and install it.
2. Create `src/design_suite/ui/app.py`, `templates/workbench.html`, `static/workbench.js`, and `static/workbench.css`.
3. Add an `example_input.json` fixture inside `src/design_suite/modules/lightning_risk/` (copied from one of your passing spreadsheet test cases).
4. Wire the lazy-imported `design-suite ui` subcommand in `core/runner.py`.
5. Add `tests/test_ui_api.py` using `fastapi.testclient.TestClient` to verify:
   * `GET /` returns `200` and lists registered tools.
   * `GET /api/schema/lightning_risk` returns a valid JSON Schema containing `Quantity`.
   * `GET /api/example/lightning_risk` returns the sample payload.
   * `POST /api/run/lightning_risk` with the example payload returns `200`, the expected `status`, structured `result`, and non-empty rendered `html`.
   * `POST /api/run/lightning_risk` with an invalid unit (e.g., `"kg"` for length) returns `422` with structured validation errors.
6. Run `design-suite ui`, open `http://127.0.0.1:8000`, click **Load Example** → **Run Calculation**, verify mixed-unit inputs (e.g., switching `m` to `ft`), and test **Print / Save PDF**.