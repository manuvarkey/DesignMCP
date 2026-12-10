# Modular Engineering Design Suite — Implementation Plan

This document outlines the architecture and phased implementation plan for a standardized, modular Python engineering calculation suite.

## Core Design Decisions
1. **Standardized Lifecycle:** Every calculation tool inherits from a common `BaseDesignTool` base class with a strict **JSON-in / JSON-out** contract backed by **Pydantic v2**.
2. **Explicit Units (`pint`):** All physical quantities use a lightweight `{"value": <float>, "unit": "<str>"}` structure backed internally by `pint` for dimensionality validation and automatic unit conversion.
3. **Implementation-Independent Traceability:** Tools remain completely agnostic to upstream systems (IFC, PDFs, SQLite, etc.). An optional opaque `refs` dictionary on the input is echoed verbatim in the output JSON and rendered in reports for external reference.
4. **Immediate HTML Reporting (Jinja2):** Human-readable HTML calculation sheets are built in Phase 1 using **Jinja2** templates (with a generic `base_report.html` and optional module-specific overrides).
5. **Deferred PDF Export:** PDF generation via **WeasyPrint** is deferred to a future phase behind a clean renderer interface, avoiding heavy system dependencies (Cairo/Pango) during initial development.

---

## 1. Repository Layout

```text
design-suite/
├── pyproject.toml
├── src/design_suite/
│   ├── core/
│   │   ├── units.py             # Quantity({"value", "unit"}) Pydantic type + shared Pint registry
│   │   ├── schemas.py           # Standard OutputEnvelope, CheckResult, CalcStep, Refs passthrough
│   │   ├── base.py              # BaseDesignTool[TIn, TOut] ABC + execute() lifecycle
│   │   ├── registry.py          # @register_tool decorator + auto-discovery
│   │   └── runner.py            # Single-item & batch execution + stdin/stdout CLI entry point
│   ├── reporting/
│   │   ├── html_renderer.py     # Jinja2 HTML report renderer (implemented in Phase 1)
│   │   ├── pdf_renderer.py      # Deferred WeasyPrint PDF hook (NotImplementedError stub)
│   │   └── templates/
│   │       └── base_report.html # Generic engineering calculation sheet template
│   └── modules/
│       └── lightning_risk/      # Initial module (IEC 62305-2 / IS/IEC 62305-2)
│           ├── __init__.py
│           ├── schemas.py       # LightningRiskInput, LightningRiskOutput
│           ├── tables.py        # Standard lookup tables (Cd, Ce, rt, rp, hz, etc.)
│           ├── tool.py          # LightningRiskTool(BaseDesignTool)
│           └── templates/
│               └── report.html  # Optional module-specific HTML report extending base_report.html
└── tests/
    ├── test_core_units.py
    ├── test_core_base.py
    ├── test_html_reporting.py
    └── modules/
        └── test_lightning_risk.py  # Verified against spreadsheet golden test cases
```

---

## 2. Phase 1: Core Framework & HTML Reporting

### 2.1 Lightweight Unit-Value Structure (`core/units.py`)
Use a single shared `pint.UnitRegistry()` and a Pydantic v2 `Quantity` model so every module gets automatic unit parsing, dimensionality checks, and conversion:

```python
from pydantic import BaseModel, field_validator
import pint

ureg = pint.UnitRegistry()

class Quantity(BaseModel):
    value: float
    unit: str

    @field_validator("unit")
    @classmethod
    def validate_unit(cls, v: str) -> str:
        ureg.Unit(v)  # Fails fast on unknown unit strings
        return v

    def to_pint(self) -> pint.Quantity:
        return self.value * ureg(self.unit)

    def to(self, target_unit: str) -> float:
        return float(self.to_pint().to(target_unit).magnitude)
```

* **Dimensionality Validator:** Provide a reusable helper (e.g., `require_dimension("[length]")`) so a length field accepts `"m"`, `"mm"`, or `"ft"` while rejecting incompatible units like `"kg"` at validation time.

### 2.2 Implementation-Independent Traceability (`core/schemas.py`)
Accept an optional opaque `refs: dict[str, Any] = {}` at the top level of the input JSON and echo it verbatim in the output envelope:

* **Input:**
  ```json
  {
    "refs": { "building_id": "BLDG-01", "source_id": "any-external-id" },
    "inputs": { "...": "..." }
  }
  ```
* **Output:** Echoes `"refs": { "building_id": "BLDG-01", "source_id": "any-external-id" }` unchanged.

### 2.3 Standard Base Class & Output Envelope (`core/base.py`, `core/schemas.py`)
Every calculation module inherits from `BaseDesignTool[TIn, TOut]` and implements:
* `calculate(self, data: TIn) -> TOut` (required)
* `check_domain_rules(self, data: TIn) -> None` (optional pre-flight engineering checks)

