import json
from pathlib import Path

import pytest

from design_suite.modules.lightning_risk import LightningRiskTool
from design_suite.reporting.html_renderer import HTMLReportRenderer

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "annex-d.json"


def example():
    return json.loads(EXAMPLE.read_text(encoding="utf-8"))


def execute(request):
    return LightningRiskTool().execute(json.dumps(request))


def test_cost_benefit_uses_calculated_risks_and_annex_d_cost_structure():
    request = example()
    response = execute(request)
    costs = response.results.cost_benefit
    assert response.status == "pass"
    assert len(response.checks) == 3

    # Independently run the baseline as an ordinary, value-weighted risk assessment.
    data = request["inputs"]
    scenario = data.pop("cost_benefit")
    data["economic_basis"] = "value_weighted"
    data["structure"].update(scenario["baseline"]["structure"])
    for zone in data["zones"]:
        zone.update(scenario["baseline"]["zones"][zone["name"]])
    baseline = execute(request).results
    assert costs.baseline_r4 == pytest.approx(baseline.risks.R4)
    assert costs.protected_r4 == pytest.approx(response.results.risks.R4)
    assert costs.annual_baseline_loss == pytest.approx(baseline.risks.R4 * 1_000_000)
    assert costs.annual_residual_loss == pytest.approx(response.results.risks.R4 * 1_000_000)
    assert costs.annual_protection_cost == pytest.approx(4000 * (.04 + .05 + .01))
    assert costs.annual_savings == pytest.approx(
        costs.annual_baseline_loss - costs.annual_residual_loss - costs.annual_protection_cost
    )
    assert costs.justified


def test_break_even_is_not_economically_justified_and_baseline_can_be_replayed():
    request = example()
    scenario = request["inputs"]["cost_benefit"]
    scenario["baseline"] = {}
    scenario["capital_cost"] = 0
    response = execute(request)
    costs = response.results.cost_benefit
    assert costs.annual_savings == 0
    assert not costs.justified
    assert response.status == "pass"
    output_input = response.results.model_dump(mode="json")["inputs"]
    assert output_input["cost_benefit"]["baseline"] == {}
    assert execute({"inputs": output_input}).results.cost_benefit == costs


@pytest.mark.parametrize("problem", ["assets", "baseline", "missing_costs"])
def test_annex_d_rejects_incomplete_or_unknown_inputs(problem):
    request = example()
    data = request["inputs"]
    if problem == "assets":
        data["zones"][0]["assets"]["building"] -= 1
    elif problem == "baseline":
        data["cost_benefit"]["baseline"]["zones"]["Unknown zone"] = {}
    else:
        del data["cost_benefit"]
    response = execute(request)
    assert response.errors[0].code == "domain_error"


def test_annex_d_report_index_and_annexure():
    response = execute(example())
    renderer = HTMLReportRenderer(LightningRiskTool.report_package)
    html = renderer.render([response, response])
    assert 'href="#report-1-annex-d"' in html
    assert 'href="#report-2-annexure"' in html
    assert html.count("Economically justified") == 2
    assert html.count('class="annexure"') == 2
    assert "margin: 20mm" in html
    assert "annual savings" in html.lower()


def test_choices_expose_single_and_multi_select_fields(capsys):
    from design_suite.core.runner import main

    assert main(["choices", "lightning_risk"]) == 0
    output = capsys.readouterr().out
    assert 'Zone.fire_risk (single):' in output
    assert 'Zone.strike_shock_protection (array):' in output
    assert '"warning_notices", "insulation"' in output
