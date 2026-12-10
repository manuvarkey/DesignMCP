"""Local web adapter for registered calculation tools."""

from __future__ import annotations

import inspect
import json
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.concurrency import run_in_threadpool

from design_suite.core.base import BaseDesignTool
from design_suite.core.registry import get_tool, list_tools
from design_suite.reporting.html_renderer import HTMLReportRenderer

UI_DIR = Path(__file__).parent

app = FastAPI(title="Design Suite Workbench")
app.mount("/static", StaticFiles(directory=UI_DIR / "static"), name="static")
templates = Jinja2Templates(directory=UI_DIR / "templates")


def _example_path(tool: BaseDesignTool) -> Path:
    return Path(inspect.getfile(type(tool))).with_name("example_input.json")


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
        "has_example": _example_path(tool).is_file(),
        "schema": tool.input_schema.model_json_schema(),
    }


@app.get("/api/example/{tool_name}")
def api_tool_example(tool_name: str) -> dict[str, Any]:
    path = _example_path(_get_tool_or_404(tool_name))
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