The base class `execute(raw_json)` handles:
1. Parsing JSON and extracting `refs`.
2. Validating `inputs` against `input_schema` (Pydantic + `pint` checks).
3. Executing `check_domain_rules()` and `calculate()`.
4. Wrapping results into a fixed **Output Envelope**:
   * `status`: `"pass" | "fail" | "warning" | "error"`
   * `metadata`: `tool_name`, `tool_version`, `standard_code`, `timestamp`, `input_hash` (SHA-256 of inputs)
   * `refs`: echoed verbatim from input
   * `checks`: structured compliance checks (`{rule, actual, limit, unit, passed}`)
   * `steps`: intermediate calculation audit trail (`{label, formula, value, unit}`)
   * `warnings` / `errors`: machine-readable engineering messages
   * `results`: typed `OutputModel`

### 2.4 Jinja2 HTML Reporting (`reporting/html_renderer.py`)
Implement reporting via **composition** (separate from `BaseDesignTool`) so calculation modules remain lightweight:
* **`HTMLReportRenderer`:** Takes any standard `OutputEnvelope` JSON (or dict) and renders a clean, self-contained HTML calculation sheet (embedded CSS, print-ready layout).
* **`base_report.html`:** Renders a standard engineering report out of the box for *any* module:
  * Header with tool name, version, standard code, timestamp, and `refs` table.
  * Status banner (`PASS` / `FAIL` / `WARNING`).
  * Compliance Checks table (`checks`).
  * Summary Results table (`results`).
  * Detailed Calculation Steps / Audit Trail (`steps`).
  * Warnings and Errors section.
* **Module Overrides:** Any module can optionally provide its own `templates/report.html` extending `base_report.html` for custom layouts or tables.

### 2.5 Plugin Registry & CLI Runner (`core/registry.py`, `core/runner.py`)
* `@register_tool` decorator registers modules by name (e.g., `lightning_risk`) for automatic discovery.
* Support **batch execution** with partial-failure isolation (if item #14 fails validation or a code check, all other items still complete).
* Expose a standard CLI interface:
  * `design-suite list` — list available modules.
  * `design-suite schema <tool_name>` — print input/output JSON Schema.
  * `design-suite run <tool_name> --input in.json --output out.json --html report.html` (also supports `stdin`/`stdout` JSON piping).

---

## 3. Phase 2: Initial Module — Lightning Protection Risk Assessment

Once the reference spreadsheet is provided, port it in four structured steps:

1. **Spreadsheet Audit & Decomposition:**
   * Extract all user inputs (structure dimensions $L, W, H$ as `Quantity`, flash density $N_g$, location/environmental factors, incoming lines, loss factors, protection measures).
   * Extract all constant lookup tables ($C_d, C_e, C_t, P_B, P_{SPD}, r_t, r_p, h_z, L_f, L_o$, etc.) into clean Python Enums/dictionaries in `tables.py`.
   * Map the full calculation chain (collection areas $A_d, A_m, A_l, A_i$ $\rightarrow$ annual events $N_D, N_M, N_L, N_I$ $\rightarrow$ risk components $R_A, R_B, R_C, R_M, R_U, R_V, R_W, R_Z$ $\rightarrow$ total risks $R_1, R_2, R_3, R_4$ vs. tolerable risk $R_T$).
2. **Schema, Logic & HTML Template:**
   * Implement `LightningRiskInput` and `LightningRiskOutput` in `schemas.py`.
   * Implement `LightningRiskTool.calculate()` recording key intermediate values into `steps` and each $R_i \le R_T$ comparison into `checks`.
   * Verify the generated Jinja2 HTML report clearly presents inputs, risk component breakdowns, and pass/fail compliance against $R_T$.
3. **Golden-Test Verification:**
   * Export 2–3 solved scenarios directly from the spreadsheet as JSON test fixtures in `tests/modules/test_lightning_risk.py`.
   * Assert Python outputs match spreadsheet values within floating-point tolerance (`pytest.approx`).
4. **Unit-Conversion Tests:**
   * Run identical scenarios with mixed input units (e.g., dimensions in `ft` or `mm`, line lengths in `km`) and verify identical risk results.

---

## 4. Phase 3: Deferred PDF Export (Future)

* Implement `reporting/pdf_renderer.py` using **WeasyPrint** to convert the rendered Jinja2 HTML string directly to PDF (`HTML(string=html_str).write_pdf(output_path)`).
* Because `base_report.html` is already built with clean print-friendly CSS (`@page` rules, page-break controls), adding PDF export later will require zero changes to any calculation module or HTML template.