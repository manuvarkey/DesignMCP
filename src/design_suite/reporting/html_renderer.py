"""Render calculation envelopes as self-contained HTML documents."""

import json
from collections.abc import Mapping, Sequence

from jinja2 import ChoiceLoader, Environment, PackageLoader, select_autoescape

from design_suite.core.schemas import OutputEnvelope

from .numbers import comparison_values, engineering_number, risk_component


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
