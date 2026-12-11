"""Render calculation envelopes as self-contained HTML documents."""

import json
from collections.abc import Mapping, Sequence

from jinja2 import ChoiceLoader, Environment, PackageLoader, select_autoescape

from design_suite.core.schemas import OutputEnvelope

from .numbers import comparison_values, engineering_number, risk_component


def table_columns(rows: Sequence) -> list[str]:
    """Use a shared table only when all records have the same fields."""
    if not rows or not isinstance(rows[0], Mapping):
        return []
    fields = rows[0].keys()
    if all(isinstance(row, Mapping) and row.keys() == fields for row in rows):
        return list(fields)
    return []


class HTMLReportRenderer:
    def __init__(self, module_package: str | None = None) -> None:
        loaders = [PackageLoader("design_suite.reporting")]
        if module_package:
            loaders.insert(0, PackageLoader(module_package))
        self.environment = Environment(
            loader=ChoiceLoader(loaders), autoescape=select_autoescape(["html"]),
            trim_blocks=True, lstrip_blocks=True,
        )
        self.environment.filters.update(
            engineering=engineering_number,
            comparison=comparison_values,
            risk_component=risk_component,
            table_columns=table_columns,
        )
        self.template = self.environment.select_template(["report.html", "base_report.html"])

    def render(
        self, envelope: OutputEnvelope | Mapping | str | bytes | Sequence[OutputEnvelope | Mapping]
    ) -> str:
        """Render one result, or a batch in its original order."""
        if isinstance(envelope, (str, bytes)):
            envelope = json.loads(envelope)
        batch = isinstance(envelope, (list, tuple))
        items = envelope if batch else [envelope]
        reports = [
            item.model_dump(mode="json") if isinstance(item, OutputEnvelope) else item
            for item in items
        ]
        return self.template.render(reports=reports, batch=batch)

    def render_sheet(self, result: OutputEnvelope, sheet_id: str, sheet_name: str) -> str:
        """Render an escaped calculation article for a project report."""
        return self.template.render(reports=[result.model_dump(mode="json")], batch=False, fragment=True,
                                    id_prefix=f"{sheet_id}-", sheet_id=sheet_id, sheet_name=sheet_name)
