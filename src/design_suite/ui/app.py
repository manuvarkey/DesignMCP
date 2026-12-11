"""Local web adapter for registered calculation tools."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pint import PintError
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from design_suite.core.base import BaseDesignTool
from design_suite.core.projects import FIELD_MAPPINGS, RECORD_TYPES, Project, ProjectAction, resolve_request, sheet_state
from design_suite.core.registry import example_path, get_tool, list_tools
from design_suite.core.schemas import DesignModel
from design_suite.core.units import Quantity
from design_suite.reporting.html_renderer import HTMLReportRenderer

from .presentation import FORM_HINTS
from .project_report import render_project_report

UI_DIR = Path(__file__).parent

app = FastAPI(title="Design Suite Workbench")
app.mount("/static", StaticFiles(directory=UI_DIR / "static"), name="static")
templates = Jinja2Templates(directory=UI_DIR / "templates")


def _get_tool_or_404(name: str) -> BaseDesignTool:
    try:
        return get_tool(name)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=f"Unknown calculation tool: {name}") from exc


def _metadata(tool: BaseDesignTool) -> dict[str, str]:
    return {
        "name": tool.tool_name,
        "version": tool.tool_version,
        "discipline": getattr(tool, "discipline", "general"),
        "standard_code": tool.standard_code,
    }


@app.get("/", response_class=HTMLResponse)
def index(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        request=request, name="workbench.html", context={"tools": api_list_tools()},
    )


@app.get("/api/tools")
def api_list_tools() -> list[dict[str, str]]:
    return [_metadata(get_tool(name)) for name in list_tools()]


@app.get("/api/schema/{tool_name}")
def api_tool_schema(tool_name: str) -> dict[str, Any]:
    tool = _get_tool_or_404(tool_name)
    return {
        **_metadata(tool),
        "has_example": example_path(tool).is_file(),
        "schema": tool.input_schema.model_json_schema(),
        "presentation": FORM_HINTS.get(tool_name, {}),
        "shared_fields": [{"path": path, "kind": kind, "field": field}
                          for path, (kind, field) in FIELD_MAPPINGS.get(tool_name, {}).items()],
    }


@app.get("/api/example/{tool_name}")
def api_tool_example(tool_name: str) -> dict[str, Any]:
    path = example_path(_get_tool_or_404(tool_name))
    if not path.is_file():
        raise HTTPException(status_code=404, detail="No example is available for this tool.")
    return json.loads(path.read_text(encoding="utf-8"))


def _run(tool: BaseDesignTool, payload: bytes) -> JSONResponse:
    envelope = tool.execute(payload)
    result = envelope.model_dump(mode="json")
    if envelope.status == "error":
        detail = [{"loc": item.path, "msg": item.message, "type": item.code} for item in envelope.errors]
        status_code = 500 if any(item.code == "calculation_error" for item in envelope.errors) else 422
        return JSONResponse({"status": envelope.status, "result": result, "detail": detail}, status_code=status_code)
    html = HTMLReportRenderer(tool.report_package).render(envelope)
    return JSONResponse({"status": envelope.status, "result": result, "html": html})


@app.post("/api/run/{tool_name}")
async def api_run_tool(tool_name: str, request: Request) -> JSONResponse:
    tool = _get_tool_or_404(tool_name)
    return await run_in_threadpool(_run, tool, await request.body())


class Conversion(DesignModel):
    quantity: Quantity
    unit: str


@app.post("/api/convert")
def api_convert(conversion: Conversion) -> Quantity:
    """Convert a form quantity using the same units as the calculators."""
    try:
        return Quantity(value=conversion.quantity.to(conversion.unit), unit=conversion.unit)
    except (PintError, ValidationError, TypeError, ValueError, ArithmeticError, AssertionError) as exc:
        raise HTTPException(status_code=422, detail="Enter a compatible unit.") from exc


@app.get("/api/project/shared-schemas")
def api_shared_schemas():
    return {kind: schema.model_json_schema() for kind, schema in RECORD_TYPES.items()}


@app.post("/api/project/validate")
def api_validate_project(project: Project):
    return project


@app.post("/api/project/status")
def api_project_status(project: Project):
    records = {record.id: record for record in project.shared}
    return {sheet.id: sheet_state(sheet, records)[0] for sheet in project.sheets}


@app.post("/api/project/run")
def api_project_run(action: ProjectAction):
    records = {record.id: record for record in action.project.shared}
    results = {}
    for sheet in action.selected():
        status, latest, _, _ = sheet_state(sheet, records, run=True)
        results[sheet.id] = {"status": status, "latest": latest}
    return results


@app.post("/api/project/effective-request")
def api_effective_request(action: ProjectAction):
    selected = action.selected()
    if len(selected) != 1:
        raise HTTPException(status_code=422, detail="Select one sheet to export its inputs.")
    request, _, errors = resolve_request(selected[0], {record.id: record for record in action.project.shared})
    if errors:
        raise HTTPException(status_code=422, detail=[{"loc": error.path, "msg": error.message} for error in errors])
    return request


@app.post("/api/project/report", response_class=HTMLResponse)
def api_project_report(action: ProjectAction):
    return HTMLResponse(render_project_report(action.project, action.selected()))


@app.post("/api/project/sheet-report", response_class=HTMLResponse)
def api_sheet_report(action: ProjectAction):
    selected = action.selected()
    if len(selected) != 1 or selected[0].latest is None:
        raise HTTPException(status_code=404, detail="Run this sheet to generate its report.")
    sheet = selected[0]
    tool = _get_tool_or_404(sheet.tool)
    try:
        result = tool.response_schema.model_validate(sheet.latest.result.model_dump(mode="json"))
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail="Run this sheet again to refresh its report.") from exc
    return HTMLResponse(HTMLReportRenderer(tool.report_package).render(result))
