import json
from pathlib import Path

import pytest

from design_suite.core.runner import main
from design_suite.modules.lightning_risk import LightningRiskTool
from design_suite.reporting.html_renderer import HTMLReportRenderer

FIXTURES = Path(__file__).with_name("fixtures")


def load_case(name):
    return json.loads((FIXTURES / f"{name}.json").read_text())


def execute(request):
    return LightningRiskTool().execute(json.dumps(request))


def assert_values(actual, expected):
    assert actual == pytest.approx(expected, rel=1e-11, abs=1e-17)


@pytest.mark.parametrize("case", ["unprotected", "protected", "multiple_losses"])
def test_matches_recalculated_workbook(case):
    fixture = load_case(case)
    response = execute(fixture["request"])
    expected = fixture["expected"]
    assert not response.errors
    output = response.results
    assert_values(output.structure.model_dump(), expected["structure"])
    assert_values(output.risks.model_dump(), expected["risks"])
    assert [check.passed for check in response.checks] == expected["passed"]
    for actual, line in zip(output.lines, expected["lines"], strict=True):
        assert_values(actual.model_dump(exclude={"name"}), line)
    for actual, zone in zip(output.zones, expected["zones"], strict=True):
        assert_values(actual.risks.model_dump(), zone["risks"])
        for risk, components in actual.components.items():
            assert_values(components.model_dump(), zone["components"][risk])


def test_mixed_units_preserve_area_events_and_all_risks():
    request = load_case("multiple_losses")["request"]
    original = execute(request).results
    data = request["inputs"]
    data["structure"]["length"] = {"value": 42_000, "unit": "mm"}
    data["structure"]["height"] = {"value": 12 / .3048, "unit": "ft"}
    data["structure"]["perimeter_width"] = {"value": .03, "unit": "km"}
    data["lines"][0]["length"] = {"value": .56, "unit": "km"}
    data["lines"][0]["adjacent_structure"]["width"] = {"value": 1200, "unit": "cm"}
    data["lines"][1]["withstand_voltage"] = {"value": 1500, "unit": "V"}
    data["flash_density"] = {"value": 8e-6, "unit": "1/m^2/year"}
    data["zones"][0]["time_present"] = {"value": 365, "unit": "day"}
    mixed = execute(request).results
    assert_values(mixed.structure.model_dump(), original.structure.model_dump())
    assert_values(mixed.risks.model_dump(), original.risks.model_dump())


def test_adjacent_structure_uses_transformer_and_location_factors():
    request = load_case("multiple_losses")["request"]
    line = request["inputs"]["lines"][0]
    line["type_factor"] = "hv_with_transformer"
    line["adjacent_structure"]["location"] = "surrounded_by_taller"
    output = execute(request).results.lines[0]
    assert output.ADJ > 0
    assert output.NDJ == pytest.approx(8 * output.ADJ * 0.25 * 0.2 * 1e-6)


def test_telecom_service_uses_annex_c_and_its_own_user_count():
    request = load_case("multiple_losses")["request"]
    data = request["inputs"]
    data["total_service_users"] = 1000
    zone = data["zones"][0]
    zone.update(public_service="telecommunications", service_users=500)
    output = execute(request).results.zones[0]
    assert output.losses["R2"].systems == pytest.approx(0.001 * 0.5)
    assert output.components["R2"].RM == pytest.approx(output.damage_rates.RM * 0.001 * 0.5)


def test_representative_economic_basis_uses_unweighted_losses():
    request = load_case("unprotected")["request"]
    request["inputs"]["economic_basis"] = "representative"
    response = execute(request)
    zone = response.results.zones[0]
    assert zone.losses["R4"].systems == pytest.approx(.001)
    assert not response.warnings


def test_standalone_internal_systems_and_no_incoming_lines():
    request = load_case("unprotected")["request"]
    data = request["inputs"]
    data["lines"] = []
    data["zones"][0]["standalone_systems"] = [
        {"name": "Controls", "withstand_voltage": {"value": 2.5, "unit": "kV"}}
    ]
    response = execute(request)
    output = response.results
    assert not output.lines
    assert output.zones[0].damage_rates.RM == pytest.approx(output.structure.NM / 2.5**2)
    assert output.zones[0].damage_rates.RU == 0
    assert output.zones[0].damage_rates.RZ == 0


def test_domain_error_retains_traceability():
    request = load_case("unprotected")["request"]
    request["inputs"]["zones"][0]["line_protection"] = {"missing line": {}}
    response = execute(request)
    assert response.status == "error"
    assert response.errors[0].code == "domain_error"
    assert response.refs == request["refs"]
    assert response.results is None


def test_installed_cli_json_and_html(tmp_path):
    request = load_case("protected")["request"]
    request["refs"]["external"] = "<outside>"
    source = tmp_path / "input.json"
    output = tmp_path / "result.json"
    report = tmp_path / "report.html"
    source.write_text(json.dumps(request), encoding="utf-8")
    assert main(["run", "lightning_risk", "--input", str(source),
                 "--output", str(output), "--html", str(report)]) == 0
    result = json.loads(output.read_text(encoding="utf-8"))
    assert result["status"] == "warning"
    assert all(check["passed"] for check in result["checks"])
    html = report.read_text(encoding="utf-8")
    assert html == HTMLReportRenderer(LightningRiskTool.report_package).render(result)
    for expected in ("Lightning protection risk assessment", "Risk assessment summary",
                     "Collection areas and dangerous events", "Risk components by zone",
                     "Zone factors · Building part 1", "&lt;outside&gt;", "workbook comparison",
                     "× 10⁻⁵ per year", "A.11", "counter(pages)"):
        assert expected in html
