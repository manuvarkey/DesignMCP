import json

import pytest

from design_suite.reporting.html_renderer import HTMLReportRenderer
from design_suite.reporting.pdf_renderer import PDFReportRenderer

from test_core_base import DoubleTool


def test_generic_report_is_self_contained_and_escapes_references():
    response = DoubleTool().execute('{"inputs":{"value":6},"refs":{"<script>":{"ref":"<img>"}}}')
    html = HTMLReportRenderer().render(response.model_dump_json())
    for expected in ("Compliance checks", "Results", "Calculation steps", "References", "FAIL",
                     "&lt;script&gt;", "&lt;img&gt;", "Input SHA-256", "@page"):
        assert expected in html
    assert "<script>" not in html
    assert "<img>" not in html


def test_batch_report_has_errors_and_warnings():
    tool = DoubleTool()
    batch = [tool.execute("{}"), tool.execute('{"inputs":{"value":0}}')]
    html = HTMLReportRenderer().render(json.dumps([item.model_dump(mode="json") for item in batch]))
    for expected in ("Item 1", "Item 2", "Errors", "Warnings", "Zero input"):
        assert expected in html


def test_pdf_export_is_deferred(tmp_path):
    output = tmp_path / "report.pdf"
    with pytest.raises(NotImplementedError):
        PDFReportRenderer().render("<html></html>", output)
    assert not output.exists()


def test_display_rounding_preserves_small_components_and_near_limit_comparisons():
    from design_suite.reporting.numbers import comparison_values, engineering_number, risk_component

    assert engineering_number(2579.83) == "2.58 × 10³"
    assert engineering_number(1.221944307e-6, scale=5) == "0.122"
    assert risk_component(0) == "0"
    assert risk_component(1e-12) == "< 0.001"
    assert risk_component(1.858662766e-6) == "0.186"
    assert comparison_values(1.0001e-5, 1e-5, scale=5) == ("1.0001", "1.0000")
