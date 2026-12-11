"""Build a single printable document for a selection of design sheets."""

from markupsafe import Markup
from pydantic import ValidationError

from design_suite.core.project_schedules import project_schedules
from design_suite.core.projects import Project, Result, Sheet, sheet_state
from design_suite.core.registry import get_tool
from design_suite.reporting.html_renderer import HTMLReportRenderer


def render_project_report(project: Project, sheets: list[Sheet]) -> str:
    """Use current snapshots in the schedules and retain available sheet detail."""
    records = {record.id: record for record in project.shared}
    headings = {heading.id: heading.name for heading in project.headings}
    rows, current = {}, []
    for sheet in sheets:
        status, snapshot, errors, provenance = sheet_state(sheet, records)
        row = dict(name=sheet.name, tool=sheet.tool, heading=headings.get(sheet.heading_id, "Ungrouped"),
                   status=status, anchor=f"sheet-{sheet.id}", errors=errors,
                   provenance=snapshot.provenance if snapshot and status == "stale" else provenance)
        rows[sheet.id] = row
        if snapshot is None:
            continue
        try:
            tool = get_tool(sheet.tool)
            result = tool.response_schema.model_validate(snapshot.result.model_dump(mode="json"))
            if status in {"pass", "warning", "fail"}:
                tool.request_schema.model_validate(snapshot.effective_request)
        except (KeyError, ValidationError):
            row["status"] = "stale"
            continue
        title = f"{sheet.name} (previous run)" if status == "stale" else sheet.name
        row["detail"] = Markup(HTMLReportRenderer(tool.report_package).render_sheet(result, row["anchor"], title))
        if status in {"pass", "warning", "fail"} and result.results is not None:
            current.append((sheet, snapshot.model_copy(update={"result": Result.model_validate(result.model_dump(mode="json"))})))
    environment = HTMLReportRenderer().environment
    return environment.get_template("project_report.html").render(
        project=project, rows=rows.values(), sheets=rows, **project_schedules(current, records),
    )
